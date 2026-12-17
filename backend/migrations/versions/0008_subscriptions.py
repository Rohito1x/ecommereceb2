"""SaaS subscriptions & 90-day pilot caps.

Revision ID: 0008_subscriptions
Revises: 0007_whatsapp
Create Date: 2026-12-14

- tenant_subscriptions: one current plan per supplier (pilot/starter/growth/
  multi_branch); money in BIGINT paisa. Wholesalers are free forever and get
  no row.
- subscription_payments: append-only Fonepay/ConnectIPS renewal records; the
  bank_ref makes a payment auditable and unique per tenant.
- RLS: both tables are tenant-scoped and FORCE-enabled. A supplier may SELECT
  only its own rows; only the platform admin (is_admin GUC) may write. The app
  role never gets UPDATE/DELETE on payments (append-only).
- subscription_state(bigint) is the definer read used by write gates (catalog
  import, order creation/confirm, staff cap) so a buyer can check a supplier's
  grace state without cross-tenant SELECT rights.
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_subscriptions"
down_revision = "0007_whatsapp"
branch_labels = None
depends_on = None

PLANS = "('pilot','starter','growth','multi_branch')"
METHODS = "('fonepay','connectips')"


def _tenant_read_policy(table: str) -> None:
    cond = "tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::bigint"
    admin = "current_setting('app.is_admin', true) = 'on'"
    op.execute(f"CREATE POLICY sub_select ON {table} FOR SELECT USING ({cond} OR {admin})")
    op.execute(
        f"CREATE POLICY sub_admin_write ON {table} FOR ALL USING ({admin}) WITH CHECK ({admin})"
    )


def upgrade() -> None:
    op.create_table(
        "tenant_subscriptions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"),
                  nullable=False, unique=True),
        sa.Column("plan", sa.String(20), nullable=False, server_default=sa.text("'pilot'")),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint(f"plan IN {PLANS}", name="ck_subscription_plan"),
    )
    op.create_table(
        "subscription_payments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("plan", sa.String(20), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("bank_ref", sa.String(100), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by_user_id", sa.BigInteger(), sa.ForeignKey("users.id"),
                  nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint(f"method IN {METHODS}", name="ck_subscription_payment_method"),
        sa.CheckConstraint("amount_paisa > 0", name="ck_subscription_payment_amount"),
        sa.UniqueConstraint("tenant_id", "bank_ref", name="uq_subscription_payments_bank_ref"),
    )

    for table in ("tenant_subscriptions", "subscription_payments"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        _tenant_read_policy(table)

    # backfill: every existing supplier starts a pilot from its creation date
    op.execute(
        """
        INSERT INTO tenant_subscriptions (tenant_id, plan, started_at, expires_at,
                                          created_at, updated_at)
        SELECT id, 'pilot', created_at, created_at + interval '90 days', now(), now()
          FROM tenants WHERE kind = 'supplier'
        ON CONFLICT (tenant_id) DO NOTHING
        """
    )

    op.execute(
        """
        CREATE FUNCTION subscription_state(p_tenant bigint)
        RETURNS TABLE(kind text, plan text, expires_at timestamptz, expired boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$
          SELECT t.kind,
                 coalesce(s.plan, 'pilot')::text,
                 coalesce(s.expires_at, t.created_at + interval '90 days'),
                 coalesce(s.expires_at, t.created_at + interval '90 days') <= now()
            FROM tenants t
            LEFT JOIN tenant_subscriptions s ON s.tenant_id = t.id
           WHERE t.id = p_tenant
        $$
        """
    )

    op.execute("GRANT SELECT, INSERT, UPDATE ON TABLE tenant_subscriptions TO himagiri_app")
    op.execute("GRANT SELECT, INSERT ON TABLE subscription_payments TO himagiri_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")
    op.execute(
        "GRANT EXECUTE ON FUNCTION subscription_state(bigint) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS subscription_state(bigint)")
    op.execute("DROP TABLE IF EXISTS subscription_payments CASCADE")
    op.execute("DROP TABLE IF EXISTS tenant_subscriptions CASCADE")
