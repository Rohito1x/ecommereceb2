"""Module 2 — Catalog & Orders (AGENTS.md §2).

products/product_units/tier_prices are supplier-scoped (strict RLS); buyers
reach them only through SECURITY DEFINER dealer_catalog / resolve_dealer_price
(dealer-tier rate gating). orders/order_lines are two-sided: supplier tenant
OR buyer tenant. Money is BIGINT paisa; quantities are exact rationals.
No VAT fields — official VAT billing stays in Tally/BUSY (AGENTS.md §3.7).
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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.models import Base

UNITS = ("kg", "coil", "bundle", "piece", "foot", "bora", "carton")


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    sku: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(50))
    slug: Mapped[str | None] = mapped_column(String(120), nullable=True)
    title_np: Mapped[str | None] = mapped_column(String(250), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hsn_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    specs_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    moq_num: Mapped[int] = mapped_column(Integer, default=1)
    moq_den: Mapped[int] = mapped_column(Integer, default=1)
    indicative_min_paisa: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    indicative_max_paisa: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    default_unit: Mapped[str] = mapped_column(String(16), default="piece")
    delivery_note: Mapped[str | None] = mapped_column(String(250), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    is_festival_deal: Mapped[bool] = mapped_column(Boolean, default=False)
    festival_tag: Mapped[str | None] = mapped_column(String(40), nullable=True)
    image_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),)


class ProductUnit(Base):
    """SKU-specific conversion: qty in `unit` × (per_base_num/per_base_den) = base units."""
    __tablename__ = "product_units"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    unit: Mapped[str] = mapped_column(String(16))
    per_base_num: Mapped[int] = mapped_column(Integer)
    per_base_den: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("product_id", "unit", name="uq_product_units_product_unit"),)


class TierPrice(Base):
    """Dealer-tier rate card row: price for (product, tier, unit) in paisa."""
    __tablename__ = "tier_prices"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    tier_id: Mapped[int] = mapped_column(ForeignKey("dealer_tiers.id"))
    unit: Mapped[str] = mapped_column(String(16))
    price_paisa: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("product_id", "tier_id", "unit", name="uq_tier_prices"),)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # supplier
    buyer_tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    state: Mapped[str] = mapped_column(String(16), default="draft")
    channel: Mapped[str] = mapped_column(String(16), default="corridor")
    delivery_address_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    suraksha_status: Mapped[str] = mapped_column(String(24), default="eligible")
    total_paisa: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    lines: Mapped[list["OrderLine"]] = relationship(order_by="OrderLine.id")
    __table_args__ = (
        Index("ix_orders_tenant", "tenant_id"),
        Index("ix_orders_buyer", "buyer_tenant_id"),
    )


class OrderLine(Base):
    __tablename__ = "order_lines"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # supplier
    buyer_tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    unit: Mapped[str] = mapped_column(String(16))
    qty_num: Mapped[int] = mapped_column(Integer)
    qty_den: Mapped[int] = mapped_column(Integer, default=1)
    price_paisa: Mapped[int] = mapped_column(BigInteger)
    line_total_paisa: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_order_lines_order", "order_id"),)
