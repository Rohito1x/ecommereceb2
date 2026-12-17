"""Catalog & Orders: products, unit conversions, tier prices, orders.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-14

Notes:
- orders/order_lines are two-sided: policy allows supplier tenant OR buyer
  tenant; endpoints enforce who may do what.
- Buyers never read products/tier_prices directly (RLS blocks them); they go
  through SECURITY DEFINER dealer_catalog / resolve_dealer_price so only
  their own tier's prices are ever visible.
- find_user_by_* recreated to also return phone (needed for price resolution
  by dealer phone). Grants re-issued — 0001's ALL TABLES grant does not
  cover new tables.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_catalog_orders"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None

UNITS_CHECK = "unit IN ('kg','coil','bundle','piece','foot')"

STANDARD_RLS = {
    "products": "tenant_id",
    "product_units": "tenant_id",
    "tier_prices": "tenant_id",
}
TWO_SIDED_RLS = ("orders", "order_lines")


def _cond(col: str) -> str:
    return f"{col} = NULLIF(current_setting('app.current_tenant_id', true), '')::bigint"


def _admin() -> str:
    return "current_setting('app.is_admin', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("sku", sa.String(50), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
    )
    op.create_table(
        "product_units",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("per_base_num", sa.Integer(), nullable=False),
        sa.Column("per_base_den", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("product_id", "unit", name="uq_product_units_product_unit"),
        sa.CheckConstraint(UNITS_CHECK, name="ck_product_units_unit"),
        sa.CheckConstraint("per_base_num > 0 AND per_base_den > 0", name="ck_product_units_positive"),
    )
    op.create_table(
        "tier_prices",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("tier_id", sa.BigInteger(), sa.ForeignKey("dealer_tiers.id"), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        # Money: BIGINT paisa only (AGENTS.md §3.1)
        sa.Column("price_paisa", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("product_id", "tier_id", "unit", name="uq_tier_prices"),
        sa.CheckConstraint(UNITS_CHECK, name="ck_tier_prices_unit"),
        sa.CheckConstraint("price_paisa >= 0", name="ck_tier_prices_nonneg"),
    )
    op.create_table(
        "orders",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # supplier
        sa.Column("buyer_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default=sa.text("'draft'")),
        # Money: BIGINT paisa only
        sa.Column("total_paisa", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        # 'dispatched' is reserved for M3; no M2 transition exposes it — it
        # lands behind the insurance + VCTS + prepaid gates (AGENTS.md §3.6)
        sa.CheckConstraint(
            "state IN ('draft','confirmed','cancelled','dispatched')", name="ck_orders_state"
        ),
        sa.CheckConstraint("total_paisa >= 0", name="ck_orders_total_nonneg"),
    )
    op.create_index("ix_orders_tenant", "orders", ["tenant_id"])
    op.create_index("ix_orders_buyer", "orders", ["buyer_tenant_id"])
    op.create_table(
        "order_lines",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("order_id", sa.BigInteger(), sa.ForeignKey("orders.id"), nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("buyer_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        # Exact rational quantity: never FLOAT (AGENTS.md §3.1 spirit)
        sa.Column("qty_num", sa.Integer(), nullable=False),
        sa.Column("qty_den", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("price_paisa", sa.BigInteger(), nullable=False),
        sa.Column("line_total_paisa", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(UNITS_CHECK, name="ck_order_lines_unit"),
        sa.CheckConstraint("qty_num > 0 AND qty_den > 0", name="ck_order_lines_qty_positive"),
        sa.CheckConstraint("price_paisa >= 0 AND line_total_paisa >= 0", name="ck_order_lines_nonneg"),
    )
    op.create_index("ix_order_lines_order", "order_lines", ["order_id"])

    # ---- RLS ----
    for table, col in STANDARD_RLS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        c = f"{_cond(col)} OR {_admin()}"
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({c}) WITH CHECK ({c})")

    for table in TWO_SIDED_RLS:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        c = f"{_cond('tenant_id')} OR {_cond('buyer_tenant_id')} OR {_admin()}"
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({c}) WITH CHECK ({c})")

    # ---- auth directory functions: now also return phone ----
    op.execute("DROP FUNCTION IF EXISTS find_user_by_phone(text)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_id(bigint)")
    op.execute(
        """
        CREATE FUNCTION find_user_by_phone(p_phone text)
        RETURNS TABLE(id bigint, tenant_id bigint, phone text, full_name text, role text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT users.id, users.tenant_id, users.phone, users.full_name, users.role
               FROM users WHERE users.phone = p_phone $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION find_user_by_id(p_id bigint)
        RETURNS TABLE(id bigint, tenant_id bigint, phone text, full_name text, role text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT users.id, users.tenant_id, users.phone, users.full_name, users.role
               FROM users WHERE users.id = p_id $$
        """
    )

    # ---- buyer-side price resolution (dealer-tier rate gating) ----
    op.execute(
        """
        CREATE FUNCTION dealer_catalog(p_tenant bigint, p_phone text)
        RETURNS TABLE(product_id bigint, sku text, name text, category text, unit text, price_paisa bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT p.id, p.sku, p.name, p.category, tp.unit, tp.price_paisa
               FROM tier_prices tp
               JOIN dealer_tier_assignments a
                 ON a.tenant_id = p_tenant AND a.dealer_phone = p_phone AND a.tier_id = tp.tier_id
               JOIN products p ON p.id = tp.product_id
              WHERE p.tenant_id = p_tenant $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION resolve_dealer_price(p_tenant bigint, p_phone text, p_product bigint, p_unit text)
        RETURNS bigint
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT tp.price_paisa
               FROM tier_prices tp
               JOIN dealer_tier_assignments a
                 ON a.tenant_id = p_tenant AND a.dealer_phone = p_phone AND a.tier_id = tp.tier_id
               JOIN products p ON p.id = tp.product_id
              WHERE p.id = p_product AND p.tenant_id = p_tenant
                AND tp.product_id = p_product AND tp.unit = p_unit $$
        """
    )

    # ---- privileges for the app role (0001's grant does not cover these) ----
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE products, product_units, "
        "tier_prices, orders, order_lines TO himagiri_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")
    op.execute(
        "GRANT EXECUTE ON FUNCTION find_user_by_phone(text), find_user_by_id(bigint), "
        "dealer_catalog(bigint, text), resolve_dealer_price(bigint, text, bigint, text) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS dealer_catalog(bigint, text)")
    op.execute("DROP FUNCTION IF EXISTS resolve_dealer_price(bigint, text, bigint, text)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_phone(text)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_id(bigint)")
    for table in ["order_lines", "orders", "tier_prices", "product_units", "products"]:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
