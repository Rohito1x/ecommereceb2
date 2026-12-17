"""Idempotent Birgunj–Kathmandu demo seed — safe to re-run.

Run: uv run python scripts/seed_demo.py

Seeds a complete Birgunj–Kathmandu corridor story on a local dev database:
one PAN-verified anchor supplier (ECA 2081 contract stored, Gold/Standard
tiers), two Kathmandu wholesalers on those tiers, a 10-SKU hardware &
electricals catalogue with SKU-specific unit conversions and exact BIGINT
paisa rate cards, one confirmed order per wholesaler, one assembled LTL load
ready for the freight/VCTS/seal/bilty/POD gates, and wholesaler 1's private
contractor site ledger.

Writes as the DB OWNER (like migrations) so it can seed tenant-scoped tables
under FORCE RLS. Every row is looked up by a natural key first, so re-running
never duplicates data.
"""

import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import os

from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

import app.modules.marketplace.models  # noqa: F401 — register trade_hubs FK target for Tenant
from app.core.config import settings
from app.core.timeutil import utcnow
from app.modules.catalog_orders.models import (
    Order,
    OrderLine,
    Product,
    ProductUnit,
    TierPrice,
)
from app.modules.identity.models import (
    DealerTier,
    DealerTierAssignment,
    OtpCode,
    SellerContract,
    Tenant,
    User,
)
from app.modules.identity.terms import (
    SELLER_CONTRACT_VERSION,
    TERMS_SHA256,
)
from app.modules.ledger.models import (
    ACCOUNT_TRADE,
    ACCOUNT_UDHARO,
    JournalEntry,
    SiteLedger,
    SiteLedgerLine,
)
from app.modules.ledger.service import LineSpec, post_journal
from app.modules.pooling.models import Consignment, Load, Zone
from app.modules.pooling.routes import next_cutoff_utc
from app.modules.subscriptions import service as subscriptions

DEFAULT_OWNER_URL = "postgresql+psycopg://b2b_user:user@127.0.0.1:5432/himagiri_dev"
OWNER_URL = os.environ.get("HIMAGIRI_DB_OWNER_URL", DEFAULT_OWNER_URL)

ADMIN_PHONE = "9800000001"
SUPPLIER_PHONE = "9801000001"
WHOLESALER1_PHONE = "9802000001"
WHOLESALER2_PHONE = "9802000002"
CARRIER_PHONE = "9803000001"
# deliberately unregistered phone used by the E2E rejection flow
E2E_UNREGISTERED_PHONE = "9807808150"
VEHICLE_NO = "BA 2 KHA 4321"
SITE_NAME = "Kumar Construction — Bhaisepati"

# sku, name, category, unit, per_base_num, per_base_den, gold_paisa, standard_paisa
CATALOG = [
    ("FR-PVC-2.5", "FR PVC Copper Wire 2.5 sqmm (90 m coil)", "wires",
     "coil", 90, 1, 485_000, 515_000),
    ("MCB-32A", "32A MCB Switchgear (single pole)", "switchgear",
     "piece", 1, 1, 42_500, 45_500),
    ("CPVC-1IN", "CPVC Pipe 1 inch (3 m length)", "pipes",
     "piece", 3, 1, 68_500, 72_000),
    ("SWR-4IN", "uPVC SWR Pipe 4 inch (3 m length)", "pipes",
     "piece", 3, 1, 125_000, 132_000),
    ("TMT-12MM", "TMT Steel Rod 12 mm (Fe-500D)", "steel",
     "kg", 1, 1, 9_250, 9_500),
    ("GI-BIND-20", "GI Binding Wire 20 gauge", "fasteners",
     "kg", 1, 1, 11_800, 12_300),
    ("MOD-SOCKET-16A", "Modular 16A Socket (with shutter)", "electricals",
     "piece", 1, 1, 23_500, 25_000),
    ("LED-FL-50W", "LED Floodlight 50W IP65", "electricals",
     "piece", 1, 1, 145_000, 152_500),
    ("ANCHOR-M10", "Anchor Bolts M10 (100 pcs bundle)", "fasteners",
     "bundle", 100, 1, 185_000, 195_000),
    ("CONDUIT-25", "PVC Electrical Conduit 25 mm", "electricals",
     "foot", 1, 1, 1_850, 1_975),
]


def _guardrails() -> None:
    dbname = make_url(OWNER_URL).database
    if settings.env.lower() in ("prod", "production"):
        raise SystemExit(
            f"refusing to seed: HIMAGIRI_ENV={settings.env!r} (demo seed is dev-only)"
        )
    if dbname == "himagiri":
        raise SystemExit(
            "refusing to seed: the legacy `himagiri` database is out of scope — "
            "target `himagiri_dev` (or set HIMAGIRI_DB_OWNER_URL)"
        )
    print(f"seeding {dbname} as owner — env={settings.env}")


def _get_or_create(db: Session, model, lookup: dict, **values):
    obj = db.scalar(select(model).filter_by(**lookup))
    if obj is None:
        obj = model(**lookup, **values)
        db.add(obj)
        db.flush()
    return obj


def _tenant(db: Session, *, kind: str, name: str, pan: str, monthly: int,
            admin_id: int) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.pan == pan))
    if tenant is None:
        tenant = Tenant(
            kind=kind, name=name, pan=pan, vat_registered=(kind == "supplier"),
            kyc_status="verified", kyc_verified_at=utcnow(),
            kyc_verified_by_user_id=admin_id, monthly_price_paisa=monthly,
            created_at=utcnow(), updated_at=utcnow(),
        )
        db.add(tenant)
        db.flush()
    return tenant


def _owner(db: Session, tenant_id: int, phone: str, name: str) -> User:
    user = db.scalar(select(User).where(User.phone == phone))
    if user is None:
        user = User(tenant_id=tenant_id, phone=phone, full_name=name,
                    role="owner", created_at=utcnow())
        db.add(user)
        db.flush()
    return user


def _order(db: Session, sup: Tenant, buyer: Tenant, lines: list[tuple]) -> Order:
    """Reuses the first confirmed order for this seller/buyer pair, so a re-run
    or a demo-created order never duplicates the book."""
    order = db.scalar(
        select(Order).where(
            Order.tenant_id == sup.id,
            Order.buyer_tenant_id == buyer.id,
            Order.state == "confirmed",
        ).order_by(Order.id)
    )
    if order is not None:
        return order
    order = Order(
        tenant_id=sup.id, buyer_tenant_id=buyer.id, state="confirmed",
        total_paisa=sum(qty * price for _, _, qty, price in lines),
        created_at=utcnow(), updated_at=utcnow(),
    )
    db.add(order)
    db.flush()
    for product, unit, qty, price in lines:
        db.add(OrderLine(
            order_id=order.id, tenant_id=sup.id, buyer_tenant_id=buyer.id,
            product_id=product.id, unit=unit, qty_num=qty, qty_den=1,
            price_paisa=price, line_total_paisa=qty * price, created_at=utcnow(),
        ))
    db.flush()
    return order


def _consignment(db: Session, sup: Tenant, buyer: Tenant, order: Order, zone: Zone,
                 address: str, weight_g: int, freight_paisa: int) -> Consignment:
    consignment = db.scalar(select(Consignment).where(Consignment.order_id == order.id))
    if consignment is None:
        consignment = Consignment(
            tenant_id=sup.id, buyer_tenant_id=buyer.id, order_id=order.id,
            zone_id=zone.id, delivery_address=address,
            declared_weight_g=weight_g, freight_paisa=freight_paisa,
            freight_status="awaiting_payment", created_at=utcnow(),
        )
        db.add(consignment)
        db.flush()
    return consignment


def _udharo_invoice(db: Session, sup: Tenant, buyer: Tenant, order: Order,
                    invoice_no: str, days_ago: int) -> None:
    """Link the order to a (backdated) Tally invoice so aging has real buckets.
    Idempotent by (order, entry_type); zero-sum enforced by the ledger trigger."""
    exists = db.scalar(
        select(JournalEntry).where(
            JournalEntry.ref_type == "order",
            JournalEntry.ref_id == order.id,
            JournalEntry.entry_type == "udharo_sale",
        )
    )
    if exists is not None:
        return
    amount = order.total_paisa
    post_journal(
        db, sup.id, "udharo_sale",
        f"Udharo invoice {invoice_no} for order {order.id}",
        utcnow() - timedelta(days=days_ago),
        [
            LineSpec(ACCOUNT_UDHARO, amount, buyer_tenant_id=buyer.id,
                     external_invoice_no=invoice_no),
            LineSpec(ACCOUNT_TRADE, -amount, buyer_tenant_id=buyer.id,
                     external_invoice_no=invoice_no),
        ],
        external_invoice_no=invoice_no, ref_type="order", ref_id=order.id,
    )


def main() -> None:
    _guardrails()
    engine = create_engine(OWNER_URL)
    with Session(engine) as db:
        try:
            db.execute(text("SELECT 1 FROM alembic_version"))
        except Exception as exc:  # noqa: BLE001 — turn any missing-schema error into advice
            raise SystemExit(
                f"database is not migrated ({exc.__class__.__name__}) — "
                "run `uv run alembic upgrade head` first"
            ) from None

        admin = db.scalar(select(User).where(User.role == "platform_admin"))
        if admin is None:
            raise SystemExit("platform admin missing — run `uv run alembic upgrade head`")

        supplier = _tenant(db, kind="supplier", name="Himalayan Hardware & Electricals",
                           pan="601234567", monthly=250_000, admin_id=admin.id)
        w1 = _tenant(db, kind="wholesaler", name="Teku Hardware & Sanitary Traders",
                     pan="601234568", monthly=0, admin_id=admin.id)
        w2 = _tenant(db, kind="wholesaler", name="Kalanki Electricals & Steel Depot",
                     pan="601234569", monthly=0, admin_id=admin.id)
        # 90-day pilot on the demo supplier so the subscription screens have data.
        subscriptions.ensure_pilot_row(db, supplier)

        sup_owner = _owner(db, supplier.id, SUPPLIER_PHONE, "Bishnu Prasad Sharma")
        _owner(db, w1.id, WHOLESALER1_PHONE, "Rajesh Shrestha")
        _owner(db, w2.id, WHOLESALER2_PHONE, "Sita Gurung")

        # Demo reset: clear the hourly OTP budget for the demo phones so the
        # E2E/demo login works right after re-seeding (otp_codes is auth infra,
        # no RLS; codes are single-use hashes anyway).
        db.execute(
            delete(OtpCode).where(
                OtpCode.phone.in_(
                    (
                        ADMIN_PHONE,
                        SUPPLIER_PHONE,
                        WHOLESALER1_PHONE,
                        WHOLESALER2_PHONE,
                        E2E_UNREGISTERED_PHONE,
                    )
                )
            )
        )

        _get_or_create(
            db, SellerContract, {"tenant_id": supplier.id},
            contract_version=SELLER_CONTRACT_VERSION, terms_sha256=TERMS_SHA256,
            accepted_by_user_id=sup_owner.id, accepted_at=utcnow(),
        )

        gold = _get_or_create(db, DealerTier, {"tenant_id": supplier.id, "name": "Gold"},
                              created_at=utcnow())
        standard = _get_or_create(db, DealerTier, {"tenant_id": supplier.id, "name": "Standard"},
                                  created_at=utcnow())
        for phone, tier in ((WHOLESALER1_PHONE, gold), (WHOLESALER2_PHONE, standard)):
            assignment = _get_or_create(
                db, DealerTierAssignment,
                {"tenant_id": supplier.id, "dealer_phone": phone},
                tier_id=tier.id, created_at=utcnow(),
            )
            assignment.tier_id = tier.id

        products: dict[str, Product] = {}
        for sku, name, category, unit, num, den, gold_price, standard_price in CATALOG:
            product = _get_or_create(
                db, Product, {"tenant_id": supplier.id, "sku": sku},
                name=name, category=category, created_at=utcnow(),
            )
            products[sku] = product
            _get_or_create(
                db, ProductUnit, {"product_id": product.id, "unit": unit},
                tenant_id=supplier.id, per_base_num=num, per_base_den=den,
                created_at=utcnow(),
            )
            for tier, price in ((gold, gold_price), (standard, standard_price)):
                row = _get_or_create(
                    db, TierPrice,
                    {"product_id": product.id, "tier_id": tier.id, "unit": unit},
                    tenant_id=supplier.id, price_paisa=price, created_at=utcnow(),
                )
                row.price_paisa = price  # re-run converges on the rate card

        teku = db.scalar(select(Zone).where(Zone.name == "Teku–Tripureshwor"))
        kalanki = db.scalar(select(Zone).where(Zone.name == "Kalanki–Balkhu"))
        if teku is None or kalanki is None:
            raise SystemExit("zone reference data missing — run `uv run alembic upgrade head`")

        order1 = _order(db, supplier, w1, [
            (products["FR-PVC-2.5"], "coil", 6, 485_000),
            (products["MCB-32A"], "piece", 24, 42_500),
            (products["CONDUIT-25"], "foot", 600, 1_850),
        ])
        order2 = _order(db, supplier, w2, [
            (products["TMT-12MM"], "kg", 750, 9_500),
            (products["GI-BIND-20"], "kg", 50, 12_300),
            (products["ANCHOR-M10"], "bundle", 4, 195_000),
        ])

        cons1 = _consignment(db, supplier, w1, order1, teku,
                             "Shop 14, Teku, Kathmandu", 480_000, 245_000)
        _consignment(db, supplier, w2, order2, kalanki,
                     "Hardware Chowk, Kalanki, Kathmandu", 900_000, 380_000)

        # udharo invoice links: 45d and 12d ago → 31–60 and 0–30 aging buckets
        _udharo_invoice(db, supplier, w1, order1, "HIM-2082-0041", 45)
        _udharo_invoice(db, supplier, w2, order2, "HIM-2082-0042", 12)

        # Teku (C group) and Kalanki (SW) never pool in one load — that is a
        # real M3 guard. The demo load carries the Teku consignment; the Kalanki
        # one waits for its own load.
        load = db.scalar(select(Load).where(Load.tenant_id == supplier.id,
                                            Load.vehicle_no == VEHICLE_NO))
        if load is None:
            load = Load(
                tenant_id=supplier.id, state="assembled",
                carrier_name="Sagarmatha Cargo (Birgunj–Kathmandu)",
                carrier_phone=CARRIER_PHONE, vehicle_no=VEHICLE_NO,
                carrier_cost_paisa=1_250_000, capacity_kg=10_000,
                mini_truck_split=False,
                cutoff_at=next_cutoff_utc(teku.cutoff_weekday, teku.cutoff_time),
                created_at=utcnow(),
            )
            db.add(load)
            db.flush()
        if cons1.load_id is None:
            cons1.load_id = load.id

        site = _get_or_create(
            db, SiteLedger, {"tenant_id": w1.id, "name": SITE_NAME},
            contractor_name="Kumar Bahadur Tamang",
            contractor_phone="9804000001",
            address="Bhaisepati, Lalitpur",
        )
        line_count = db.scalar(
            select(func.count()).select_from(SiteLedgerLine)
            .where(SiteLedgerLine.site_ledger_id == site.id)
        )
        if line_count == 0:
            db.add_all([
                SiteLedgerLine(tenant_id=w1.id, site_ledger_id=site.id,
                               memo="Wire + conduit supply for first-floor wiring",
                               amount_paisa=185_000, created_at=utcnow()),
                SiteLedgerLine(tenant_id=w1.id, site_ledger_id=site.id,
                               memo="Payment received — Fonepay",
                               amount_paisa=-50_000, created_at=utcnow()),
            ])

        db.commit()
        print(
            f"seeded: supplier={supplier.id} w1={w1.id} w2={w2.id} "
            f"orders={order1.id},{order2.id} load={load.id} site={site.id}"
        )

    engine.dispose()
    _print_cheat_sheet()


def _print_cheat_sheet() -> None:
    print(
        "\n=================== Himagiri local demo cheat sheet ===================\n"
        "Logins (OTP is printed to the uvicorn console only with HIMAGIRI_DEV_LOG_OTP=true):\n"
        f"  Platform admin  : {ADMIN_PHONE}   (creates tenants, verifies KYC)\n"
        f"  Anchor supplier : {SUPPLIER_PHONE}   (Birgunj / Gold+Standard rate cards)\n"
        f"  Wholesaler 1    : {WHOLESALER1_PHONE}   (Teku–Tripureshwor, Gold tier)\n"
        f"  Wholesaler 2    : {WHOLESALER2_PHONE}   (Kalanki–Balkhu, Standard tier)\n"
        f"  Carrier         : {CARRIER_PHONE}   (WhatsApp check-post pings)\n"
        "\nRun the API with dev OTP logging:\n"
        "  cd backend\n"
        "  HIMAGIRI_DEV_LOG_OTP=true uv run uvicorn app.main:app --reload\n"
        "\nRequest a login code (it appears on the uvicorn console, never in the response):\n"
        "  curl -s localhost:8000/auth/otp/request \\\n"
        "    -H 'content-type: application/json' -d '{\"phone\":\"9801000001\"}'\n"
        "  curl -s localhost:8000/auth/otp/verify \\\n"
        "    -H 'content-type: application/json' -d '{\"phone\":\"9801000001\",\"code\":\"<console code>\"}'\n"
        "\nDemo load: assembled (vehicle " + VEHICLE_NO + ") — walk the gate checklist:\n"
        "  freight payment → VCTS ack → insurance → seal → depart → POD photo + OTP.\n"
        "Wholesaler 1's contractor site ledger is private: the anchor supplier sees nothing (RLS).\n"
        "========================================================================\n"
    )


if __name__ == "__main__":
    main()
