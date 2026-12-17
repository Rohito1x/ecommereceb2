"""Module 5 — Udharo Ledger & Exports (AGENTS.md §2 module 5).

Double-entry journals in BIGINT paisa with SUM(amount)=0 enforced twice
(service validation + a deferred DB constraint trigger). Agency (2300
Freight clearing) and principal (5000 Carrier cost) legs are strictly
separate. Posted journals are immutable (INSERT-only privileges); disputes
post reversing entries. Contractor site ledgers and bank consents are
wholesaler-owned; anchor suppliers have no path to them.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.models import Base

# chart of accounts (fixed codes; agency vs principal never mix)
ACCOUNT_CASH = 1100            # bank/payment confirmations
ACCOUNT_UDHARO = 1200          # receivable per buyer (dr = buyer owes)
ACCOUNT_CARRIER_PAYABLE = 2100
ACCOUNT_FREIGHT_CLEARING = 2300  # agency: bank escrow / NRB-licensed PSP pass-through
ACCOUNT_TRADE = 4000           # goods trade reference
ACCOUNT_CARRIER_COST = 5000    # principal: Himagiri's own carrier cost


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # supplier books
    entry_type: Mapped[str] = mapped_column(String(20))
    memo: Mapped[str] = mapped_column(String(200), default="")
    external_invoice_no: Mapped[str | None] = mapped_column(String(30), nullable=True)
    ref_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ref_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    entry_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_journal_entries_tenant", "tenant_id"),)


class JournalLine(Base):
    """buyer_tenant_id makes the line two-sided: a buyer sees exactly the
    lines about them, never the supplier's books."""
    __tablename__ = "journal_lines"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    buyer_tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    account_code: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(BigInteger)  # signed paisa: dr +, cr -
    memo: Mapped[str] = mapped_column(String(200), default="")
    external_invoice_no: Mapped[str | None] = mapped_column(String(30), nullable=True)
    ref_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ref_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    entry_date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        Index("ix_journal_lines_tenant", "tenant_id"),
        Index("ix_journal_lines_buyer", "buyer_tenant_id"),
        Index("ix_journal_lines_ref", "ref_type", "ref_id"),
    )


class CarrierSettlement(Base):
    """An instruction to pay the carrier within 48h of verified delivery —
    never an executed payout. Settling requires a human bank confirmation."""
    __tablename__ = "carrier_settlements"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    load_id: Mapped[int] = mapped_column(ForeignKey("loads.id"), unique=True)
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    rail: Mapped[str] = mapped_column(String(24))  # principal|bank_tripartite_escrow|nrb_psp
    status: Mapped[str] = mapped_column(String(20), default="pending_bank_payout")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    bank_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_settlements_tenant", "tenant_id"),)


class SiteLedger(Base):
    """Wholesaler-owned contractor site ledger — no contractor login, and
    anchor suppliers can never read it (RLS)."""
    __tablename__ = "site_ledgers"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # wholesaler
    name: Mapped[str] = mapped_column(String(100))
    contractor_name: Mapped[str] = mapped_column(String(100))
    contractor_phone: Mapped[str] = mapped_column(String(15))
    address: Mapped[str] = mapped_column(String(300), default="")


class SiteLedgerLine(Base):
    __tablename__ = "site_ledger_lines"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    site_ledger_id: Mapped[int] = mapped_column(ForeignKey("site_ledgers.id"))
    memo: Mapped[str] = mapped_column(String(200))
    amount_paisa: Mapped[int] = mapped_column(BigInteger)  # signed: due +, paid -
    entry_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_site_lines_site", "site_ledger_id"),)


class BankConsent(Base):
    """Bank-named, time-bound, revocable borrower consent (ECA/bank packager
    prerequisite). The revocation row is the audit record; packs are generated
    on demand and never stored, so there is nothing left to delete."""
    __tablename__ = "bank_consents"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # borrower
    bank_name: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_consents_tenant", "tenant_id"),)
