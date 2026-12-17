"""SaaS subscriptions & pilot caps.

- `tenant_subscriptions`: current plan per supplier tenant (wholesalers stay
  free forever and are not billed). Money is BIGINT paisa.
- `subscription_payments`: append-only renewal records (Fonepay/ConnectIPS
  bank reference). Himagiri records confirmations; it never moves money.

Both tables are tenant-scoped with ENABLE + FORCE RLS: a supplier reads only
its own rows, the platform admin (is_admin GUC) manages all of them.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.models import Base

SUBSCRIPTION_PLANS = ("pilot", "starter", "growth", "multi_branch")
PAYMENT_METHODS = ("fonepay", "connectips", "esewa")


class TenantSubscription(Base):
    __tablename__ = "tenant_subscriptions"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), unique=True)
    plan: Mapped[str] = mapped_column(String(20), default="pilot")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SubscriptionPayment(Base):
    """One human-confirmed renewal payment. Append-only (INSERT privilege only)."""

    __tablename__ = "subscription_payments"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    plan: Mapped[str] = mapped_column(String(20))
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str] = mapped_column(String(16))
    bank_ref: Mapped[str] = mapped_column(String(100))
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recorded_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        UniqueConstraint("tenant_id", "bank_ref", name="uq_subscription_payments_bank_ref"),
    )
