"""Compliance & Docs models (AGENTS.md §2 module 4): immutable documents with
an append-only hash chain, delivery OTPs, check-post pings.

documents is two-sided (supplier OR buyer) like consignments — buyers read
their consignments' bilties and POD photos. delivery_otps and load_checkposts
are supplier-only.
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


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # supplier
    buyer_tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    consignment_id: Mapped[int | None] = mapped_column(ForeignKey("consignments.id"), nullable=True)
    doc_type: Mapped[str] = mapped_column(String(20))  # bilty|pod_photo|seller_contract
    # content-addressed: identical bytes may back several documents (e.g. one
    # photo reused across consignments); immutability lives in the store itself
    storage_key: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    mime_type: Mapped[str] = mapped_column(String(50))
    # append-only chain, scope = (tenant_id, consignment_id)
    seq: Mapped[int] = mapped_column(Integer)
    prev_hash: Mapped[str] = mapped_column(String(64))
    doc_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        Index("ix_documents_tenant", "tenant_id"),
        Index("ix_documents_consignment", "consignment_id"),
    )


class DeliveryOtp(Base):
    """Per-consignment buyer-verification OTP — mirrors M1's otp hardening:
    HMAC hash, expiry, attempt limit with atomic invalidate, atomic consume."""
    __tablename__ = "delivery_otps"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    consignment_id: Mapped[int] = mapped_column(ForeignKey("consignments.id"))
    phone: Mapped[str] = mapped_column(String(15))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LoadCheckpost(Base):
    """Driver/ops check-post ping (Mugling, Thankot, …) with UTC timestamp."""
    __tablename__ = "load_checkposts"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    load_id: Mapped[int] = mapped_column(ForeignKey("loads.id"))
    name: Mapped[str] = mapped_column(String(50))
    note: Mapped[str] = mapped_column(String(200), default="")
    pinged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_checkposts_load", "load_id"),)
