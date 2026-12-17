"""Core infrastructure models: declarative base, idempotency, outbox, BS↔AD calendar."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Identity,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.timeutil import utcnow


class Base(DeclarativeBase):
    pass


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(200))
    key: Mapped[str] = mapped_column(String(100))
    # NULL = unauthenticated/pre-tenant endpoints (e.g. platform admin);
    # NULLS NOT DISTINCT keeps NULL-scoped keys colliding (migration 0003)
    tenant_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        Index(
            "uq_idempotency_endpoint_key",
            "endpoint",
            "key",
            "tenant_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
    )


class OutboxEvent(Base):
    """SKIP LOCKED transactional outbox (AGENTS.md §2). Producers land in M2+."""
    __tablename__ = "outbox_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    topic: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_outbox_unprocessed", "processed_at"),)


class BsAdMonth(Base):
    """Deterministic BS↔AD lookup (AGENTS.md §3.5): month starts only, never offsets."""
    __tablename__ = "bs_ad_months"
    bs_year: Mapped[int] = mapped_column(Integer, primary_key=True)
    bs_month: Mapped[int] = mapped_column(Integer, primary_key=True)
    ad_start: Mapped[date] = mapped_column(Date)


class ObjectBlob(Base):
    """Write-once binary blob storage in PostgreSQL when HIMAGIRI_STORAGE_BACKEND=db."""

    __tablename__ = "object_blobs"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
