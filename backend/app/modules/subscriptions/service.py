"""Plan catalogue, subscription state and cap enforcement.

Rulings:
- The 90-day pilot uses the starter caps (500 SKUs / 3 users) — a pilot must
  not out-feature the paid starter tier it is meant to convert into.
- Paid plans renew monthly (30 days). Prices are BIGINT paisa, never floats.
- Wholesalers (buyers) are free forever: no subscription row, never expired.
- Expired = read-only grace mode: reads and Tally export keep working; catalog
  import and order confirmation are blocked until the admin records a payment.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.money import SAAS_PRICES_PAISA
from app.core.timeutil import utcnow
from app.modules.catalog_orders.models import Product
from app.modules.identity.auth import UserContext
from app.modules.identity.models import Tenant, User
from app.modules.subscriptions.models import TenantSubscription

PILOT_DAYS = 90
PAID_PERIOD_DAYS = 30


@dataclass(frozen=True)
class Plan:
    name: str
    price_paisa: int
    max_skus: int | None  # None = unlimited
    max_users: int
    days: int


PLANS: dict[str, Plan] = {
    "pilot": Plan("pilot", 0, 500, 3, PILOT_DAYS),
    "starter": Plan("starter", SAAS_PRICES_PAISA["starter"], 500, 3, PAID_PERIOD_DAYS),
    "growth": Plan("growth", SAAS_PRICES_PAISA["growth"], 2_000, 10, PAID_PERIOD_DAYS),
    "multi_branch": Plan(
        "multi_branch", SAAS_PRICES_PAISA["multi_branch"], None, 25, PAID_PERIOD_DAYS
    ),
}


def get_plan(name: str) -> Plan:
    plan = PLANS.get(name)
    if plan is None:
        raise HTTPException(status_code=422, detail=f"unknown plan {name!r}")
    return plan


def subscription_state(db: Session, tenant_id: int) -> dict:
    """Authoritative state through the definer function: the supplier's own
    session, a buyer checking a supplier, and the admin all see the same
    answer, without exposing cross-tenant rows."""
    row = db.execute(
        text("SELECT kind, plan, expires_at, expired FROM subscription_state(:t)"),
        {"t": tenant_id},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    kind, plan_name, expires_at, expired = row
    if kind == "wholesaler":
        # Buyers are free forever: no plan, no caps, never in grace mode.
        return {
            "kind": kind, "plan": "free", "expires_at": None, "expired": False,
            "price_paisa": 0, "max_skus": None, "max_users": None,
        }
    plan = PLANS.get(plan_name, PLANS["pilot"])
    return {
        "kind": kind,
        "plan": plan_name,
        "expires_at": expires_at,
        "expired": bool(expired),
        "price_paisa": plan.price_paisa,
        "max_skus": plan.max_skus,
        "max_users": plan.max_users,
    }


def ensure_writable(db: Session, ctx: UserContext) -> None:
    """Read-only grace mode gate for supplier mutations."""
    if ctx.tenant_id is None:
        return
    state = subscription_state(db, ctx.tenant_id)
    if state["expired"]:
        raise HTTPException(
            status_code=403,
            detail="subscription_expired: read-only grace mode — renew to import or confirm orders",
        )


def ensure_supplier_writable(db: Session, supplier_tenant_id: int) -> None:
    """Buyer-side guard: never open new orders against an expired supplier."""
    if subscription_state(db, supplier_tenant_id)["expired"]:
        raise HTTPException(
            status_code=403,
            detail="subscription_expired: this supplier is in read-only grace mode",
        )


def ensure_pilot_row(db: Session, tenant: Tenant) -> None:
    """Create the 90-day pilot row for a new supplier (idempotent)."""
    if tenant.kind != "supplier":
        return
    existing = db.scalar(
        select(TenantSubscription).where(TenantSubscription.tenant_id == tenant.id)
    )
    if existing is None:
        db.add(
            TenantSubscription(
                tenant_id=tenant.id,
                plan="pilot",
                started_at=tenant.created_at or utcnow(),
                expires_at=(tenant.created_at or utcnow()) + timedelta(days=PILOT_DAYS),
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )


def enforce_sku_cap(db: Session, tenant_id: int, incoming_skus: set[str]) -> None:
    plan = PLANS[subscription_state(db, tenant_id)["plan"]]
    if plan.max_skus is None:
        return
    existing = set(db.scalars(select(Product.sku).where(Product.tenant_id == tenant_id)))
    total = len(existing | incoming_skus)
    if total > plan.max_skus:
        raise HTTPException(
            status_code=403,
            detail=f"sku_cap_exceeded: plan {plan.name} allows {plan.max_skus} SKUs, "
                   f"import would reach {total}",
        )


def enforce_user_cap(db: Session, ctx: UserContext) -> None:
    """Staff/user cap for supplier tenants (wholesalers are uncapped)."""
    tenant = db.get(Tenant, ctx.tenant_id)
    if tenant is None or tenant.kind != "supplier":
        return
    plan = PLANS[subscription_state(db, tenant.id)["plan"]]
    count = db.scalar(
        select(func.count()).select_from(User).where(User.tenant_id == tenant.id)
    )
    if count >= plan.max_users:
        raise HTTPException(
            status_code=403,
            detail=f"user_cap_exceeded: plan {plan.name} allows {plan.max_users} users",
        )


def expiry_from(start: datetime, plan: Plan) -> datetime:
    return start + timedelta(days=plan.days)


__all__ = [
    "PAID_PERIOD_DAYS",
    "PILOT_DAYS",
    "PLANS",
    "Plan",
    "enforce_sku_cap",
    "enforce_user_cap",
    "ensure_pilot_row",
    "ensure_supplier_writable",
    "ensure_writable",
    "expiry_from",
    "get_plan",
    "subscription_state",
]
