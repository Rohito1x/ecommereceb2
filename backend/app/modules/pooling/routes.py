"""Zone LTL Pooling Engine endpoints.

State machine (loads): assembled → sealed → in_transit → delivered_pending_
verification ('delivered' only via M4's server-verified Photo+OTP), with
`cancelled` from assembled. Seal is the dispatch gate — AGENTS.md §3.6:
declared-value insurance (Civil Code 2074 s606) + VCTS ack on every
consignment + prepaid LTL freight `funds_cleared` on every consignment.
No escrow: Himagiri only records payment confirmations (NRB boundary).
All rates/weights are human-entered — nothing is priced autonomously.
"""

from datetime import UTC, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.nepali import NEPALI_MONTHS, ad_to_bs
from app.core.timeutil import utcnow
from app.models import OutboxEvent
from app.modules.catalog_orders.models import Order
from app.modules.identity.auth import (
    UserContext,
    ensure_seller_active,
    ensure_supplier,
    require_tenant_owner,
)

from .models import Consignment, Load
from .schemas import (
    ConsignmentCreate,
    ConsignmentOut,
    CutoffOut,
    FreightPaymentCreate,
    InsuranceCreate,
    LoadConsignmentOut,
    LoadCreate,
    LoadOut,
    PodCreate,
    VctsAckCreate,
)

router = APIRouter()

NPT = timezone(timedelta(hours=5, minutes=45))  # Nepal, no DST
MAX_ZONES_PER_LOAD = 3
MAX_STOPS_BEFORE_SPLIT = 3


def next_cutoff_utc(weekday: int, hhmm: str) -> datetime:
    """Next occurrence of the zone's weekly cutoff, computed in Nepal time
    (NPT +05:45) and returned in UTC."""
    hour, minute = (int(x) for x in hhmm.split(":"))
    now_npt = utcnow().astimezone(NPT)
    days_ahead = (weekday - now_npt.weekday()) % 7
    candidate = (now_npt + timedelta(days=days_ahead)).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
    if candidate <= now_npt:
        candidate += timedelta(days=7)
    return candidate.astimezone(UTC)


def bs_date_str(db: Session, dt_utc: datetime) -> str:
    y, m, d = ad_to_bs(db, dt_utc.astimezone(NPT).date())
    return f"{y}-{m:02d}-{d:02d} ({NEPALI_MONTHS[m - 1]} {d})"


def _zone_name(db: Session, zone_id: int) -> str | None:
    return db.execute(
        text("SELECT name FROM zones WHERE id = :z"), {"z": zone_id}
    ).scalar()


def _consignment_out(db: Session, c: Consignment) -> ConsignmentOut:
    return ConsignmentOut(
        id=c.id,
        order_id=c.order_id,
        tenant_id=c.tenant_id,
        buyer_tenant_id=c.buyer_tenant_id,
        zone_id=c.zone_id,
        zone_name=_zone_name(db, c.zone_id),
        delivery_address=c.delivery_address,
        declared_weight_g=c.declared_weight_g,
        freight_paisa=c.freight_paisa,
        freight_status=c.freight_status,
        payment_method=c.payment_method,
        payment_ref=c.payment_ref,
        vcts_ack_number=c.vcts_ack_number,
        load_id=c.load_id,
        created_at=c.created_at.isoformat(),
    )


def _load_out(db: Session, load: Load) -> LoadOut:
    rows = list(
        db.execute(
            text(
                "SELECT c.id, c.order_id, z.name, c.freight_status, c.vcts_ack_number "
                "FROM consignments c JOIN zones z ON z.id = c.zone_id "
                "WHERE c.load_id = :lid ORDER BY c.id"
            ),
            {"lid": load.id},
        )
    )
    return LoadOut(
        id=load.id,
        state=load.state,
        carrier_name=load.carrier_name,
        carrier_phone=load.carrier_phone,
        vehicle_no=load.vehicle_no,
        carrier_cost_paisa=load.carrier_cost_paisa,
        capacity_kg=load.capacity_kg,
        mini_truck_split=load.mini_truck_split,
        insurance_number=load.insurance_number,
        insurance_declared_value_paisa=load.insurance_declared_value_paisa,
        cutoff_at=load.cutoff_at.isoformat() if load.cutoff_at else None,
        cutoff_bs=bs_date_str(db, load.cutoff_at) if load.cutoff_at else None,
        sealed_at=load.sealed_at.isoformat() if load.sealed_at else None,
        departed_at=load.departed_at.isoformat() if load.departed_at else None,
        pod_submitted_at=load.pod_submitted_at.isoformat() if load.pod_submitted_at else None,
        created_at=load.created_at.isoformat(),
        consignments=[
            LoadConsignmentOut(
                id=r[0], order_id=r[1], zone_name=r[2],
                freight_status=r[3], vcts_acked=r[4] is not None,
            )
            for r in rows
        ],
    )


# ---------- consignments ----------

@router.post("/consignments", response_model=ConsignmentOut, status_code=201)
def create_consignment(
    payload: ConsignmentCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> ConsignmentOut:
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /consignments", ctx.tenant_id)
    order = db.get(Order, payload.order_id)  # RLS: only our own orders
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    if order.state != "confirmed":
        raise HTTPException(status_code=409, detail="only a confirmed order can be consigned")
    if db.execute(text("SELECT 1 FROM zones WHERE id = :z"), {"z": payload.zone_id}).scalar() is None:
        raise HTTPException(status_code=404, detail="zone not found")
    from fractions import Fraction

    consignment = Consignment(
        tenant_id=ctx.tenant_id,
        buyer_tenant_id=order.buyer_tenant_id,
        order_id=order.id,
        zone_id=payload.zone_id,
        delivery_address=payload.delivery_address,
        declared_weight_g=int(Fraction(payload.declared_weight_kg) * 1000),
        freight_paisa=payload.freight_paisa,
        freight_status="awaiting_payment",
        created_at=utcnow(),
    )
    db.add(consignment)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="order already consigned") from None
    db.add(
        OutboxEvent(
            topic="consignment.created",
            payload={"consignment_id": consignment.id, "order_id": order.id,
                     "supplier_tenant_id": ctx.tenant_id,
                     "buyer_tenant_id": order.buyer_tenant_id},
            created_at=utcnow(),
        )
    )
    out = _consignment_out(db, consignment)
    db.commit()
    return out


@router.get("/consignments", response_model=list[ConsignmentOut])
def list_consignments(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[ConsignmentOut]:
    rows = list(db.scalars(select(Consignment).order_by(Consignment.id.desc())))
    return [_consignment_out(db, c) for c in rows]


@router.post("/consignments/{consignment_id}/freight/payment", response_model=ConsignmentOut)
def record_freight_payment(
    consignment_id: int,
    payload: FreightPaymentCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> ConsignmentOut:
    """Prepaid LTL freight gate. Electronic PSP/bank methods clear at once
    against a human-entered confirmation reference; cheques need the separate
    cheque_cleared step. Himagiri records confirmations only — no escrow."""
    require_idempotency(db, idempotency_key, f"POST /consignments/{consignment_id}/freight/payment", ctx.tenant_id)
    c = own_consignment(db, ctx, consignment_id)
    if payload.method == "cheque":
        c.freight_status = "cheque_received"
    else:
        c.freight_status = "funds_cleared"
        c.freight_cleared_at = utcnow()
        _post_freight_accrual(db, ctx.tenant_id, c, payload.method, payload.reference)
        db.add(
            OutboxEvent(
                topic="consignment.freight.cleared",
                payload={"consignment_id": c.id, "method": payload.method,
                         "reference": payload.reference},
                created_at=utcnow(),
            )
        )
    c.payment_method = payload.method
    c.payment_ref = payload.reference
    out = _consignment_out(db, c)
    db.commit()
    return out


def _post_freight_accrual(db: Session, tenant_id: int, c: Consignment, method: str, reference: str) -> None:
    """Freight accrual into the agency pass-through account (2300 Freight
    clearing) — the funding side of the escrow/PSP rail."""
    from app.modules.ledger.models import ACCOUNT_CASH, ACCOUNT_FREIGHT_CLEARING
    from app.modules.ledger.service import LineSpec, post_journal

    post_journal(
        db, tenant_id, "freight_accrual",
        f"freight cleared via {method} {reference}",
        utcnow(),
        [
            LineSpec(ACCOUNT_CASH, c.freight_paisa),
            LineSpec(ACCOUNT_FREIGHT_CLEARING, -c.freight_paisa,
                     ref_type="consignment", ref_id=c.id),
        ],
        ref_type="consignment",
        ref_id=c.id,
    )


@router.post("/consignments/{consignment_id}/freight/clear", response_model=ConsignmentOut)
def clear_cheque(
    consignment_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> ConsignmentOut:
    require_idempotency(db, idempotency_key, f"POST /consignments/{consignment_id}/freight/clear", ctx.tenant_id)
    c = own_consignment(db, ctx, consignment_id)
    if c.freight_status != "cheque_received":
        raise HTTPException(status_code=409, detail="only a received cheque can be cleared")
    c.freight_status = "funds_cleared"
    c.freight_cleared_at = utcnow()
    _post_freight_accrual(db, ctx.tenant_id, c, "cheque_cleared", c.payment_ref)
    db.add(
        OutboxEvent(
            topic="consignment.freight.cleared",
            payload={"consignment_id": c.id, "method": "cheque_cleared",
                     "reference": c.payment_ref},
            created_at=utcnow(),
        )
    )
    out = _consignment_out(db, c)
    db.commit()
    return out


@router.post("/consignments/{consignment_id}/vcts-ack", response_model=ConsignmentOut)
def record_vcts_ack(
    consignment_id: int,
    payload: VctsAckCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> ConsignmentOut:
    require_idempotency(db, idempotency_key, f"POST /consignments/{consignment_id}/vcts-ack", ctx.tenant_id)
    c = own_consignment(db, ctx, consignment_id)
    if c.vcts_ack_number is not None:
        raise HTTPException(status_code=409, detail="VCTS already acknowledged")
    c.vcts_ack_number = payload.acknowledgement_number
    c.vcts_acked_at = utcnow()
    out = _consignment_out(db, c)
    db.commit()
    return out


def own_consignment(db: Session, ctx: UserContext, consignment_id: int) -> Consignment:
    c = db.get(Consignment, consignment_id)  # RLS: our side only
    if c is None:
        raise HTTPException(status_code=404, detail="consignment not found")
    if c.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=403, detail="supplier action required")
    return c


# ---------- loads ----------

@router.post("/loads", response_model=LoadOut, status_code=201)
def assemble_load(
    payload: LoadCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> LoadOut:
    ensure_seller_active(db, ctx)
    require_idempotency(db, idempotency_key, "POST /loads", ctx.tenant_id)
    consignments = []
    for cid in payload.consignment_ids:
        c = db.get(Consignment, cid)  # RLS: ours only
        if c is None:
            raise HTTPException(status_code=404, detail=f"consignment {cid} not found")
        if c.load_id is not None:
            raise HTTPException(status_code=409, detail=f"consignment {cid} is already on a load")
        consignments.append(c)

    # zones: one adjacency group, at most 3 (business model §10.3)
    zone_rows = db.execute(
        text("SELECT id, adjacency_group, cutoff_weekday, cutoff_time FROM zones WHERE id = ANY(:ids)"),
        {"ids": sorted({c.zone_id for c in consignments})},
    ).fetchall()
    groups = {r[1] for r in zone_rows}
    if len(groups) > 1:
        raise HTTPException(
            status_code=422,
            detail=f"pooled zones must be adjacent (one group); got {sorted(groups)}",
        )
    if len(zone_rows) > MAX_ZONES_PER_LOAD:
        raise HTTPException(
            status_code=422,
            detail=f"a pooled truck serves at most {MAX_ZONES_PER_LOAD} adjacent drop zones",
        )

    # compatible categories, never identical SKUs (business model §10.3):
    # every product category across the pooled orders must map to one group
    order_ids = [c.order_id for c in consignments]
    categories = {
        r[0]
        for r in db.execute(
            text(
                "SELECT DISTINCT lower(p.category) FROM order_lines ol "
                "JOIN products p ON p.id = ol.product_id WHERE ol.order_id = ANY(:ids)"
            ),
            {"ids": order_ids},
        )
    }
    compat = {
        r[0]: r[1]
        for r in db.execute(
            text("SELECT category, compat_group FROM category_compat WHERE category = ANY(:ids)"),
            {"ids": sorted(categories)},
        )
    }
    unknown = sorted(categories - set(compat))
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"categories not in the compatibility table: {unknown} — classify them first",
        )
    if len({compat[cat] for cat in categories}) > 1:
        raise HTTPException(
            status_code=422,
            detail=f"pooled categories are incompatible: {sorted(categories)}",
        )

    # weight vs truck capacity (10-tonne class)
    total_weight = sum(c.declared_weight_g for c in consignments)
    if total_weight > payload.capacity_kg * 1000:
        raise HTTPException(
            status_code=422,
            detail=f"pooled weight {total_weight} g exceeds capacity {payload.capacity_kg} kg — split the load",
        )

    # binding weekly cutoff: earliest among the load's zones
    cutoff = min(next_cutoff_utc(r[2], r[3]) for r in zone_rows)

    load = Load(
        tenant_id=ctx.tenant_id,
        state="assembled",
        carrier_name=payload.carrier_name.strip(),
        carrier_phone=payload.carrier_phone,
        vehicle_no=(payload.vehicle_no or "").strip() or None,
        carrier_cost_paisa=payload.carrier_cost_paisa,
        capacity_kg=payload.capacity_kg,
        mini_truck_split=len(consignments) > MAX_STOPS_BEFORE_SPLIT,
        cutoff_at=cutoff,
        created_at=utcnow(),
    )
    db.add(load)
    db.flush()
    for c in consignments:
        c.load_id = load.id
    db.add(
        OutboxEvent(
            topic="load.assembled",
            payload={
                "load_id": load.id,
                "supplier_tenant_id": ctx.tenant_id,
                "consignment_ids": [c.id for c in consignments],
                "zone_ids": sorted({c.zone_id for c in consignments}),
                "carrier_cost_paisa": load.carrier_cost_paisa,
                "cutoff_at": load.cutoff_at.isoformat(),
                "mini_truck_split": load.mini_truck_split,
            },
            created_at=utcnow(),
        )
    )
    out = _load_out(db, load)
    db.commit()
    return out


@router.get("/loads", response_model=list[LoadOut])
def list_loads(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[LoadOut]:
    ensure_supplier(db, ctx)
    loads = list(db.scalars(select(Load).order_by(Load.id.desc())))
    return [_load_out(db, load) for load in loads]


@router.get("/loads/{load_id}", response_model=LoadOut)
def get_load(
    load_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> LoadOut:
    ensure_supplier(db, ctx)
    load = db.get(Load, load_id)
    if load is None:
        raise HTTPException(status_code=404, detail="load not found")
    return _load_out(db, load)


@router.post("/loads/{load_id}/insurance", response_model=LoadOut)
def add_insurance(
    load_id: int,
    payload: InsuranceCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> LoadOut:
    """Declared-value insurance record per Civil Code 2074 s606 (the
    certificate document itself is stored in M4)."""
    require_idempotency(db, idempotency_key, f"POST /loads/{load_id}/insurance", ctx.tenant_id)
    load = own_load(db, ctx, load_id)
    if load.state != "assembled":
        raise HTTPException(status_code=409, detail="insurance is recorded before sealing")
    load.insurance_number = payload.certificate_number
    load.insurance_declared_value_paisa = payload.declared_value_paisa
    load.insurance_added_at = utcnow()
    out = _load_out(db, load)
    db.commit()
    return out


@router.post("/loads/{load_id}/seal", response_model=LoadOut)
def seal_load(
    load_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> LoadOut:
    """The dispatch gate (AGENTS.md §3.6): insurance + VCTS on every
    consignment + prepaid freight cleared on every consignment."""
    require_idempotency(db, idempotency_key, f"POST /loads/{load_id}/seal", ctx.tenant_id)
    load = own_load(db, ctx, load_id)
    if load.state != "assembled":
        raise HTTPException(status_code=409, detail="only an assembled load can be sealed")
    consignments = list(db.scalars(select(Consignment).where(Consignment.load_id == load.id)))
    reasons = []
    if not load.insurance_number or not load.insurance_declared_value_paisa:
        reasons.append("no valid declared-value insurance certificate (Civil Code 2074 s606)")
    for c in consignments:
        if c.vcts_ack_number is None:
            reasons.append(f"consignment {c.id} missing VCTS acknowledgement")
        if c.freight_status != "funds_cleared":
            reasons.append(
                f"consignment {c.id} freight is {c.freight_status} — prepaid LTL freight gate requires funds_cleared"
            )
    if reasons:
        raise HTTPException(status_code=403, detail="dispatch blocked: " + "; ".join(reasons))
    load.state = "sealed"
    load.sealed_at = utcnow()
    db.add(
        OutboxEvent(
            topic="load.sealed",
            payload={"load_id": load.id, "supplier_tenant_id": load.tenant_id},
            created_at=utcnow(),
        )
    )
    out = _load_out(db, load)
    db.commit()
    return out


@router.post("/loads/{load_id}/depart", response_model=LoadOut)
def depart_load(
    load_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> LoadOut:
    require_idempotency(db, idempotency_key, f"POST /loads/{load_id}/depart", ctx.tenant_id)
    load = own_load(db, ctx, load_id)
    if load.state != "sealed":
        raise HTTPException(status_code=409, detail="only a sealed load can depart")
    load.state = "in_transit"
    load.departed_at = utcnow()
    # Carrier cost booking (principal leg, Civil-code dispatch record):
    # dr 5000 Carrier cost / cr 2100 Carrier payable
    from app.modules.ledger.models import ACCOUNT_CARRIER_COST, ACCOUNT_CARRIER_PAYABLE
    from app.modules.ledger.service import LineSpec, post_journal

    post_journal(
        db, ctx.tenant_id, "carrier_cost",
        f"carrier cost for load {load.id} ({load.carrier_name})",
        utcnow(),
        [
            LineSpec(ACCOUNT_CARRIER_COST, load.carrier_cost_paisa),
            LineSpec(ACCOUNT_CARRIER_PAYABLE, -load.carrier_cost_paisa),
        ],
        ref_type="load",
        ref_id=load.id,
    )
    db.add(
        OutboxEvent(
            topic="load.in_transit",
            payload={"load_id": load.id, "supplier_tenant_id": load.tenant_id},
            created_at=utcnow(),
        )
    )
    out = _load_out(db, load)
    db.commit()
    return out


@router.post("/loads/{load_id}/pod", response_model=LoadOut)
def submit_pod(
    load_id: int,
    payload: PodCreate,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> LoadOut:
    """Offline driver POD lands in delivered_pending_verification and is held
    there (AGENTS.md §3.6) — only M4's server-verified Photo+OTP completes
    delivery. Photo objects land in M4's storage; the count is recorded now."""
    require_idempotency(db, idempotency_key, f"POST /loads/{load_id}/pod", ctx.tenant_id)
    load = own_load(db, ctx, load_id)
    if load.state != "in_transit":
        raise HTTPException(status_code=409, detail="POD is submitted after departure")
    load.state = "delivered_pending_verification"
    load.pod_submitted_at = utcnow()
    db.add(
        OutboxEvent(
            topic="load.pod_pending",
            payload={
                "load_id": load.id,
                "supplier_tenant_id": load.tenant_id,
                "received_by": payload.received_by,
                "photo_count": payload.photo_count,
                "notes": payload.notes,
            },
            created_at=utcnow(),
        )
    )
    out = _load_out(db, load)
    db.commit()
    return out


@router.post("/loads/{load_id}/cancel", response_model=LoadOut)
def cancel_load(
    load_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> LoadOut:
    require_idempotency(db, idempotency_key, f"POST /loads/{load_id}/cancel", ctx.tenant_id)
    load = own_load(db, ctx, load_id)
    if load.state != "assembled":
        raise HTTPException(status_code=409, detail="only an assembled load can be cancelled")
    load.state = "cancelled"
    out = _load_out(db, load)
    db.commit()
    return out


def own_load(db: Session, ctx: UserContext, load_id: int) -> Load:
    load = db.get(Load, load_id)  # RLS: supplier-only rows
    if load is None:
        raise HTTPException(status_code=404, detail="load not found")
    if load.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=403, detail="supplier action required")
    return load


# ---------- cutoffs (BS display) ----------

@router.get("/pooling/cutoffs", response_model=list[CutoffOut])
def cutoffs(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[CutoffOut]:
    out: list[CutoffOut] = []
    for z in db.execute(text("SELECT id, name, adjacency_group, cutoff_weekday, cutoff_time "
                             "FROM zones ORDER BY id")).fetchall():
        cutoff = next_cutoff_utc(z[3], z[4])
        out.append(
            CutoffOut(
                zone_id=z[0],
                zone_name=z[1],
                adjacency_group=z[2],
                next_cutoff_utc=cutoff.isoformat(),
                next_cutoff_bs=bs_date_str(db, cutoff),
            )
        )
    return out
