from dataclasses import asdict
from fractions import Fraction

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import require_idempotency
from app.core.money import line_total_paisa
from app.core.timeutil import utcnow
from app.models import OutboxEvent
from app.modules.identity.auth import (
    UserContext,
    ensure_seller_active,
    ensure_supplier,
    require_tenant_owner,
)
from app.modules.identity.models import DealerTier
from app.modules.subscriptions import service as subscriptions

from .csv_import import RowError, parse_catalog_csv
from .models import Order, OrderLine, Product, ProductUnit, TierPrice
from .schemas import (
    BuyerCatalogRowOut,
    CatalogImportReport,
    OrderIn,
    OrderLineOut,
    OrderOut,
    ProductOut,
    ProductUnitOut,
    TierPriceOut,
    frac_str,
)

router = APIRouter()

# Hard cap for Tally/BUSY CSV uploads — enforced before anything hits memory.
MAX_IMPORT_BYTES = 20 * 1024 * 1024


# ---------- catalog import (Tally/BUSY CSV) ----------

@router.post("/catalog/import", response_model=CatalogImportReport)
async def import_catalog(
    request: Request,
    mode: str = Query(default="dry_run"),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> CatalogImportReport:
    if mode not in ("dry_run", "commit"):
        raise HTTPException(status_code=422, detail="mode must be dry_run or commit")
    ensure_seller_active(db, ctx)
    subscriptions.ensure_writable(db, ctx)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="catalog upload exceeds the 20 MB cap")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_IMPORT_BYTES:  # never trust Content-Length alone
            raise HTTPException(status_code=413, detail="catalog upload exceeds the 20 MB cap")
        chunks.append(chunk)
    body = b"".join(chunks).decode("utf-8-sig")  # tolerate Excel BOM
    drafts, errors, rows_ok = parse_catalog_csv(body)

    # semantic check: every referenced tier must exist for this supplier
    if not errors:
        known = {
            t.name for t in db.scalars(select(DealerTier).where(DealerTier.tenant_id == ctx.tenant_id))
        }
        for d in drafts:
            for tier, _unit in d.prices:
                if tier not in known:
                    errors.append(RowError(0, [f"unknown tier '{tier}'"], d.sku))

    report = {
        "mode": mode,
        "rows_ok": rows_ok,
        "errors": [asdict(e) for e in errors],
    }
    if errors:
        # all-or-nothing: dry_run reports (200); commit refuses (422), nothing written
        if mode == "dry_run":
            return CatalogImportReport(**report)
        raise HTTPException(status_code=422, detail=report)
    subscriptions.enforce_sku_cap(db, ctx.tenant_id, {d.sku for d in drafts})
    if mode == "dry_run":
        return CatalogImportReport(**report)

    if not idempotency_key:
        raise HTTPException(status_code=422, detail="Idempotency-Key header required")
    require_idempotency(db, idempotency_key, "POST /catalog/import", ctx.tenant_id)
    _apply_import(db, ctx.tenant_id, drafts)
    db.commit()
    return CatalogImportReport(**report)


def _apply_import(db: Session, tenant_id: int, drafts: list) -> None:
    """Upsert semantics: re-import refreshes prices/conversions (weekly rate
    cards) instead of duplicating rows."""
    tier_ids = {
        t.name: t.id for t in db.scalars(select(DealerTier).where(DealerTier.tenant_id == tenant_id))
    }
    for d in drafts:
        product = db.scalar(
            select(Product).where(Product.tenant_id == tenant_id, Product.sku == d.sku)
        )
        if product is None:
            product = Product(
                tenant_id=tenant_id, sku=d.sku, name=d.name, category=d.category, created_at=utcnow()
            )
            db.add(product)
            db.flush()
        else:
            product.name = d.name
            product.category = d.category
        for unit, (num, den) in d.units.items():
            pu = db.scalar(
                select(ProductUnit).where(ProductUnit.product_id == product.id, ProductUnit.unit == unit)
            )
            if pu is None:
                db.add(
                    ProductUnit(
                        tenant_id=tenant_id, product_id=product.id, unit=unit,
                        per_base_num=num, per_base_den=den, created_at=utcnow(),
                    )
                )
            else:
                pu.per_base_num, pu.per_base_den = num, den
        for (tier, unit), paisa in d.prices.items():
            tp = db.scalar(
                select(TierPrice).where(
                    TierPrice.product_id == product.id,
                    TierPrice.tier_id == tier_ids[tier],
                    TierPrice.unit == unit,
                )
            )
            if tp is None:
                db.add(
                    TierPrice(
                        tenant_id=tenant_id, product_id=product.id, tier_id=tier_ids[tier],
                        unit=unit, price_paisa=paisa, created_at=utcnow(),
                    )
                )
            else:
                tp.price_paisa = paisa


# ---------- catalog reads ----------

@router.get("/catalog/products", response_model=list[ProductOut])
def list_products(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ProductOut]:
    ensure_supplier(db, ctx)
    products = list(
        db.scalars(
            select(Product).where(Product.tenant_id == ctx.tenant_id)
            .order_by(Product.sku)
            .limit(limit)
        )
    )
    tier_names = {
        t.id: t.name for t in db.scalars(select(DealerTier).where(DealerTier.tenant_id == ctx.tenant_id))
    }
    pids = [p.id for p in products]
    units_by: dict[int, list[ProductUnitOut]] = {}
    for u in db.scalars(
        select(ProductUnit).where(ProductUnit.product_id.in_(pids)).order_by(ProductUnit.id)
    ):
        units_by.setdefault(u.product_id, []).append(
            ProductUnitOut(unit=u.unit, per_base=frac_str(u.per_base_num, u.per_base_den))
        )
    prices_by: dict[int, list[TierPriceOut]] = {}
    for tp in db.scalars(
        select(TierPrice).where(TierPrice.product_id.in_(pids)).order_by(TierPrice.id)
    ):
        prices_by.setdefault(tp.product_id, []).append(
            TierPriceOut(tier=tier_names[tp.tier_id], unit=tp.unit, price_paisa=tp.price_paisa)
        )
    return [
        ProductOut(
            id=p.id,
            sku=p.sku,
            name=p.name,
            category=p.category,
            units=units_by.get(p.id, []),
            prices=prices_by.get(p.id, []),
        )
        for p in products
    ]


@router.get("/catalog/buyer", response_model=list[BuyerCatalogRowOut])
def buyer_catalog(
    supplier_tenant_id: int = Query(),
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> list[BuyerCatalogRowOut]:
    """Dealer-tier gated catalog: SECURITY DEFINER joins resolve the caller's
    tier from their phone; other tiers' prices are never visible."""
    rows = db.execute(
        text(
            "SELECT product_id, sku, name, category, unit, price_paisa "
            "FROM dealer_catalog(:t, :p)"
        ),
        {"t": supplier_tenant_id, "p": ctx.phone},
    ).fetchall()
    if not rows:
        raise HTTPException(
            status_code=403,
            detail="dealer_not_assigned: no tier assignment with this supplier",
        )
    return [
        BuyerCatalogRowOut(
            product_id=r[0], sku=r[1], name=r[2], category=r[3], unit=r[4], price_paisa=r[5]
        )
        for r in rows
    ]


# ---------- orders ----------

@router.post("/orders", response_model=OrderOut, status_code=201)
def create_order(
    payload: OrderIn,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> OrderOut:
    has_catalog = db.execute(
        text("SELECT EXISTS (SELECT 1 FROM dealer_catalog(:t, :p))"),
        {"t": payload.supplier_tenant_id, "p": ctx.phone},
    ).scalar()
    if not has_catalog:
        raise HTTPException(
            status_code=403,
            detail="dealer_not_assigned: no tier assignment with this supplier",
        )
    subscriptions.ensure_supplier_writable(db, payload.supplier_tenant_id)
    require_idempotency(db, idempotency_key, "POST /orders", ctx.tenant_id)

    resolved: list[tuple] = []
    total = 0
    for line in payload.lines:
        price = db.execute(
            text("SELECT resolve_dealer_price(:t, :p, :prod, :u)"),
            {
                "t": payload.supplier_tenant_id,
                "p": ctx.phone,
                "prod": line.product_id,
                "u": line.unit,
            },
        ).scalar()
        if price is None:
            raise HTTPException(
                status_code=422,
                detail=f"no price for product {line.product_id} unit {line.unit} for your tier",
            )
        qty = Fraction(line.qty)
        line_total = line_total_paisa(qty, price)
        total += line_total
        resolved.append((line, qty, price, line_total))

    order = Order(
        tenant_id=payload.supplier_tenant_id,
        buyer_tenant_id=ctx.tenant_id,
        state="draft",
        total_paisa=total,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(order)
    db.flush()
    for line, qty, price, line_total in resolved:
        db.add(
            OrderLine(
                order_id=order.id,
                tenant_id=payload.supplier_tenant_id,
                buyer_tenant_id=ctx.tenant_id,
                product_id=line.product_id,
                unit=line.unit,
                qty_num=qty.numerator,
                qty_den=qty.denominator,
                price_paisa=price,
                line_total_paisa=line_total,
                created_at=utcnow(),
            )
        )
    db.add(
        OutboxEvent(
            topic="order.created",
            payload={
                "order_id": order.id,
                "supplier_tenant_id": payload.supplier_tenant_id,
                "buyer_tenant_id": ctx.tenant_id,
                "total_paisa": total,
            },
            created_at=utcnow(),
        )
    )
    out = _order_out(order, _order_lines(db, order.id))  # build before commit: post-commit GUC is gone
    db.commit()
    return out


@router.get("/orders", response_model=list[OrderOut])
def list_orders(
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[OrderOut]:
    orders = list(db.scalars(select(Order).order_by(Order.id.desc()).limit(limit)))
    lines_by: dict[int, list[OrderLine]] = {}
    for ln in db.scalars(
        select(OrderLine).where(OrderLine.order_id.in_([o.id for o in orders])).order_by(OrderLine.id)
    ):
        lines_by.setdefault(ln.order_id, []).append(ln)
    return [_order_out(o, lines_by.get(o.id, [])) for o in orders]


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
) -> OrderOut:
    order = db.get(Order, order_id)  # RLS: 404 if not our side
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    return _order_out(order, _order_lines(db, order.id))


@router.post("/orders/{order_id}/confirm", response_model=OrderOut)
def confirm_order(
    order_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> OrderOut:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    if order.tenant_id != ctx.tenant_id:
        raise HTTPException(status_code=403, detail="only the supplier can confirm an order")
    if order.state != "draft":
        raise HTTPException(status_code=409, detail="only a draft order can be confirmed")
    subscriptions.ensure_writable(db, ctx)
    require_idempotency(db, idempotency_key, f"POST /orders/{order_id}/confirm", ctx.tenant_id)
    order.state = "confirmed"
    order.updated_at = utcnow()
    db.add(
        OutboxEvent(
            topic="order.confirmed",
            payload={
                "order_id": order.id,
                "supplier_tenant_id": order.tenant_id,
                "buyer_tenant_id": order.buyer_tenant_id,
                "total_paisa": order.total_paisa,
            },
            created_at=utcnow(),
        )
    )
    out = _order_out(order, _order_lines(db, order.id))
    db.commit()
    return out


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: int,
    db: Session = Depends(get_db),
    ctx: UserContext = Depends(require_tenant_owner),
    idempotency_key: str = Header(alias="Idempotency-Key"),
) -> OrderOut:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    if ctx.tenant_id not in (order.tenant_id, order.buyer_tenant_id):
        raise HTTPException(status_code=403, detail="not your order")
    if order.state != "draft":
        raise HTTPException(status_code=409, detail="only a draft order can be cancelled")
    require_idempotency(db, idempotency_key, f"POST /orders/{order_id}/cancel", ctx.tenant_id)
    order.state = "cancelled"
    order.updated_at = utcnow()
    db.add(
        OutboxEvent(
            topic="order.cancelled",
            payload={
                "order_id": order.id,
                "supplier_tenant_id": order.tenant_id,
                "buyer_tenant_id": order.buyer_tenant_id,
                "total_paisa": order.total_paisa,
            },
            created_at=utcnow(),
        )
    )
    out = _order_out(order, _order_lines(db, order.id))
    db.commit()
    return out


def _order_lines(db: Session, order_id: int) -> list[OrderLine]:
    return list(
        db.scalars(select(OrderLine).where(OrderLine.order_id == order_id).order_by(OrderLine.id))
    )


def _order_out(order: Order, lines: list[OrderLine]) -> OrderOut:
    return OrderOut(
        id=order.id,
        state=order.state,
        supplier_tenant_id=order.tenant_id,
        buyer_tenant_id=order.buyer_tenant_id,
        total_paisa=order.total_paisa,
        created_at=order.created_at.isoformat(),
        lines=[
            OrderLineOut(
                id=ln.id,
                product_id=ln.product_id,
                unit=ln.unit,
                qty=frac_str(ln.qty_num, ln.qty_den),
                price_paisa=ln.price_paisa,
                line_total_paisa=ln.line_total_paisa,
            )
            for ln in lines
        ],
    )
