"""Journal posting service — the single path every ledger entry goes through.

Zero-sum is validated here (422 before touching the DB) and again by the
deferred constraint trigger at commit. Signed paisa: debit positive, credit
negative. No UPDATE/DELETE exists on journals at any layer.
"""

from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow

from .models import JournalEntry, JournalLine


@dataclass
class LineSpec:
    account_code: int
    amount: int
    buyer_tenant_id: int | None = None
    memo: str = ""
    external_invoice_no: str | None = None
    ref_type: str | None = None
    ref_id: int | None = None


def post_journal(
    db: Session,
    tenant_id: int,
    entry_type: str,
    memo: str,
    entry_date: datetime,
    lines: list[LineSpec],
    external_invoice_no: str | None = None,
    ref_type: str | None = None,
    ref_id: int | None = None,
) -> JournalEntry:
    if len(lines) < 2:
        raise HTTPException(status_code=422, detail="a journal needs at least two lines")
    if any(line.amount == 0 for line in lines):
        raise HTTPException(status_code=422, detail="journal lines must be non-zero")
    if sum(line.amount for line in lines) != 0:
        raise HTTPException(
            status_code=422,
            detail=f"unbalanced journal: sum={sum(line.amount for line in lines)} (AGENTS.md 3.3)",
        )
    entry = JournalEntry(
        tenant_id=tenant_id,
        entry_type=entry_type,
        memo=memo,
        external_invoice_no=external_invoice_no,
        ref_type=ref_type,
        ref_id=ref_id,
        entry_date=entry_date,
        created_at=utcnow(),
    )
    db.add(entry)
    db.flush()
    for line in lines:
        db.add(
            JournalLine(
                entry_id=entry.id,
                tenant_id=tenant_id,
                buyer_tenant_id=line.buyer_tenant_id,
                account_code=line.account_code,
                amount=line.amount,
                memo=line.memo or memo,
                external_invoice_no=line.external_invoice_no or external_invoice_no,
                ref_type=line.ref_type or ref_type,
                ref_id=line.ref_id or ref_id,
                entry_date=entry_date,
                created_at=utcnow(),
            )
        )
    return entry


def outstanding_for_order(db: Session, tenant_id: int, order_id: int) -> int:
    """Signed paisa: positive = buyer still owes for this order."""
    return db.execute(
        text(
            "SELECT coalesce(sum(amount), 0) FROM journal_lines "
            "WHERE tenant_id = :t AND account_code = 1200 AND ref_type = 'order' "
            "AND ref_id = :o"
        ),
        {"t": tenant_id, "o": order_id},
    ).scalar()
