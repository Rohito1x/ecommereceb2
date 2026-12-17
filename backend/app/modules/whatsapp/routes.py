"""WhatsApp Business Cloud API webhook + buyer draft routes.

The webhook is unauthenticated by design (Meta calls it); the HMAC signature
IS the auth. Every tenant-scoped write first re-resolves identity through
definer lookups (driver phone ↔ load.carrier_phone, sender phone ↔ buyer
owner) and then sets the tenant GUC explicitly — the webhook never trusts the
payload's claims about who it is acting for.

AI boundary: an inbound order-book photo becomes a draft for a HUMAN to
confirm; nothing auto-creates orders, prices, or approvals (AGENTS.md §3.8).
"""

import hashlib
import hmac
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db, set_tenant_guc
from app.core.idempotency import require_idempotency
from app.core.money import format_npr
from app.core.nepali import normalize_digits, translate_devanagari_digits
from app.core.storage import ObjectExistsError, get_object_store
from app.core.timeutil import utcnow
from app.modules.catalog_orders.models import Order
from app.modules.compliance.models import LoadCheckpost
from app.modules.identity.auth import (
    UserContext,
    ensure_wholesaler,
    require_tenant_owner,
)
from app.modules.ledger.models import SiteLedger

from .models import DRAFT_PENDING, OrderDraft, WhatsappMessage
from .schemas import ContractorLedgerIn, ContractorQuoteIn
from .sender import DevWhatsAppSender, get_sender

router = APIRouter()

_CP_RE = re.compile(r"^cp\s+(\d+)\s+(\S+)\s*(.*)$", re.IGNORECASE)
_HG_INQ_RE = re.compile(r"#(HG-[A-Z0-9]{4,16})\b", re.IGNORECASE)


# ---------- webhook verification ----------

@router.get("/webhooks/whatsapp")
def webhook_verify(
    mode: str | None = Query(default=None, alias="hub.mode"),
    verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> Response:
    """Meta hub verification: echo the challenge only for the right token."""
    if mode == "subscribe" and verify_token == settings.whatsapp_verify_token:
        return Response(content=challenge or "", media_type="text/plain")
    raise HTTPException(status_code=403, detail="verification failed")


@router.post("/webhooks/whatsapp")
async def webhook_receive(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Strict X-Hub-Signature-256 verification, then idempotent processing."""
    body = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    expected = "sha256=" + hmac.new(
        settings.whatsapp_app_secret.encode(), body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=403, detail="invalid signature")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid JSON") from None

    outcomes: list[str] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for message in value.get("messages", []):
                outcomes.append(_handle_message(db, message))
    # persist the dedup log even when a message needed no other write
    # (command handlers commit their own writes)
    db.commit()
    return {"detail": ", ".join(outcomes) or "empty"}


def _handle_message(db: Session, message: dict[str, Any]) -> str:
    message_id = str(message.get("id", ""))
    phone = normalize_digits(str(message.get("from", "")))
    kind = str(message.get("type", ""))
    if not message_id or not phone:
        return "ignored (malformed message)"

    # dedup: Meta retries must be idempotent, never an error
    db.add(
        WhatsappMessage(message_id=message_id, wa_phone=phone, kind=kind,
                        payload=message, created_at=utcnow())
    )
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return "duplicate"

    if kind == "text":
        return _handle_text(db, phone, message["text"]["body"])
    if kind == "image":
        return _handle_image(db, phone, message_id, message.get("image", {}))
    return "noted"


def _handle_text(db: Session, phone: str, body: str) -> str:
    norm = translate_devanagari_digits(body).strip()
    hg = _HG_INQ_RE.search(norm)
    if hg:
        code = hg.group(1).upper()
        inq_id = db.execute(
            text("SELECT record_whatsapp_inquiry_reply(:c, :p)"),
            {"c": code, "p": phone},
        ).scalar()
        if inq_id is not None:
            db.commit()
            return "inquiry recorded"
    m = _CP_RE.match(norm)
    if not m:
        return "noted (no command)"
    load_id, place, note = int(m.group(1)), m.group(2), m.group(3).strip()
    load = db.execute(
        text("SELECT id, tenant_id, state FROM find_driver_load(:l, :p)"),
        {"l": load_id, "p": phone},
    ).fetchone()
    if load is None:
        return "ignored (sender is not this load's carrier)"
    if load[2] not in ("in_transit", "delivered_pending_verification"):
        return "ignored (load is not moving)"
    # identity resolved through the carrier-phone lookup — now bind the tenant
    set_tenant_guc(db, load[1])
    db.add(
        LoadCheckpost(
            tenant_id=load[1], load_id=load[0], name=place, note=note,
            pinged_at=utcnow(), created_at=utcnow(),
        )
    )
    db.commit()
    return "checkpost recorded"


def _handle_image(db: Session, phone: str, message_id: str, image: dict[str, Any]) -> str:
    """Order-book photo → immutable object + draft for the sender's buyer
    account. A human confirms or discards; the real order is typed by a human
    through the catalogue (nothing here parses items or prices autonomously).

    shortcut: the binary media download (Meta Media API + access token) lands
    with production credentials; Phase A stores the image metadata object."""
    user = db.execute(
        text("SELECT tenant_id FROM find_user_by_phone(:p)"), {"p": phone}
    ).fetchone()
    if user is None:
        return "ignored (unknown sender)"
    obj = json.dumps({"message_id": message_id, "from": phone, "image": image}).encode()
    sha = hashlib.sha256(obj).hexdigest()
    key = f"{user[0]}/order_photo/{sha}.bin"
    try:
        get_object_store().put(key, obj)
    except ObjectExistsError:
        pass  # content-addressed: the identical object is already stored
    set_tenant_guc(db, user[0])
    db.add(
        OrderDraft(
            tenant_id=user[0],
            status=DRAFT_PENDING,
            source_message_id=message_id,
            caption=str(image.get("caption", ""))[:500],
            photo_key=key,
            photo_sha256=sha,
            created_at=utcnow(),
        )
    )
    db.commit()
    return "draft recorded for human confirmation"


# ---------- buyer draft review ----------

def _draft_out(d: OrderDraft) -> dict:
    return {
        "id": d.id,
        "status": d.status,
        "source_message_id": d.source_message_id,
        "caption": d.caption,
        "photo_key": d.photo_key,
        "created_at": d.created_at.isoformat(),
        "decided_at": d.decided_at.isoformat() if d.decided_at else None,
    }


@router.get("/drafts")
def list_drafts(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    return [
        _draft_out(d)
        for d in db.scalars(
            select(OrderDraft).where(OrderDraft.status == DRAFT_PENDING)
            .order_by(OrderDraft.id.desc()).limit(limit)
        )
    ]


def _decide_draft(db: Session, ctx: UserContext, draft_id: int, status: str) -> dict:
    draft = db.get(OrderDraft, draft_id)  # RLS: buyer-owned
    if draft is None:
        raise HTTPException(status_code=404, detail="draft not found")
    if draft.status != DRAFT_PENDING:
        raise HTTPException(status_code=409, detail=f"draft already {draft.status}")
    draft.status = status
    draft.decided_at = utcnow()
    out = _draft_out(draft)
    db.commit()
    return out


@router.post("/drafts/{draft_id}/confirm")
def confirm_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Human confirmation — record-keeping only; the real order is created
    through the catalogue by the same human."""
    require_idempotency(db, idempotency_key, f"POST /drafts/{draft_id}/confirm", ctx.tenant_id)
    return _decide_draft(db, ctx, draft_id, "confirmed")


@router.post("/drafts/{draft_id}/discard")
def discard_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    require_idempotency(db, idempotency_key, f"POST /drafts/{draft_id}/discard", ctx.tenant_id)
    return _decide_draft(db, ctx, draft_id, "discarded")


# ---------- read-only contractor messages ----------

@router.post("/whatsapp/contractor-quote")
def send_contractor_quote(
    payload: ContractorQuoteIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Read-only quotation to the contractor on WhatsApp — factual lines and
    NPR amounts rendered from paisa. No contractor login exists."""
    ensure_wholesaler(db, ctx)
    require_idempotency(db, idempotency_key, "POST /whatsapp/contractor-quote", ctx.tenant_id)
    order = db.get(Order, payload.order_id)  # RLS: buyer's own
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    site = db.get(SiteLedger, payload.site_ledger_id)  # RLS
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    # definer view of the buyer's own order lines (products are
    # supplier-scoped under RLS, so the join must run definer-side)
    lines = db.execute(
        text(
            "SELECT sku, name, unit, qty_num, qty_den, line_total_paisa "
            "FROM order_lines_brief(:b, :o)"
        ),
        {"b": ctx.tenant_id, "o": order.id},
    ).fetchall()
    body_lines = "\n".join(
        f"{row[0]}: {qty_text(row[3], row[4])} {row[2]} {row[1]} — {format_npr(row[5])}"
        for row in lines
    )
    body = (
        f"Himagiri quotation (order {order.id})\n{body_lines}\n"
        f"Total: {format_npr(order.total_paisa)}\n"
        "Official VAT billing happens in the seller's IRD-listed system."
    )
    get_sender().send_text(site.contractor_phone, body)
    return {"detail": "quotation sent", "to": site.contractor_phone}


def qty_text(num: int, den: int) -> str:
    return str(num) if den == 1 else f"{num}/{den}"


@router.post("/whatsapp/contractor-ledger")
def send_contractor_ledger(
    payload: ContractorLedgerIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Read-only site balance message — the contractor's running udharo."""
    ensure_wholesaler(db, ctx)
    require_idempotency(db, idempotency_key, "POST /whatsapp/contractor-ledger", ctx.tenant_id)
    site = db.get(SiteLedger, payload.site_ledger_id)
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    balance = db.execute(
        text("SELECT coalesce(sum(amount_paisa), 0) FROM site_ledger_lines "
             "WHERE site_ledger_id = :s"),
        {"s": site.id},
    ).scalar()
    body = (
        f"Site ledger: {site.name} ({site.contractor_name})\n"
        f"Balance: {format_npr(int(balance))}\n"
        "Positive = udharo outstanding; payments reduce it."
    )
    get_sender().send_text(site.contractor_phone, body)
    return {"detail": "ledger sent", "to": site.contractor_phone, "balance_paisa": int(balance)}


_ = DevWhatsAppSender  # re-exported for tests that patch the module
