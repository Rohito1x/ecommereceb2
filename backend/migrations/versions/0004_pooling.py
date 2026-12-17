"""Zone LTL Pooling Engine: zones, category compatibility, consignments, loads.

Revision ID: 0004_pooling
Revises: 0003_hardening
Create Date: 2026-12-14

- zones + category_compat are platform reference data (no RLS), seeded here.
- consignments are two-sided (supplier OR buyer, like orders); loads are
  supplier-only (carrier cost + declared value are sensitive).
- 'delivered' is in the loads state CHECK for M4; no M3 transition sets it —
  only the server-verified Photo+OTP step (M4) completes delivery.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_pooling"
down_revision = "0003_hardening"
branch_labels = None
depends_on = None


def _cond(col: str) -> str:
    return f"{col} = NULLIF(current_setting('app.current_tenant_id', true), '')::bigint"


def _admin() -> str:
    return "current_setting('app.is_admin', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "zones",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("adjacency_group", sa.String(8), nullable=False),
        sa.Column("cutoff_weekday", sa.Integer(), nullable=False),  # 0=Monday
        sa.Column("cutoff_time", sa.String(5), nullable=False),     # NPT 'HH:MM'
    )
    op.create_table(
        "category_compat",
        sa.Column("category", sa.String(50), primary_key=True),  # lowercase
        sa.Column("compat_group", sa.String(30), nullable=False),
    )
    op.execute(
        "INSERT INTO zones (name, adjacency_group, cutoff_weekday, cutoff_time) VALUES "
        "('Kalanki–Balkhu', 'SW', 2, '17:00'), "
        "('Teku–Tripureshwor', 'C', 2, '17:00'), "
        "('Baneshwor–Koteshwor', 'C', 3, '17:00'), "
        "('Kalimati–Balaju', 'C', 3, '17:00'), "
        "('Gongabu–Chabahil', 'C', 3, '17:00'), "
        "('Satdobato–Lagankhel', 'E', 4, '17:00'), "
        "('Bhaktapur–Thimi', 'E', 4, '17:00')"
    )
    op.execute(
        "INSERT INTO category_compat (category, compat_group) VALUES "
        "('steel', 'general'), ('hardware', 'general'), ('wires', 'general'), "
        "('electricals', 'general'), ('switchgear', 'general'), "
        "('pipes', 'general'), ('fasteners', 'general')"
    )

    op.create_table(
        "loads",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("state", sa.String(32), nullable=False, server_default=sa.text("'assembled'")),
        sa.Column("carrier_name", sa.String(200), nullable=False),
        sa.Column("carrier_phone", sa.String(15), nullable=False),
        # Money: BIGINT paisa only — human-entered carrier rate (AI boundary:
        # the platform never prices freight autonomously)
        sa.Column("carrier_cost_paisa", sa.BigInteger(), nullable=False),
        sa.Column("capacity_kg", sa.Integer(), nullable=False, server_default=sa.text("10000")),
        sa.Column("mini_truck_split", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        # Civil Code 2074 s606 declared-value insurance record (document copy in M4)
        sa.Column("insurance_number", sa.String(50), nullable=True),
        sa.Column("insurance_declared_value_paisa", sa.BigInteger(), nullable=True),
        sa.Column("insurance_added_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=True),  # weekly cutoff, UTC
        sa.Column("sealed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("departed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pod_submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),  # M4 only
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "state IN ('assembled','sealed','in_transit',"
            "'delivered_pending_verification','delivered','cancelled')",
            name="ck_loads_state",
        ),
        sa.CheckConstraint("carrier_cost_paisa >= 0", name="ck_loads_cost_nonneg"),
        sa.CheckConstraint("capacity_kg > 0", name="ck_loads_capacity_positive"),
        sa.CheckConstraint(
            "insurance_declared_value_paisa IS NULL OR insurance_declared_value_paisa > 0",
            name="ck_loads_insurance_value",
        ),
    )

    op.create_table(
        "consignments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # supplier
        sa.Column("buyer_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("order_id", sa.BigInteger(), sa.ForeignKey("orders.id"), nullable=False, unique=True),
        sa.Column("zone_id", sa.BigInteger(), sa.ForeignKey("zones.id"), nullable=False),
        sa.Column("delivery_address", sa.String(500), nullable=False),
        sa.Column("declared_weight_g", sa.Integer(), nullable=False),  # grams, exact
        # Money: BIGINT paisa only (AGENTS.md §3.1) — human-entered, never computed
        sa.Column("freight_paisa", sa.BigInteger(), nullable=False),
        sa.Column("freight_status", sa.String(20), nullable=False, server_default=sa.text("'awaiting_payment'")),
        sa.Column("payment_method", sa.String(20), nullable=True),
        sa.Column("payment_ref", sa.String(100), nullable=True),
        sa.Column("freight_cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("vcts_ack_number", sa.String(50), nullable=True),
        sa.Column("vcts_acked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("load_id", sa.BigInteger(), sa.ForeignKey("loads.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "freight_status IN ('awaiting_payment','cheque_received','funds_cleared')",
            name="ck_consignments_freight_status",
        ),
        sa.CheckConstraint("declared_weight_g > 0", name="ck_consignments_weight_positive"),
        sa.CheckConstraint("freight_paisa >= 0", name="ck_consignments_freight_nonneg"),
    )
    op.create_index("ix_consignments_tenant", "consignments", ["tenant_id"])
    op.create_index("ix_consignments_buyer", "consignments", ["buyer_tenant_id"])
    op.create_index("ix_consignments_load", "consignments", ["load_id"])

    # ---- RLS ----
    op.execute("ALTER TABLE consignments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE consignments FORCE ROW LEVEL SECURITY")
    cond = f"{_cond('tenant_id')} OR {_cond('buyer_tenant_id')} OR {_admin()}"
    op.execute(f"CREATE POLICY tenant_isolation ON consignments USING ({cond}) WITH CHECK ({cond})")
    op.execute("ALTER TABLE loads ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE loads FORCE ROW LEVEL SECURITY")
    cond = f"{_cond('tenant_id')} OR {_admin()}"
    op.execute(f"CREATE POLICY tenant_isolation ON loads USING ({cond}) WITH CHECK ({cond})")

    # ---- privileges ----
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE consignments, loads TO himagiri_app"
    )
    op.execute("GRANT SELECT ON TABLE zones, category_compat TO himagiri_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")


def downgrade() -> None:
    for table in ("consignments", "loads", "category_compat", "zones"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
