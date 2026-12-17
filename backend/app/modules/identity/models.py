"""Module 1 — Identity & PAN/VAT KYC (AGENTS.md §2).

Money is BIGINT paisa. Timestamps are timestamptz UTC. Tenant-scoped tables
(tenants, users, seller_contracts, dealer_tiers, dealer_tier_assignments)
carry ENABLE+FORCE RLS; policies live in migration 0001.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.models import Base


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # 'supplier' | 'wholesaler' (CHECK in migration)
    name: Mapped[str] = mapped_column(String(200))
    pan: Mapped[str | None] = mapped_column(String(9), nullable=True)
    vat_registered: Mapped[bool] = mapped_column(default=False)
    kyc_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|verified|rejected
    kyc_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    kyc_verified_by_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    monthly_price_paisa: Mapped[int] = mapped_column(BigInteger, default=0)  # BIGINT paisa, never float
    can_buy: Mapped[bool] = mapped_column(Boolean, default=False)
    can_sell: Mapped[bool] = mapped_column(Boolean, default=False)
    trade_hub_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("trade_hubs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)  # NULL = platform admin
    phone: Mapped[str] = mapped_column(String(15), unique=True)  # normalized ASCII digits
    full_name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(16))  # platform_admin|owner|staff (CHECK in migration)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    email: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_users_tenant", "tenant_id"),)


class OtpCode(Base):
    """Auth infra — not tenant-scoped, no RLS. Codes are sha256-hashed, never stored plain."""
    __tablename__ = "otp_codes"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    phone: Mapped[str] = mapped_column(String(15))
    code_hash: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(20), default="login")  # login|signup|password_reset
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verify_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_otp_phone_created", "phone", "created_at"),)


class PurposeToken(Base):
    """Single-use OTP verification token for signup / password_reset (no RLS)."""
    __tablename__ = "purpose_tokens"
    token: Mapped[str] = mapped_column(String(96), primary_key=True)
    phone: Mapped[str] = mapped_column(String(15))
    purpose: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_purpose_tokens_phone", "phone", "purpose"),)


class AuthLoginAttempt(Base):
    """Per-phone password brute-force lockout counter (no RLS)."""
    __tablename__ = "auth_login_attempts"
    phone: Mapped[str] = mapped_column(String(15), primary_key=True)
    failed_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EmailOtpCode(Base):
    """Brevo email verification OTP hashes (auth infra, no RLS)."""
    __tablename__ = "email_otp_codes"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    code_hash: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(20), default="verify_email")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verify_attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_email_otp_created", "email", "created_at"),)


class EmailVerificationToken(Base):
    """Single-use verified email token for account signup (no RLS)."""
    __tablename__ = "email_verification_tokens"
    token: Mapped[str] = mapped_column(String(96), primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_email_ver_tokens_email", "email", "purpose"),)


class SessionToken(Base):
    """Auth infra — no RLS: looked up before a tenant context exists."""
    __tablename__ = "session_tokens"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tenant_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SellerContract(Base):
    """Electronic seller agreement per Electronic Commerce Act, 2081 (AGENTS.md §3.7)."""
    __tablename__ = "seller_contracts"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), unique=True)
    contract_version: Mapped[str] = mapped_column(String(50))
    terms_sha256: Mapped[str] = mapped_column(String(64))
    accepted_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DealerTier(Base):
    """Supplier-side rate tiers; catalog prices (M2) gate through these."""
    __tablename__ = "dealer_tiers"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    name: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_dealer_tier_tenant_name"),)


class DealerTierAssignment(Base):
    """Supplier→dealer tier, keyed by the dealer phone the supplier knows.
    A wholesaler's own customer book never appears here (RLS-scoped to supplier)."""
    __tablename__ = "dealer_tier_assignments"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    dealer_phone: Mapped[str] = mapped_column(String(15))
    tier_id: Mapped[int] = mapped_column(ForeignKey("dealer_tiers.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "dealer_phone", name="uq_dealer_assignment_phone"),)
