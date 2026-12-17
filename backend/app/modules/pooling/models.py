"""Module 3 — Zone LTL Pooling Engine (AGENTS.md §2).

Consignments (supplier OR buyer, like orders) are one confirmed order's
shipment; loads (supplier-only) pool compatible categories across 2–3
adjacent drop zones on weekly cutoffs. Money is BIGINT paisa, weights are
INTEGER grams, all human-entered — the platform never prices freight
autonomously (AI boundary, AGENTS.md §3.8).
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


class Zone(Base):
    """Platform reference (no RLS): Kathmandu drop zones with weekly cutoffs."""
    __tablename__ = "zones"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    adjacency_group: Mapped[str] = mapped_column(String(8))
    cutoff_weekday: Mapped[int] = mapped_column(Integer)  # 0=Monday
    cutoff_time: Mapped[str] = mapped_column(String(5))  # NPT 'HH:MM'


class CategoryCompat(Base):
    """Platform reference (no RLS): category → pooling compatibility group."""
    __tablename__ = "category_compat"
    category: Mapped[str] = mapped_column(String(50), primary_key=True)  # lowercase
    compat_group: Mapped[str] = mapped_column(String(30))


class Consignment(Base):
    __tablename__ = "consignments"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))  # supplier
    buyer_tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    delivery_address: Mapped[str] = mapped_column(String(500))
    declared_weight_g: Mapped[int] = mapped_column(Integer)
    freight_paisa: Mapped[int] = mapped_column(BigInteger)
    freight_status: Mapped[str] = mapped_column(String(20), default="awaiting_payment")
    payment_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    freight_cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    vcts_ack_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    vcts_acked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    load_id: Mapped[int | None] = mapped_column(ForeignKey("loads.id"), nullable=True)
    pod_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        Index("ix_consignments_tenant", "tenant_id"),
        Index("ix_consignments_buyer", "buyer_tenant_id"),
        Index("ix_consignments_load", "load_id"),
    )


class Load(Base):
    __tablename__ = "loads"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    state: Mapped[str] = mapped_column(String(32), default="assembled")
    carrier_name: Mapped[str] = mapped_column(String(200))
    carrier_phone: Mapped[str] = mapped_column(String(15))
    vehicle_no: Mapped[str | None] = mapped_column(String(20), nullable=True)
    carrier_cost_paisa: Mapped[int] = mapped_column(BigInteger)
    capacity_kg: Mapped[int] = mapped_column(Integer, default=10_000)
    mini_truck_split: Mapped[bool] = mapped_column(default=False)
    insurance_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    insurance_declared_value_paisa: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    insurance_added_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cutoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pod_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # M4
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
