"""WhatsApp Business Cloud API webhooks + order-book photo drafts.

Revision ID: 0007_whatsapp
Revises: 0006_ledger
Create Date: 2026-12-14

- whatsapp_messages is the platform-level dedup log (no RLS, like outbox):
  Meta retries must be idempotent and never error.
- order_drafts are buyer-owned (RLS): an inbound order-book photo becomes a
  draft_pending_human_confirmation intake row. Confirm/discard are human
  decisions; nothing auto-creates an order (AI boundary, AGENTS.md §3.8).
- definer fns: find_driver_load (load + carrier phone — the webhook's only
  trust path for check-post pings) and supplier_directory (catalog picker).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_whatsapp"
down_revision = "0006_ledger"
branch_labels = None
depends_on = None


def _cond(col: str) -> str:
    return f"{col} = NULLIF(current_setting('app.current_tenant_id', true), '')::bigint"


def _admin() -> str:
    return "current_setting('app.is_admin', true) = 'on'"


def upgrade() -> None:
    op.create_table(
        "whatsapp_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("message_id", sa.String(100), nullable=False, unique=True),
        sa.Column("wa_phone", sa.String(15), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_table(
        "order_drafts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # buyer
        sa.Column("status", sa.String(32), nullable=False,
                  server_default=sa.text("'draft_pending_human_confirmation'")),
        sa.Column("source_message_id", sa.String(100), nullable=False),
        sa.Column("caption", sa.String(500), nullable=False, server_default=sa.text("''")),
        sa.Column("photo_key", sa.String(300), nullable=False),
        sa.Column("photo_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('draft_pending_human_confirmation','confirmed','discarded')",
            name="ck_order_drafts_status",
        ),
    )
    op.create_index("ix_order_drafts_tenant", "order_drafts", ["tenant_id"])

    op.execute("ALTER TABLE order_drafts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE order_drafts FORCE ROW LEVEL SECURITY")
    cond = f"{_cond('tenant_id')} OR {_admin()}"
    op.execute(f"CREATE POLICY tenant_isolation ON order_drafts USING ({cond}) WITH CHECK ({cond})")

    op.execute(
        """
        CREATE FUNCTION find_driver_load(p_load bigint, p_phone text)
        RETURNS TABLE(id bigint, tenant_id bigint, state text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT l.id, l.tenant_id, l.state FROM loads l
               WHERE l.id = p_load AND l.carrier_phone = p_phone $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION supplier_directory()
        RETURNS TABLE(id bigint, name text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT t.id, t.name FROM tenants t WHERE t.kind = 'supplier' ORDER BY t.id $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION order_lines_brief(p_buyer bigint, p_order bigint)
        RETURNS TABLE(sku text, name text, unit text, qty_num int, qty_den int,
                      line_total_paisa bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT p.sku, p.name, ol.unit, ol.qty_num, ol.qty_den, ol.line_total_paisa
               FROM order_lines ol
               JOIN orders o ON o.id = ol.order_id
               JOIN products p ON p.id = ol.product_id
              WHERE ol.order_id = p_order AND o.buyer_tenant_id = p_buyer
              ORDER BY ol.id $$
        """
    )

    op.execute(
        "GRANT SELECT, INSERT ON TABLE whatsapp_messages, order_drafts TO himagiri_app"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE order_drafts TO himagiri_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")
    op.execute(
        "GRANT EXECUTE ON FUNCTION find_driver_load(bigint, text), supplier_directory(), "
        "order_lines_brief(bigint, bigint) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS find_driver_load(bigint, text)")
    op.execute("DROP FUNCTION IF EXISTS supplier_directory()")
    for table in ("order_drafts", "whatsapp_messages"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
