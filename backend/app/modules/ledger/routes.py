"""Udharo ledger, aging, Tally/BUSY export, settlements, site ledgers, and the
consented bank credit packager. Money is BIGINT paisa everywhere; aging and
export derive from journal lines (single source of truth)."""

import csv
import hashlib
import io
from datetime import UTC, date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.csvutil import csv_safe
from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.money import format_npr
from app.core.timeutil import utcnow
from app.models import OutboxEvent
from app.modules.catalog_orders.models import Order
from app.modules.compliance.models import Document
from app.modules.identity.auth import (
    UserContext,
    ensure_seller_active,
    ensure_wholesaler,
    require_tenant_owner,
)
from app.modules.pooling.models import Consignment
from app.modules.pooling.routes import bs_date_str

from .models import (
    ACCOUNT_CARRIER_PAYABLE,
    ACCOUNT_CASH,
    ACCOUNT_FREIGHT_CLEARING,
    ACCOUNT_UDHARO,
    BankConsent,
    CarrierSettlement,
    JournalEntry,
    JournalLine,
    SiteLedger,
    SiteLedgerLine,
)
from .schemas import (
    ConsentIn,
    InvoiceLinkIn,
    ReceiptIn,
    SettlementConfirmIn,
    SiteEntryIn,
    SiteIn,
)
from .service import LineSpec, outstanding_for_order, post_journal

router = APIRouter()

GENESIS = "0" * 64
AGING_BUCKETS = ((30, "0-30"), (60, "31-60"), (90, "61-90"), (None, "90+"))


def _bucket(days_old: int) -> str:
    for limit, label in AGING_BUCKETS:
        if limit is None or days_old <= limit:
            return label
    return "90+"


def _entry_out(db: Session, entry: JournalEntry) -> dict:
    lines = list(
        db.scalars(select(JournalLine).where(JournalLine.entry_id == entry.id).order_by(JournalLine.id))
    )
    return {
        "id": entry.id,
        "entry_type": entry.entry_type,
        "memo": entry.memo,
        "external_invoice_no": entry.external_invoice_no,
        "ref_type": entry.ref_type,
        "ref_id": entry.ref_id,
        "entry_date": entry.entry_date.isoformat(),
        "created_at": entry.created_at.isoformat(),
        "lines": [
            {
                "id": l.id,
                "account_code": l.account_code,
                "amount": l.amount,
                "buyer_tenant_id": l.buyer_tenant_id,
                "memo": l.memo,
                "external_invoice_no": l.external_invoice_no,
                "ref_type": l.ref_type,
                "ref_id": l.ref_id,
                "entry_date": l.entry_date.isoformat(),
            }
            for l in lines
        ],
    }


# ---------- udharo invoices + receipts ----------

@router.post("/ledger/udharo-invoice")
def link_udharo_invoice(
    payload: InvoiceLinkIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Link a confirmed order to its external Tally/BUSY invoice and post the
    udharo journal: dr 1200 buyer / cr 4000 goods trade reference."""
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /ledger/udharo-invoice", ctx.tenant_id)
    order = db.get(Order, payload.order_id)  # RLS: our own orders
    if order is None or order.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="order not found")
    if order.state != "confirmed":
        raise HTTPException(status_code=409, detail="only a confirmed order can be invoiced")
    if outstanding_for_order(db, ctx.tenant_id, order.id) != 0:
        raise HTTPException(status_code=409, detail="order already linked to an invoice")

    entry_date = (
        datetime.fromisoformat(payload.invoice_date).replace(tzinfo=UTC)
        if payload.invoice_date
        else utcnow()
    )
    entry = post_journal(
        db,
        ctx.tenant_id,
        "udharo_sale",
        f"goods on udharo, invoice {payload.external_invoice_no}",
        entry_date,
        [
            LineSpec(ACCOUNT_UDHARO, order.total_paisa, buyer_tenant_id=order.buyer_tenant_id,
                     ref_type="order", ref_id=order.id),
            LineSpec(4000, -order.total_paisa, ref_type="order", ref_id=order.id),
        ],
        external_invoice_no=payload.external_invoice_no,
        ref_type="order",
        ref_id=order.id,
    )
    out = _entry_out(db, entry)  # build before commit: tenant GUC clears there
    db.commit()
    return out


@router.post("/ledger/receipts")
def record_receipt(
    payload: ReceiptIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Dealer payment with partial allocation across invoices. Allocation is
    refused beyond what the order still owes (udharo never goes negative)."""
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /ledger/receipts", ctx.tenant_id)
    for alloc in payload.allocations:
        outstanding = outstanding_for_order(db, ctx.tenant_id, alloc.order_id)
        if outstanding <= 0:
            raise HTTPException(
                status_code=422, detail=f"order {alloc.order_id} has no outstanding udharo"
            )
        if alloc.amount_paisa > outstanding:
            raise HTTPException(
                status_code=422,
                detail=f"allocation {alloc.amount_paisa} for order {alloc.order_id} "
                f"exceeds outstanding {outstanding}",
            )
    lines = [
        LineSpec(ACCOUNT_CASH, payload.amount_paisa, memo=f"{payload.method} {payload.reference}")
    ]
    for alloc in payload.allocations:
        inv = db.execute(
            text(
                "SELECT external_invoice_no FROM journal_lines WHERE account_code = 1200 "
                "AND ref_type = 'order' AND ref_id = :o AND external_invoice_no IS NOT NULL LIMIT 1"
            ),
            {"o": alloc.order_id},
        ).scalar()
        lines.append(
            LineSpec(ACCOUNT_UDHARO, -alloc.amount_paisa, buyer_tenant_id=payload.buyer_tenant_id,
                     memo=f"receipt {payload.reference}", external_invoice_no=inv,
                     ref_type="order", ref_id=alloc.order_id)
        )
    entry = post_journal(
        db, ctx.tenant_id, "receipt", f"receipt {payload.method} {payload.reference}",
        utcnow(), lines,
    )
    out = _entry_out(db, entry)
    db.commit()
    return out


# ---------- journals, aging, buyer view, export ----------

@router.get("/ledger/journals")
def list_journals(
    entry_type: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    """Supplier books. Buyers never reach this (they see /ledger/my)."""
    from app.modules.identity.auth import ensure_supplier

    ensure_supplier(db, ctx)
    q = select(JournalEntry).order_by(JournalEntry.id.desc())
    if entry_type:
        q = q.where(JournalEntry.entry_type == entry_type)
    return [_entry_out(db, e) for e in db.scalars(q.limit(limit))]


@router.get("/ledger/journals/{entry_id}")
def get_journal(
    entry_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    from app.modules.identity.auth import ensure_supplier

    ensure_supplier(db, ctx)
    entry = db.get(JournalEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="journal not found")
    return _entry_out(db, entry)


@router.post("/ledger/journals/{entry_id}/reverse")
def reverse_journal(
    entry_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Disputes/corrections post a mirrored negated entry — posted journals
    are never edited (INSERT-only privileges at the DB level)."""
    from app.modules.identity.auth import ensure_supplier

    ensure_supplier(db, ctx)
    require_idempotency(db, idempotency_key, f"POST /ledger/journals/{entry_id}/reverse", ctx.tenant_id)
    entry = db.get(JournalEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="journal not found")
    if entry.entry_type == "reversal":
        raise HTTPException(status_code=409, detail="cannot reverse a reversal")
    lines = list(db.scalars(select(JournalLine).where(JournalLine.entry_id == entry.id)))
    rev = post_journal(
        db, ctx.tenant_id, "reversal", f"reversal of journal {entry.id}: {entry.memo}",
        utcnow(),
        [
            LineSpec(
                l.account_code, -l.amount, buyer_tenant_id=l.buyer_tenant_id,
                memo=l.memo, external_invoice_no=l.external_invoice_no,
                ref_type=l.ref_type, ref_id=l.ref_id,
            )
            for l in lines
        ],
        ref_type="journal",
        ref_id=entry.id,
    )
    db.add(OutboxEvent(topic="journal.reversed",
                       payload={"reversal_id": rev.id, "original_id": entry.id},
                       created_at=utcnow()))
    out = _entry_out(db, rev)
    db.commit()
    return out


@router.get("/ledger/udharo/aging")
def udharo_aging(
    buyer_tenant_id: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    from app.modules.identity.auth import ensure_supplier

    ensure_supplier(db, ctx)
    sql = (
        "SELECT jl.ref_id AS order_id, jl.buyer_tenant_id, "
        "min(jl.entry_date) AS invoiced_at, sum(jl.amount) AS outstanding, "
        "max(jl.external_invoice_no) AS external_invoice_no "
        "FROM journal_lines jl WHERE jl.tenant_id = :t AND jl.account_code = 1200 "
        "AND jl.ref_type = 'order'"
    )
    params: dict = {"t": ctx.tenant_id}
    if buyer_tenant_id is not None:
        sql += " AND jl.buyer_tenant_id = :b"
        params["b"] = buyer_tenant_id
    sql += " GROUP BY jl.ref_id, jl.buyer_tenant_id ORDER BY min(jl.entry_date) LIMIT :l"
    params["l"] = limit
    rows = db.execute(text(sql), params).fetchall()
    now = utcnow()
    out = []
    for order_id, buyer, invoiced_at, outstanding, inv_no in rows:
        outstanding = int(outstanding or 0)
        out.append(
            {
                "order_id": order_id,
                "buyer_tenant_id": buyer,
                "external_invoice_no": inv_no,
                "outstanding_paisa": outstanding,
                "bucket": _bucket((now - invoiced_at).days) if outstanding > 0 else "settled",
            }
        )
    return out


@router.get("/ledger/my")
def my_ledger(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    """Buyer view: only the lines about them (two-sided RLS), never the
    supplier's books."""
    lines = list(
        db.scalars(select(JournalLine).where(JournalLine.buyer_tenant_id == ctx.tenant_id)
                   .order_by(JournalLine.id.desc()).limit(limit))
    )
    balance = db.execute(
        text(
            "SELECT coalesce(sum(amount), 0) FROM journal_lines "
            "WHERE buyer_tenant_id = :b AND account_code = 1200"
        ),
        {"b": ctx.tenant_id},
    ).scalar()
    return {
        "balance_paisa": int(balance),
        "lines": [
            {
                "id": l.id,
                "entry_date": l.entry_date.isoformat(),
                "account_code": l.account_code,
                "amount": l.amount,
                "memo": l.memo,
                "external_invoice_no": l.external_invoice_no,
                "ref_type": l.ref_type,
                "ref_id": l.ref_id,
            }
            for l in lines
        ],
    }


@router.get("/ledger/export")
def tally_export(
    limit: int = Query(default=500, ge=1, le=5000),
    from_date: date | None = Query(default=None, description="AD date, inclusive"),
    to_date: date | None = Query(default=None, description="AD date, inclusive"),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> Response:
    """One-click voucher CSV for TallyPrime/BUSY import: UTC + BS dates, buyer
    PAN, external invoice refs, NPR-formatted paisa. Official VAT billing
    stays in the seller's IRD-listed system — this is the trade record.
    Optional AD date bounds filter on the voucher date (both inclusive)."""
    from app.modules.identity.auth import ensure_supplier

    ensure_supplier(db, ctx)
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=422, detail="from_date must be on or before to_date")
    stmt = select(JournalEntry)
    if from_date:
        stmt = stmt.where(
            JournalEntry.entry_date >= datetime.combine(from_date, time.min, tzinfo=UTC)
        )
    if to_date:
        stmt = stmt.where(
            JournalEntry.entry_date
            < datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=UTC)
        )
    entries = list(db.scalars(stmt.order_by(JournalEntry.id).limit(limit)))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["voucher_date_utc", "voucher_date_bs", "voucher_type", "external_invoice_no",
         "ref", "buyer_name", "buyer_pan", "debit_account", "credit_account",
         "amount_npr", "memo"]
    )
    for e in entries:
        lines = list(db.scalars(select(JournalLine).where(JournalLine.entry_id == e.id)))
        debits = [l for l in lines if l.amount > 0]
        credits = [l for l in lines if l.amount < 0]
        buyer_id = next((l.buyer_tenant_id for l in lines if l.buyer_tenant_id), None)
        buyer_name = buyer_pan = ""
        if buyer_id:
            brief = db.execute(text("SELECT name, pan FROM tenant_brief(:t)"), {"t": buyer_id}).fetchone()
            buyer_name, buyer_pan = brief[0], brief[1] or ""
        writer.writerow(
            [
                csv_safe(e.entry_date.isoformat()),
                csv_safe(bs_date_str(db, e.entry_date)),
                csv_safe(e.entry_type),
                csv_safe(e.external_invoice_no or ""),
                csv_safe(f"{e.ref_type}:{e.ref_id}" if e.ref_type else ""),
                csv_safe(buyer_name),
                csv_safe(buyer_pan),
                csv_safe(";".join(str(l.account_code) for l in debits)),
                csv_safe(";".join(str(l.account_code) for l in credits)),
                csv_safe(format_npr(sum(l.amount for l in debits))),
                csv_safe(e.memo),
            ]
        )
    return Response(
        content=out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="himagiri_ledger.csv"'},
    )


# ---------- carrier settlements ----------

@router.get("/settlements")
def list_settlements(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    from app.modules.identity.auth import ensure_supplier

    ensure_supplier(db, ctx)
    rows = list(
        db.scalars(select(CarrierSettlement).order_by(CarrierSettlement.id.desc()).limit(limit))
    )
    return [_settlement_out(s) for s in rows]


def _settlement_out(s: CarrierSettlement) -> dict:
    return {
        "id": s.id,
        "load_id": s.load_id,
        "amount_paisa": s.amount_paisa,
        "rail": s.rail,
        "status": s.status,
        "due_at": s.due_at.isoformat(),
        "bank_ref": s.bank_ref,
        "settled_at": s.settled_at.isoformat() if s.settled_at else None,
        "created_at": s.created_at.isoformat(),
    }


@router.post("/settlements/{settlement_id}/confirm")
def confirm_settlement(
    settlement_id: int,
    payload: SettlementConfirmIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """The only way a settlement settles: an explicit human/bank confirmation
    with a reference — Himagiri holds no wallet and executes no payouts."""
    from app.modules.identity.auth import ensure_supplier

    ensure_supplier(db, ctx)
    s = db.get(CarrierSettlement, settlement_id)
    if s is None:
        raise HTTPException(status_code=404, detail="settlement not found")
    if s.status != "pending_bank_payout":
        raise HTTPException(status_code=409, detail="settlement is not pending")
    rail = payload.rail or s.rail
    load_count = db.execute(
        text("SELECT count(*) FROM loads WHERE tenant_id = :t"), {"t": ctx.tenant_id},
    ).scalar()
    if load_count > 20 and rail == "principal":
        raise HTTPException(
            status_code=403,
            detail="NRB Payment-Related Work Licensing Policy 2079: from load 21 the "
                   "settlement must run through a licensed bank tripartite escrow/nodal "
                   "account or an NRB-licensed PSP",
        )
    require_idempotency(db, idempotency_key, f"POST /settlements/{settlement_id}/confirm", ctx.tenant_id)
    s.rail = rail
    s.status = "settled"
    s.bank_ref = payload.bank_ref
    s.settled_at = utcnow()
    # payout journal: principal rail pays from bank confirmations (1100); the
    # escrow/PSP rails pay out of Freight clearing (2300) — agency and
    # principal never mix.
    debit_account = ACCOUNT_CASH if rail == "principal" else ACCOUNT_FREIGHT_CLEARING
    post_journal(
        db, ctx.tenant_id, "carrier_payout",
        f"carrier settlement {s.id} via {rail}, bank ref {payload.bank_ref}",
        utcnow(),
        [
            LineSpec(debit_account, s.amount_paisa),
            LineSpec(ACCOUNT_CARRIER_PAYABLE, -s.amount_paisa),
        ],
        ref_type="settlement",
        ref_id=s.id,
    )
    db.add(OutboxEvent(
        topic="settlement.settled",
        payload={"settlement_id": s.id, "load_id": s.load_id, "rail": rail,
                 "amount_paisa": s.amount_paisa},
        created_at=utcnow(),
    ))
    out = _settlement_out(s)
    db.commit()
    return out


# ---------- contractor site ledgers (wholesaler-only) ----------

@router.post("/sites", status_code=201)
def create_site(
    payload: SiteIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    require_idempotency(db, idempotency_key, "POST /sites", ctx.tenant_id)
    site = SiteLedger(tenant_id=ctx.tenant_id, name=payload.name,
                      contractor_name=payload.contractor_name,
                      contractor_phone=payload.contractor_phone,
                      address=payload.address)
    db.add(site)
    db.flush()
    out = _site_out(db, site)
    db.commit()
    return out


def _site_out(db: Session, site: SiteLedger) -> dict:
    balance = db.execute(
        text("SELECT coalesce(sum(amount_paisa), 0) FROM site_ledger_lines "
             "WHERE site_ledger_id = :s"),
        {"s": site.id},
    ).scalar()
    return {
        "id": site.id,
        "name": site.name,
        "contractor_name": site.contractor_name,
        "contractor_phone": site.contractor_phone,
        "address": site.address,
        "balance_paisa": int(balance),
    }


@router.post("/sites/{site_id}/entries", status_code=201)
def add_site_entry(
    site_id: int,
    payload: SiteEntryIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    require_idempotency(db, idempotency_key, f"POST /sites/{site_id}/entries", ctx.tenant_id)
    site = db.get(SiteLedger, site_id)  # RLS: wholesaler-owned only
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    line = SiteLedgerLine(tenant_id=ctx.tenant_id, site_ledger_id=site.id,
                          memo=payload.memo, amount_paisa=payload.amount_paisa,
                          entry_date=utcnow(), created_at=utcnow())
    db.add(line)
    db.flush()
    out = {
        "id": line.id,
        "site_ledger_id": site.id,
        "memo": line.memo,
        "amount_paisa": line.amount_paisa,
        "entry_date": line.entry_date.isoformat(),
    }
    db.commit()
    return out


@router.get("/sites")
def list_sites(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    return [_site_out(db, s) for s in
            db.scalars(select(SiteLedger).order_by(SiteLedger.id.desc()).limit(limit))]


@router.get("/sites/{site_id}")
def get_site(
    site_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    site = db.get(SiteLedger, site_id)
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    lines = list(
        db.scalars(select(SiteLedgerLine).where(SiteLedgerLine.site_ledger_id == site.id)
                   .order_by(SiteLedgerLine.id.desc()).limit(limit))
    )
    return {
        **_site_out(db, site),
        "lines": [
            {"id": l.id, "memo": l.memo, "amount_paisa": l.amount_paisa,
             "entry_date": l.entry_date.isoformat()}
            for l in lines
        ],
    }


# ---------- bank consents + credit packager ----------

@router.post("/credit/consents", status_code=201)
def create_consent(
    payload: ConsentIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    require_idempotency(db, idempotency_key, "POST /credit/consents", ctx.tenant_id)
    ensure_wholesaler(db, ctx)
    expires_at = datetime.fromisoformat(payload.expires_at)
    if expires_at <= utcnow():
        raise HTTPException(status_code=422, detail="expires_at must be in the future")
    consent = BankConsent(tenant_id=ctx.tenant_id, bank_name=payload.bank_name,
                           expires_at=expires_at, created_at=utcnow())
    db.add(consent)
    db.flush()
    out = _consent_out(consent)
    db.commit()
    return out


def _consent_out(c: BankConsent) -> dict:
    return {
        "id": c.id,
        "bank_name": c.bank_name,
        "expires_at": c.expires_at.isoformat(),
        "revoked_at": c.revoked_at.isoformat() if c.revoked_at else None,
        "created_at": c.created_at.isoformat(),
    }


@router.post("/credit/consents/{consent_id}/revoke")
def revoke_consent(
    consent_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Revocation is the audit record; generated packs are never stored, so
    there is nothing left to delete afterwards."""
    ensure_wholesaler(db, ctx)
    require_idempotency(db, idempotency_key, f"POST /credit/consents/{consent_id}/revoke", ctx.tenant_id)
    c = db.get(BankConsent, consent_id)  # RLS: borrower-owned
    if c is None:
        raise HTTPException(status_code=404, detail="consent not found")
    if c.revoked_at is None:
        c.revoked_at = utcnow()
    out = _consent_out(c)
    db.commit()
    return out


@router.get("/credit/consents")
def list_consents(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[dict]:
    ensure_wholesaler(db, ctx)
    return [_consent_out(c) for c in
            db.scalars(select(BankConsent).order_by(BankConsent.id.desc()).limit(limit))]


@router.get("/credit/file")
def credit_file(
    consent_id: int = Query(),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    """Facts only, generated on the fly: 12-month order volume, verified-POD
    rate, udharo receipts/aging, disputes, and the M4 document hash-chain
    integrity verified live. No score, no recommendation, no bank API."""
    ensure_wholesaler(db, ctx)
    consent = db.get(BankConsent, consent_id)
    if consent is None or consent.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=404, detail="consent not found")
    if consent.revoked_at is not None:
        raise HTTPException(status_code=403, detail="consent revoked")
    if consent.expires_at <= utcnow():
        raise HTTPException(status_code=403, detail="consent expired")

    since = utcnow() - timedelta(days=365)
    brief = db.execute(text("SELECT name, pan FROM tenant_brief(:t)"), {"t": ctx.tenant_id}).fetchone()
    orders = db.execute(
        text(
            "SELECT count(*), coalesce(sum(total_paisa), 0) FROM orders "
            "WHERE buyer_tenant_id = :b AND created_at >= :s AND state <> 'cancelled'"
        ),
        {"b": ctx.tenant_id, "s": since},
    ).fetchone()
    receipts = db.execute(
        text(
            "SELECT count(*), coalesce(sum(-amount), 0) FROM journal_lines "
            "WHERE buyer_tenant_id = :b AND account_code = 1200 AND amount < 0 "
            "AND entry_date >= :s"
        ),
        {"b": ctx.tenant_id, "s": since},
    ).fetchone()
    disputes = db.execute(
        text(
            "SELECT count(*) FROM journal_lines jl JOIN journal_entries je "
            "ON je.id = jl.entry_id WHERE jl.buyer_tenant_id = :b "
            "AND je.entry_type = 'reversal'",
        ),
        {"b": ctx.tenant_id},
    ).scalar()

    # consignments of the borrower's orders on delivered loads
    consignments = list(
        db.scalars(
            select(Consignment).where(Consignment.buyer_tenant_id == ctx.tenant_id)
        )
    )
    delivered = [c for c in consignments if c.pod_verified_at is not None]
    verified_rate = (
        float(len(delivered)) / len(consignments) if consignments else None
    )

    # live hash-chain verification over the borrower's documents
    chain_intact = True
    docs = list(
        db.scalars(
            select(Document)
            .where(Document.buyer_tenant_id == ctx.tenant_id)
            .order_by(Document.consignment_id, Document.seq)
        )
    )
    by_consignment: dict[int | None, list[Document]] = {}
    for d in docs:
        by_consignment.setdefault(d.consignment_id, []).append(d)
    for scope_docs in by_consignment.values():
        prev = GENESIS
        for d in scope_docs:
            expected = hashlib.sha256(f"{prev}:{d.sha256}:{d.doc_type}".encode()).hexdigest()
            if d.prev_hash != prev or d.doc_hash != expected:
                chain_intact = False
            prev = d.doc_hash

    # aging snapshot of what the borrower still owes (across suppliers)
    aging = {}
    rows = db.execute(
        text(
            "SELECT ref_id, min(entry_date), sum(amount) FROM journal_lines "
            "WHERE buyer_tenant_id = :b AND account_code = 1200 AND ref_type = 'order' "
            "GROUP BY ref_id"
        ),
        {"b": ctx.tenant_id},
    ).fetchall()
    for _order_id, invoiced_at, outstanding in rows:
        if int(outstanding or 0) > 0:
            aging[_bucket((utcnow() - invoiced_at).days)] = aging.get(_bucket((utcnow() - invoiced_at).days), 0) + 1

    return {
        "generated_at": utcnow().isoformat(),
        "bank_name": consent.bank_name,
        "consent": {
            "id": consent.id,
            "expires_at": consent.expires_at.isoformat(),
            "revoked_at": consent.revoked_at.isoformat() if consent.revoked_at else None,
        },
        "borrower": {"tenant_id": ctx.tenant_id, "name": brief[0], "pan": brief[1] or ""},
        "window_days": 365,
        "order_volume": {"count": orders[0], "total_paisa": int(orders[1])},
        "pod": {
            "consignments": len(consignments),
            "verified": len(delivered),
            "verified_rate": verified_rate,
        },
        "udharo": {
            "receipts_count": receipts[0],
            "receipts_total_paisa": int(receipts[1]),
            "aging_open_invoices": aging,
        },
        "disputes": int(disputes),
        "documents": {"chain_intact": chain_intact, "documents_checked": len(docs)},
        "no_lending_recommendation": True,
    }
