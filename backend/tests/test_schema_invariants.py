"""Schema invariants straight from AGENTS.md §3 — enforced, not assumed."""

import sqlalchemy as sa
from sqlalchemy import text

from app.models import Base

TENANT_TABLES = [
    "tenants",
    "users",
    "seller_contracts",
    "dealer_tiers",
    "dealer_tier_assignments",
    "products",
    "product_units",
    "tier_prices",
    "orders",
    "order_lines",
    "consignments",
    "loads",
    "documents",
    "delivery_otps",
    "load_checkposts",
    "journal_entries",
    "journal_lines",
    "carrier_settlements",
    "site_ledgers",
    "site_ledger_lines",
    "bank_consents",
    "order_drafts",
    "tenant_subscriptions",
    "subscription_payments",
    "seller_profiles",
    "marketplace_slabs",
    "product_images",
    "rfqs",
    "rfq_quotes",
    "whatsapp_inquiries",
    "cart_items",
    "buyer_addresses",
    "payment_events",
    "audit_logs",
]


def test_no_floating_point_columns():
    for table in Base.metadata.tables.values():
        for col in table.columns:
            assert not isinstance(col.type, (sa.Float, sa.Double)), (
                f"{table.name}.{col.name} is FLOAT — money must be BIGINT paisa (AGENTS.md §3.1)"
            )


def test_all_columns_are_utc_tz_aware():
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if isinstance(col.type, sa.DateTime):
                assert col.type.timezone, f"{table.name}.{col.name} must be timestamptz (UTC)"


def test_tenant_tables_have_enable_and_force_rls(owner_conn):
    rows = owner_conn.execute(
        text("SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
             "WHERE relname = ANY(:t)"),
        {"t": TENANT_TABLES},
    ).fetchall()
    found = {r[0]: (bool(r[1]), bool(r[2])) for r in rows}
    assert set(found) == set(TENANT_TABLES), f"missing tables: {set(TENANT_TABLES) - set(found)}"
    for name in TENANT_TABLES:
        assert found[name] == (True, True), f"{name} must have ENABLE + FORCE row level security"


def test_bs_calendar_seeded_with_verified_anchors(db_session):
    a = db_session.execute(
        text("SELECT ad_start FROM bs_ad_months WHERE bs_year = 2081 AND bs_month = 1")
    ).scalar()
    b = db_session.execute(
        text("SELECT ad_start FROM bs_ad_months WHERE bs_year = 2082 AND bs_month = 1")
    ).scalar()
    from datetime import date

    assert a == date(2024, 4, 13)
    assert b == date(2025, 4, 14)


def test_idempotency_unique_index_exists(owner_conn):
    n = owner_conn.execute(
        text("SELECT count(*) FROM pg_indexes WHERE tablename = 'idempotency_keys' "
             "AND indexdef LIKE '%UNIQUE%'")
    ).scalar()
    assert n >= 1


def test_platform_admin_seeded(owner_conn):
    n = owner_conn.execute(
        text("SELECT count(*) FROM users WHERE role = 'platform_admin'")
    ).scalar()
    assert n == 1
