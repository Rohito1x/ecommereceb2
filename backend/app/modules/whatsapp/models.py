"""WhatsApp Cloud API models: the dedup log and buyer-owned order drafts."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.models import Base

DRAFT_PENDING = "draft_pending_human_confirmation"


class WhatsappMessage(Base):
    """Platform-level inbound log + dedup (no RLS, like the outbox): Meta
    retries the same message id and each retry must be a no-op, never an
    error."""

    __tablename__ = "whatsapp_messages"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(100), unique=True)
    wa_phone: Mapped[str] = mapped_column(String(15))
    kind: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrderDraft(Base):
    """Inbound order-book photo intake, buyer-owned (RLS). Human confirmation
    required — nothing here auto-creates an order (AGENTS.md §3.8)."""

    __tablename__ = "order_drafts"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # buyer
    status: Mapped[str] = mapped_column(String(32), default=DRAFT_PENDING)
    source_message_id: Mapped[str] = mapped_column(String(100))
    caption: Mapped[str] = mapped_column(String(500), default="")
    photo_key: Mapped[str] = mapped_column(String(300))
    photo_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_order_drafts_tenant", "tenant_id"),)
