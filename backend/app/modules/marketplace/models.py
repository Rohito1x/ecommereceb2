"""Marketplace SQLAlchemy models matching 0009 & 0010 migrations.

All money columns use BigInteger (paisa) and timestamps use DateTime(timezone=True).
Every tenant-scoped table carries ENABLE + FORCE ROW LEVEL SECURITY.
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
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.timeutil import utcnow
from app.models import Base


class TradeHub(Base):
    __tablename__ = "trade_hubs"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    name_np: Mapped[str] = mapped_column(String(100))
    district: Mapped[str] = mapped_column(String(60))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class MarketCategory(Base):
    __tablename__ = "market_categories"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    name_np: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(300), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class SellerProfile(Base):
    __tablename__ = "seller_profiles"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), unique=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    trade_hub_id: Mapped[int] = mapped_column(ForeignKey("trade_hubs.id"))
    trust_seal: Mapped[bool] = mapped_column(Boolean, default=False)
    response_rate_pct: Mapped[int] = mapped_column(Integer, default=95)
    delivery_note: Mapped[str] = mapped_column(String(250), default="")
    logo_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    logo_mime_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MarketplaceSlab(Base):
    __tablename__ = "marketplace_slabs"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    unit: Mapped[str] = mapped_column(String(16))
    min_qty_num: Mapped[int] = mapped_column(Integer)
    min_qty_den: Mapped[int] = mapped_column(Integer, default=1)
    price_paisa: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        UniqueConstraint("product_id", "unit", "min_qty_num", "min_qty_den", name="uq_marketplace_slabs"),
        Index("ix_marketplace_slabs_prod", "product_id"),
    )


class ProductImage(Base):
    __tablename__ = "product_images"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    image_key: Mapped[str] = mapped_column(String(300))
    mime_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_product_images_prod", "product_id"),)


class Rfq(Base):
    __tablename__ = "rfqs"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id"), nullable=True)
    category: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(16))
    qty_num: Mapped[int] = mapped_column(Integer)
    qty_den: Mapped[int] = mapped_column(Integer, default=1)
    target_price_paisa: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    trade_hub_id: Mapped[int] = mapped_column(ForeignKey("trade_hubs.id"))
    notes: Mapped[str] = mapped_column(String(500), default="")
    state: Mapped[str] = mapped_column(String(16), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (Index("ix_rfqs_tenant", "tenant_id"),)


class RfqQuote(Base):
    __tablename__ = "rfq_quotes"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    rfq_id: Mapped[int] = mapped_column(ForeignKey("rfqs.id"))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    buyer_tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    unit: Mapped[str] = mapped_column(String(16))
    qty_num: Mapped[int] = mapped_column(Integer)
    qty_den: Mapped[int] = mapped_column(Integer, default=1)
    unit_price_paisa: Mapped[int] = mapped_column(BigInteger)
    total_paisa: Mapped[int] = mapped_column(BigInteger)
    delivery_days: Mapped[int] = mapped_column(Integer, default=3)
    notes: Mapped[str] = mapped_column(String(500), default="")
    state: Mapped[str] = mapped_column(String(16), default="submitted")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        UniqueConstraint("rfq_id", "tenant_id", name="uq_rfq_quote_seller"),
        Index("ix_rfq_quotes_rfq", "rfq_id"),
    )


class WhatsappInquiry(Base):
    __tablename__ = "whatsapp_inquiries"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    inquiry_code: Mapped[str] = mapped_column(String(24), unique=True)
    buyer_tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    wa_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    unit: Mapped[str] = mapped_column(String(16))
    qty_text: Mapped[str] = mapped_column(String(32))
    price_ref_paisa: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    message_text: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default="new")
    draft_order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_wa_inquiries_tenant", "tenant_id"),)


class CartItem(Base):
    __tablename__ = "cart_items"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    unit: Mapped[str] = mapped_column(String(16))
    qty_num: Mapped[int] = mapped_column(Integer)
    qty_den: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", "unit", name="uq_cart_items_tenant_prod_unit"),
        Index("ix_cart_items_tenant", "tenant_id"),
    )


class BuyerAddress(Base):
    __tablename__ = "buyer_addresses"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    label: Mapped[str] = mapped_column(String(60))
    district: Mapped[str] = mapped_column(String(60))
    hub_id: Mapped[int | None] = mapped_column(ForeignKey("trade_hubs.id"), nullable=True)
    address_line: Mapped[str] = mapped_column(String(300))
    contact_phone: Mapped[str] = mapped_column(String(15))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    __table_args__ = (Index("ix_buyer_addresses_tenant", "tenant_id"),)


class PaymentEvent(Base):
    __tablename__ = "payment_events"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    gateway: Mapped[str] = mapped_column(String(16))
    transaction_uuid: Mapped[str] = mapped_column(String(100), unique=True)
    purpose: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[int] = mapped_column(BigInteger)
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16), default="initiated")
    gateway_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (Index("ix_payment_events_tenant", "tenant_id"),)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str] = mapped_column(String(50))
    target_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    detail_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_audit_logs_tenant", "actor_tenant_id"),)
