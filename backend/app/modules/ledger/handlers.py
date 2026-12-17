"""Outbox handlers owned by the ledger module. Runs inside app/worker.py's
single process (lean monolith decision). The worker ticks with the platform
admin GUC — same trust level as migrations — but it only ever CREATES an
instruction; money moves only through the human settlement confirmation."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.modules.pooling.models import Load

from .models import CarrierSettlement

SETTLEMENT_DUE_HOURS = 48
PILOT_PRINCIPAL_LOAD_LIMIT = 20  # NRB: from load 21, bank rails only


def handle_pod_verified(db: Session, payload: dict) -> None:
    """pod.verified → carrier settlement instruction: pending_bank_payout,
    due 48h after verified delivery. Idempotent per load; never a payout."""
    load = db.get(Load, payload["load_id"])
    if load is None:
        # integrity problem worth dead-lettering, not silently skipping
        raise RuntimeError(f"pod.verified for unknown load {payload.get('load_id')}")
    existing = db.scalar(select(CarrierSettlement).where(CarrierSettlement.load_id == load.id))
    if existing is not None:
        return
    load_count = db.scalar(
        select(func.count()).select_from(Load).where(Load.tenant_id == load.tenant_id)
    )
    rail = "principal" if load_count <= PILOT_PRINCIPAL_LOAD_LIMIT else "bank_tripartite_escrow"
    db.add(
        CarrierSettlement(
            tenant_id=load.tenant_id,
            load_id=load.id,
            amount_paisa=load.carrier_cost_paisa,
            rail=rail,
            status="pending_bank_payout",
            due_at=(load.delivered_at or utcnow()) + timedelta(hours=SETTLEMENT_DUE_HOURS),
            created_at=utcnow(),
        )
    )
    db.commit()
