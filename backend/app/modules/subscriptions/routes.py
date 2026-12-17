"""SaaS subscriptions: supplier self-read + platform-admin plan/payment control.

NRB boundary: recording a Fonepay/ConnectIPS confirmation is bookkeeping for a
SaaS fee — Himagiri holds no wallet and moves no money here.
"""

from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.timeutil import utcnow
from app.modules.identity.auth import (
    UserContext,
    require_platform_admin,
    require_tenant_owner,
)
from app.modules.identity.models import Tenant
from app.modules.subscriptions import service
from app.modules.subscriptions.models import SubscriptionPayment, TenantSubscription
from app.modules.subscriptions.schemas import (
    SubscriptionAssignIn,
    SubscriptionPaymentIn,
)

router = APIRouter()


@router.get("/tenants/me/subscription")
def my_subscription(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> dict:
    return service.subscription_state(db, ctx.tenant_id)


def _require_supplier(db: Session, tenant_id: int) -> Tenant:
    tenant = db.get(Tenant, tenant_id)  # admin GUC sees all tenants
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    if tenant.kind != "supplier":
        raise HTTPException(status_code=422, detail="wholesalers are free forever — no subscription")
    return tenant


@router.get("/platform/tenants/{tenant_id}/subscription")
def admin_get_subscription(
    tenant_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_platform_admin),
) -> dict:
    _require_supplier(db, tenant_id)
    return service.subscription_state(db, tenant_id)


@router.post("/platform/tenants/{tenant_id}/subscription")
def assign_subscription(
    tenant_id: int,
    payload: SubscriptionAssignIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_platform_admin),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Assign or upgrade a plan. Assigning restarts the period from now."""
    require_idempotency(
        db, idempotency_key, f"POST /platform/tenants/{tenant_id}/subscription", ctx.tenant_id
    )
    _require_supplier(db, tenant_id)
    plan = service.get_plan(payload.plan)
    now = utcnow()
    expires = service.expiry_from(now, plan)
    row = db.scalar(
        select(TenantSubscription).where(TenantSubscription.tenant_id == tenant_id)
    )
    if row is None:
        row = TenantSubscription(
            tenant_id=tenant_id, plan=plan.name, started_at=now, expires_at=expires,
            created_at=now, updated_at=now,
        )
        db.add(row)
    else:
        row.plan, row.started_at, row.expires_at, row.updated_at = plan.name, now, expires, now
    db.commit()  # never query after commit: the admin GUC is transaction-local
    return {
        "tenant_id": tenant_id, "plan": plan.name,
        "starts_at": now.isoformat(), "expires_at": expires.isoformat(),
    }


@router.post("/platform/tenants/{tenant_id}/subscription/payments", status_code=201)
def record_payment(
    tenant_id: int,
    payload: SubscriptionPaymentIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_platform_admin),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> dict:
    """Record a human-confirmed renewal (Fonepay/ConnectIPS) and extend the
    period. The bank reference makes each payment auditable; the same ref can
    never be posted twice."""
    require_idempotency(
        db,
        idempotency_key,
        f"POST /platform/tenants/{tenant_id}/subscription/payments",
        ctx.tenant_id,
    )
    _require_supplier(db, tenant_id)
    row = db.scalar(
        select(TenantSubscription).where(TenantSubscription.tenant_id == tenant_id)
    )
    if row is None:
        raise HTTPException(status_code=409, detail="assign a plan before recording payments")
    plan = service.get_plan(row.plan)
    if plan.price_paisa == 0:
        raise HTTPException(status_code=409, detail="the pilot is free — upgrade before recording payments")
    if payload.amount_paisa != plan.price_paisa:
        raise HTTPException(
            status_code=422,
            detail=f"amount_paisa must equal the {plan.name} price {plan.price_paisa}",
        )
    now = utcnow()
    period_start = max(now, row.expires_at)
    period_end = period_start + timedelta(days=service.PAID_PERIOD_DAYS)
    payment = SubscriptionPayment(
        tenant_id=tenant_id, plan=plan.name, amount_paisa=payload.amount_paisa,
        method=payload.method, bank_ref=payload.bank_ref.strip(),
        period_start=period_start, period_end=period_end,
        recorded_by_user_id=ctx.user_id, created_at=now,
    )
    db.add(payment)
    row.expires_at, row.updated_at = period_end, now
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="bank_ref already recorded") from None
    return {
        "tenant_id": tenant_id, "plan": plan.name, "amount_paisa": payload.amount_paisa,
        "method": payload.method, "bank_ref": payment.bank_ref,
        "period_start": period_start.isoformat(), "period_end": period_end.isoformat(),
    }
