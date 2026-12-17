"""Compliance & Docs endpoints: bilty PDFs, VCTS manifest, immutable
document store with hash chain, POD Photo+OTP verification (completes M3's
`delivered_pending_verification` hold), check-post pings.

No autonomous payout: `pod.verified` is emitted for M5's 48h settlement
trigger, never executed here (AGENTS.md §3.8).
"""

import csv
import hashlib
import io
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.csvutil import csv_safe
from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.money import format_npr
from app.core.storage import ObjectExistsError, get_object_store
from app.core.timeutil import utcnow
from app.models import OutboxEvent
from app.modules.identity import auth as identity_auth
from app.modules.identity.auth import (
    UserContext,
    ensure_seller_active,
    require_tenant_owner,
)
from app.modules.pooling.models import Consignment
from app.modules.pooling.routes import bs_date_str, own_consignment, own_load

from .bilty import BiltyData, BiltyLine, render_bilty_pdf
from .models import DeliveryOtp, Document, LoadCheckpost
from .schemas import (
    BiltyOut,
    CheckpostCreate,
    CheckpostOut,
    DocumentOut,
    PodVerifyIn,
    PodVerifyOut,
)

router = APIRouter()

GENESIS = "0" * 64

# magic-byte sniffing — the declared MIME must match what the bytes are
_MAGIC = [
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
]
POD_PHOTO_MIMES = {"image/jpeg", "image/png", "image/webp"}
WEBP_MIME = "image/webp"


def sniff_mime(data: bytes) -> str | None:
    if data.startswith(b"%PDF"):
        return "application/pdf"
    for magic, mime in _MAGIC:
        if data.startswith(magic):
            return mime
    if len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return WEBP_MIME
    return None


async def _read_capped_body(request: Request, declared: str) -> bytes:
    """Streamed upload with a hard cap (never trust Content-Length alone)."""
    declared_len = request.headers.get("content-length", "")
    if declared_len.isdigit() and int(declared_len) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="upload exceeds the size cap")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > settings.max_upload_bytes:
            raise HTTPException(status_code=413, detail="upload exceeds the size cap")
        chunks.append(chunk)
    return b"".join(chunks)


def _verify_upload_mime(data: bytes, declared: str, allowed: set[str]) -> str:
    sniffed = sniff_mime(data)
    if sniffed is None or sniffed != declared or declared not in allowed:
        raise HTTPException(
            status_code=422,
            detail=f"content is not {sorted(allowed)} (magic bytes say {sniffed or 'unknown'})",
        )
    return declared


# ---------- documents + hash chain ----------

def _add_document(
    db: Session,
    tenant_id: int,
    buyer_tenant_id: int | None,
    consignment_id: int | None,
    doc_type: str,
    storage_key: str,
    sha256: str,
    size: int,
    mime_type: str,
) -> Document:
    """Append to the (tenant, consignment-or-NULL) hash chain. Chain order is
    serialized by the row inserts in the caller's transaction."""
    last = db.execute(
        text(
            "SELECT seq, doc_hash FROM documents "
            "WHERE tenant_id = :t AND consignment_id IS NOT DISTINCT FROM :c "
            "ORDER BY seq DESC LIMIT 1"
        ),
        {"t": tenant_id, "c": consignment_id},
    ).fetchone()
    prev = last[1] if last else GENESIS
    seq = (last[0] + 1) if last else 1
    doc_hash = hashlib.sha256(f"{prev}:{sha256}:{doc_type}".encode()).hexdigest()
    doc = Document(
        tenant_id=tenant_id,
        buyer_tenant_id=buyer_tenant_id,
        consignment_id=consignment_id,
        doc_type=doc_type,
        storage_key=storage_key,
        sha256=sha256,
        size_bytes=size,
        mime_type=mime_type,
        seq=seq,
        prev_hash=prev,
        doc_hash=doc_hash,
        created_at=utcnow(),
    )
    db.add(doc)
    return doc


def _doc_out(doc: Document) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        doc_type=doc.doc_type,
        tenant_id=doc.tenant_id,
        buyer_tenant_id=doc.buyer_tenant_id,
        consignment_id=doc.consignment_id,
        sha256=doc.sha256,
        size_bytes=doc.size_bytes,
        mime_type=doc.mime_type,
        seq=doc.seq,
        prev_hash=doc.prev_hash,
        doc_hash=doc.doc_hash,
        created_at=doc.created_at.isoformat(),
    )


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    consignment_id: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[DocumentOut]:
    q = select(Document).order_by(Document.id.desc())
    if consignment_id is not None:
        q = q.where(Document.consignment_id == consignment_id)
    return [_doc_out(d) for d in db.scalars(q.limit(limit))]


@router.get("/documents/{doc_id}", response_model=DocumentOut)
def get_document(
    doc_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> DocumentOut:
    doc = db.get(Document, doc_id)  # RLS: our side only
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    return _doc_out(doc)


@router.get("/documents/{doc_id}/content")
def get_document_content(
    doc_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> Response:
    doc = db.get(Document, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="document not found")
    try:
        data = get_object_store().get(doc.storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=410, detail="object missing from store") from None
    return Response(content=data, media_type=doc.mime_type)


# ---------- bilty ----------

@router.post("/consignments/{consignment_id}/bilty", response_model=BiltyOut)
def generate_bilty(
    consignment_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> BiltyOut:
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, f"POST /consignments/{consignment_id}/bilty", ctx.tenant_id)
    c = own_consignment(db, ctx, consignment_id)
    if c.load_id is None:
        raise HTTPException(status_code=409, detail="consignment is not on a load yet")
    if db.scalar(select(Document).where(Document.consignment_id == c.id, Document.doc_type == "bilty")):
        raise HTTPException(status_code=409, detail="bilty already generated for this consignment")

    load = own_load(db, ctx, c.load_id)
    sup = db.execute(text("SELECT name, pan FROM tenant_brief(:t)"), {"t": ctx.tenant_id}).fetchone()
    buyer = db.execute(text("SELECT name, pan FROM tenant_brief(:t)"), {"t": c.buyer_tenant_id}).fetchone()
    sup_phone = db.execute(text("SELECT tenant_owner_phone(:t)"), {"t": ctx.tenant_id}).scalar() or ""
    buyer_phone = db.execute(text("SELECT tenant_owner_phone(:t)"), {"t": c.buyer_tenant_id}).scalar() or ""
    zone_name = db.execute(text("SELECT name FROM zones WHERE id = :z"), {"z": c.zone_id}).scalar() or ""

    goods_value = 0
    lines: list[BiltyLine] = []
    for row in db.execute(
        text(
            "SELECT p.sku, p.name, ol.unit, ol.qty_num, ol.qty_den, "
            "ol.price_paisa, ol.line_total_paisa FROM order_lines ol "
            "JOIN products p ON p.id = ol.product_id WHERE ol.order_id = :o ORDER BY ol.id"
        ),
        {"o": c.order_id},
    ).fetchall():
        qty = str(row[3]) if row[4] == 1 else f"{row[3]}/{row[4]}"
        lines.append(BiltyLine(sku=row[0], name=row[1], unit=row[2], qty=qty,
                               rate_paisa=row[5], amount_paisa=row[6]))
        goods_value += row[6]

    generated_at = utcnow()
    bilty_no = f"HIM-{ctx.tenant_id:03d}-{c.id:06d}"
    data = BiltyData(
        bilty_no=bilty_no,
        generated_at=generated_at,
        ad_date=generated_at.strftime("%Y-%m-%d"),
        bs_date=bs_date_str(db, generated_at),
        consignor_name=sup[0], consignor_pan=sup[1] or "", consignor_phone=sup_phone,
        consignee_name=buyer[0], consignee_pan=buyer[1] or "", consignee_phone=buyer_phone,
        consignment_id=c.id, order_id=c.order_id,
        delivery_address=c.delivery_address, zone_name=zone_name,
        vehicle_no=load.vehicle_no or "", carrier_name=load.carrier_name,
        carrier_phone=load.carrier_phone, capacity_kg=load.capacity_kg,
        insurance_number=load.insurance_number or "",
        insurance_declared_value_paisa=load.insurance_declared_value_paisa or 0,
        lines=lines,
        goods_value_paisa=goods_value,
        freight_paisa=c.freight_paisa,
        total_paisa=goods_value + c.freight_paisa,
    )
    pdf = render_bilty_pdf(data)
    sha = hashlib.sha256(pdf).hexdigest()
    key = f"{ctx.tenant_id}/bilty/{sha}.bin"
    try:
        get_object_store().put(key, pdf)
    except ObjectExistsError:
        raise HTTPException(status_code=409, detail="bilty already generated for this consignment") from None
    doc = _add_document(db, ctx.tenant_id, c.buyer_tenant_id, c.id, "bilty", key,
                        sha, len(pdf), "application/pdf")
    db.add(
        OutboxEvent(
            topic="bilty.generated",
            payload={"document_id": doc.id, "consignment_id": c.id, "bilty_no": bilty_no},
            created_at=utcnow(),
        )
    )
    db.flush()
    out = BiltyOut(**_doc_out(doc).model_dump(), bilty_no=bilty_no)
    db.commit()
    return out


# ---------- VCTS manifest ----------

@router.get("/loads/{load_id}/vcts-manifest")
def vcts_manifest(
    load_id: int,
    format: str = Query(default="json"),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> Response:
    """DRI VCTS manifest for manual portal upload (no VCTS API integration —
    a human submits it). Structured JSON or flat CSV."""
    load = own_load(db, ctx, load_id)
    if format not in ("json", "csv"):
        raise HTTPException(status_code=422, detail="format must be json or csv")
    manifest_ref = f"VCTS-L{load.id:06d}"
    sup = db.execute(text("SELECT name, pan FROM tenant_brief(:t)"), {"t": ctx.tenant_id}).fetchone()

    consignments = []
    for c in db.scalars(select(Consignment).where(Consignment.load_id == load.id)):
        buyer = db.execute(text("SELECT name, pan FROM tenant_brief(:t)"), {"t": c.buyer_tenant_id}).fetchone()
        zone = db.execute(text("SELECT name FROM zones WHERE id = :z"), {"z": c.zone_id}).scalar() or ""
        goods, goods_value = [], 0
        for row in db.execute(
            text(
                "SELECT p.sku, p.name, ol.unit, ol.qty_num, ol.qty_den, ol.line_total_paisa "
                "FROM order_lines ol JOIN products p ON p.id = ol.product_id "
                "WHERE ol.order_id = :o ORDER BY ol.id"
            ),
            {"o": c.order_id},
        ).fetchall():
            goods.append({
                "sku": row[0], "name": row[1], "unit": row[2],
                "qty": str(row[3]) if row[4] == 1 else f"{row[3]}/{row[4]}",
                "amount_paisa": row[5],
            })
            goods_value += row[5]
        consignments.append({
            "bilty_no": f"HIM-{ctx.tenant_id:03d}-{c.id:06d}",
            "consignment_id": c.id,
            "consignee_name": buyer[0],
            "consignee_pan": buyer[1] or "",
            "delivery_zone": zone,
            "delivery_address": c.delivery_address,
            "goods": goods,
            "goods_value_paisa": goods_value,
            "freight_paisa": c.freight_paisa,
            "vcts_ack_number": c.vcts_ack_number or "",
        })

    manifest = {
        "manifest_ref": manifest_ref,
        "origin": "Birgunj",
        "consignor_name": sup[0],
        "consignor_pan": sup[1] or "",
        "vehicle": {
            "vehicle_no": load.vehicle_no or "",
            "carrier_name": load.carrier_name,
            "carrier_phone": load.carrier_phone,
        },
        "insurance": {
            "certificate_number": load.insurance_number or "",
            "declared_value_paisa": load.insurance_declared_value_paisa or 0,
        },
        "consignments": consignments,
    }

    if format == "json":
        return Response(content=json.dumps(manifest, indent=2), media_type="application/json")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([
        "manifest_ref", "bilty_no", "consignor_name", "consignor_pan",
        "consignee_name", "consignee_pan", "goods", "value_npr", "freight_npr",
        "vehicle_no", "carrier_name", "origin", "destination_zone",
        "vcts_ack_number",
    ])
    for c in consignments:
        writer.writerow([
            csv_safe(manifest_ref),
            csv_safe(c["bilty_no"]),
            csv_safe(manifest["consignor_name"]),
            csv_safe(manifest["consignor_pan"]),
            csv_safe(c["consignee_name"]),
            csv_safe(c["consignee_pan"]),
            csv_safe("; ".join(f"{g['qty']} {g['unit']} {g['name']}" for g in c["goods"])),
            csv_safe(format_npr(c["goods_value_paisa"])),
            csv_safe(format_npr(c["freight_paisa"])),
            csv_safe(manifest["vehicle"]["vehicle_no"]),
            csv_safe(manifest["vehicle"]["carrier_name"]),
            csv_safe("Birgunj"),
            csv_safe(c["delivery_zone"]),
            csv_safe(c["vcts_ack_number"]),
        ])
    return Response(
        content=out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{manifest_ref}.csv"'},
    )


# ---------- signed contract upload ----------

@router.post("/tenants/me/contract/document", response_model=DocumentOut)
async def upload_contract_document(
    request: Request,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> DocumentOut:
    """Store the signed PAN/VAT seller contract (ECA 2081 artifact)."""
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /tenants/me/contract/document", ctx.tenant_id)
    body = await _read_capped_body(request, "pdf")
    declared = request.headers.get("content-type", "").split(";")[0].strip()
    mime = _verify_upload_mime(body, declared, {"application/pdf"})
    if db.scalar(select(Document).where(Document.tenant_id == ctx.tenant_id,
                                        Document.doc_type == "seller_contract")):
        raise HTTPException(status_code=409, detail="contract document already stored")
    sha = hashlib.sha256(body).hexdigest()
    key = f"{ctx.tenant_id}/seller_contract/{sha}.bin"
    try:
        get_object_store().put(key, body)
    except ObjectExistsError:
        raise HTTPException(status_code=409, detail="contract document already stored") from None
    doc = _add_document(db, ctx.tenant_id, None, None, "seller_contract", key,
                        sha, len(body), mime)
    db.add(OutboxEvent(topic="contract.document.stored",
                       payload={"document_id": doc.id, "tenant_id": ctx.tenant_id},
                       created_at=utcnow()))
    db.flush()
    out = _doc_out(doc)
    db.commit()
    return out


# ---------- POD photos + delivery OTP ----------

@router.post("/loads/{load_id}/pod-photos", response_model=DocumentOut)
async def upload_pod_photo(
    load_id: int,
    request: Request,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    x_consignment_id: str = Header(alias="X-Consignment-Id"),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> DocumentOut:
    load = own_load(db, ctx, load_id)
    if load.state != "delivered_pending_verification":
        raise HTTPException(status_code=409, detail="POD photos are uploaded after POD submission")
    if not x_consignment_id.isdigit():
        raise HTTPException(status_code=422, detail="X-Consignment-Id header is required")
    c = own_consignment(db, ctx, int(x_consignment_id))
    if c.load_id != load.id:
        raise HTTPException(status_code=404, detail="consignment is not on this load")
    require_idempotency(db, idempotency_key, f"POST /loads/{load_id}/pod-photos", ctx.tenant_id)

    body = await _read_capped_body(request, "photo")
    declared = request.headers.get("content-type", "").split(";")[0].strip()
    mime = _verify_upload_mime(body, declared, POD_PHOTO_MIMES)
    sha = hashlib.sha256(body).hexdigest()
    key = f"{ctx.tenant_id}/pod_photo/{sha}.bin"
    try:
        get_object_store().put(key, body)
    except ObjectExistsError:
        # content-addressed: same bytes already stored — reuse, keep chain going
        pass
    doc = _add_document(db, ctx.tenant_id, c.buyer_tenant_id, c.id, "pod_photo", key,
                        sha, len(body), mime)
    db.flush()
    out = _doc_out(doc)
    db.commit()
    return out


@router.post("/consignments/{consignment_id}/pod/request-otp")
def request_pod_otp(
    consignment_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    c = own_consignment(db, ctx, consignment_id)
    require_idempotency(db, idempotency_key, f"POST /consignments/{consignment_id}/pod/request-otp", ctx.tenant_id)
    if c.load_id is None:
        raise HTTPException(status_code=409, detail="consignment is not on a load")
    load = own_load(db, ctx, c.load_id)
    if load.state != "delivered_pending_verification":
        raise HTTPException(status_code=409, detail="POD OTP is requested after POD submission")
    recent = db.scalar(
        select(func.count()).select_from(DeliveryOtp).where(
            DeliveryOtp.consignment_id == c.id,
            DeliveryOtp.created_at > utcnow() - timedelta(hours=1),
        )
    )
    if recent >= settings.pod_otp_hourly_limit:
        raise HTTPException(status_code=429, detail="POD OTP rate limit exceeded, try later")
    phone = db.execute(text("SELECT tenant_owner_phone(:t)"), {"t": c.buyer_tenant_id}).scalar()
    if not phone:
        raise HTTPException(status_code=409, detail="buyer has no registered owner phone")
    code = identity_auth.generate_otp()
    db.add(
        DeliveryOtp(
            tenant_id=ctx.tenant_id,
            consignment_id=c.id,
            phone=phone,
            code_hash=identity_auth.hash_otp(phone, code),
            expires_at=utcnow() + timedelta(minutes=settings.otp_expire_minutes),
            created_at=utcnow(),
        )
    )
    db.commit()
    identity_auth.log_dev_otp(phone, "pod_delivery", code)
    identity_auth.deliver_otp(phone, code, "pod_delivery")
    return {"detail": "otp sent to the buyer's registered phone"}


@router.post("/consignments/{consignment_id}/pod/verify", response_model=PodVerifyOut)
def verify_pod(
    consignment_id: int,
    payload: PodVerifyIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> PodVerifyOut:
    """The only path out of delivered_pending_verification: stored photo +
    single-use buyer OTP with attempt limit and atomic consume (M1-style)."""
    c = own_consignment(db, ctx, consignment_id)
    require_idempotency(db, idempotency_key, f"POST /consignments/{consignment_id}/pod/verify", ctx.tenant_id)
    if c.load_id is None:
        raise HTTPException(status_code=409, detail="consignment is not on a load")
    load = own_load(db, ctx, c.load_id)
    if load.state != "delivered_pending_verification":
        raise HTTPException(status_code=409, detail="load is not pending POD verification")
    if c.pod_verified_at is not None:
        raise HTTPException(status_code=409, detail="consignment already verified")
    has_photo = db.scalar(
        select(Document.id).where(Document.consignment_id == c.id, Document.doc_type == "pod_photo")
    )
    if has_photo is None:
        raise HTTPException(status_code=403, detail="no stored POD photo for this consignment")

    otp = db.scalar(
        select(DeliveryOtp)
        .where(DeliveryOtp.consignment_id == c.id, DeliveryOtp.consumed_at.is_(None),
               DeliveryOtp.expires_at > utcnow())
        .order_by(DeliveryOtp.id.desc())
    )
    if otp is None or otp.code_hash != identity_auth.hash_otp(otp.phone, payload.code):
        if otp is not None:
            db.execute(
                text(
                    "UPDATE delivery_otps SET attempts = attempts + 1, "
                    "consumed_at = CASE WHEN attempts + 1 >= :max THEN now() "
                    "ELSE consumed_at END "
                    "WHERE id = :id AND consumed_at IS NULL"
                ),
                {"max": settings.otp_max_verify_attempts, "id": otp.id},
            )
            db.commit()
        raise HTTPException(status_code=401, detail="invalid or expired POD code")
    consumed = db.execute(
        text(
            "UPDATE delivery_otps SET consumed_at = now() "
            "WHERE id = :id AND consumed_at IS NULL RETURNING id"
        ),
        {"id": otp.id},
    ).fetchone()
    if consumed is None:
        raise HTTPException(status_code=401, detail="invalid or expired POD code")

    c.pod_verified_at = utcnow()
    remaining = db.execute(
        text(
            "SELECT count(*) FROM consignments WHERE load_id = :l AND pod_verified_at IS NULL"
        ),
        {"l": load.id},
    ).scalar()
    if remaining == 0:
        load.state = "delivered"
        load.delivered_at = utcnow()
        db.add(
            OutboxEvent(
                topic="pod.verified",
                payload={
                    "load_id": load.id,
                    "supplier_tenant_id": load.tenant_id,
                    "consignment_ids": [
                        r[0] for r in db.execute(
                            text("SELECT id FROM consignments WHERE load_id = :l"), {"l": load.id}
                        ).fetchall()
                    ],
                },
                created_at=utcnow(),
            )
        )
    out = PodVerifyOut(
        consignment_id=c.id,
        pod_verified=True,
        load_id=load.id,
        load_state=load.state,
    )
    db.commit()
    return out


# ---------- check-post pings ----------

@router.post("/loads/{load_id}/checkpost", response_model=CheckpostOut)
def add_checkpost(
    load_id: int,
    payload: CheckpostCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> CheckpostOut:
    load = own_load(db, ctx, load_id)
    if load.state not in ("in_transit", "delivered_pending_verification"):
        raise HTTPException(status_code=409, detail="check-post pings happen while the truck moves")
    require_idempotency(db, idempotency_key, f"POST /loads/{load_id}/checkpost", ctx.tenant_id)
    pinged_at = utcnow()
    cp = LoadCheckpost(
        tenant_id=ctx.tenant_id, load_id=load.id, name=payload.name,
        note=payload.note.strip(), pinged_at=pinged_at, created_at=utcnow(),
    )
    db.add(cp)
    db.flush()
    out = CheckpostOut(
        id=cp.id, name=cp.name, note=cp.note,
        pinged_at=pinged_at.isoformat(),
        pinged_at_bs=bs_date_str(db, pinged_at),
    )
    db.commit()
    return out


@router.get("/loads/{load_id}/checkposts", response_model=list[CheckpostOut])
def list_checkposts(
    load_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[CheckpostOut]:
    load = own_load(db, ctx, load_id)
    rows = list(
        db.scalars(
            select(LoadCheckpost)
            .where(LoadCheckpost.load_id == load.id)
            .order_by(LoadCheckpost.pinged_at.desc())
            .limit(limit)
        )
    )
    return [
        CheckpostOut(
            id=r.id, name=r.name, note=r.note,
            pinged_at=r.pinged_at.isoformat(),
            pinged_at_bs=bs_date_str(db, r.pinged_at),
        )
        for r in rows
    ]
