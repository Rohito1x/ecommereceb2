"""Compliance & Docs Generator: documents + hash chain, delivery OTPs,
check-post pings; loads.vehicle_no; consignments.pod_verified_at.

Revision ID: 0005_compliance
Revises: 0004_pooling
Create Date: 2026-12-14

- documents is two-sided (supplier OR buyer) like consignments — buyers read
  their consignments' bilties and POD photos. seller_contract rows have
  buyer_tenant_id NULL, so they stay supplier-only under the same policy.
- append-only hash chain per scope (tenant_id, consignment_id NULLS
  NOT DISTINCT): seq, prev_hash -> doc_hash, maintained by the app; tampering
  is detectable by walking the chain.
- partial uniques: one bilty per consignment, one contract per tenant.
- delivery_otps mirrors M1's otp hardening: attempts + atomic consume.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_compliance"
down_revision = "0004_pooling"
branch_labels = None
depends_on = None

GENESIS = "0" * 64


def _cond(col: str) -> str:
    return f"{col} = NULLIF(current_setting('app.current_tenant_id', true), '')::bigint"


def _admin() -> str:
    return "current_setting('app.is_admin', true) = 'on'"


def upgrade() -> None:
    op.add_column("loads", sa.Column("vehicle_no", sa.String(20), nullable=True))
    op.add_column("consignments", sa.Column("pod_verified_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "documents",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # supplier
        sa.Column("buyer_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("consignment_id", sa.BigInteger(), sa.ForeignKey("consignments.id"), nullable=True),
        sa.Column("doc_type", sa.String(20), nullable=False),
        sa.Column("storage_key", sa.String(300), nullable=False),  # content-addressed: may be shared
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        # append-only chain, scope = (tenant_id, consignment_id)
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("doc_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "doc_type IN ('bilty','pod_photo','seller_contract')", name="ck_documents_type"
        ),
        sa.CheckConstraint("size_bytes > 0", name="ck_documents_size_positive"),
    )
    op.create_index("ix_documents_tenant", "documents", ["tenant_id"])
    op.create_index("ix_documents_consignment", "documents", ["consignment_id"])
    op.create_index("uq_documents_bilty_per_consignment", "documents", ["consignment_id"],
                    unique=True, postgresql_where=sa.text("doc_type = 'bilty'"))
    op.create_index("uq_documents_contract_per_tenant", "documents", ["tenant_id"],
                    unique=True, postgresql_where=sa.text("doc_type = 'seller_contract'"))

    op.create_table(
        "delivery_otps",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),  # supplier
        sa.Column("consignment_id", sa.BigInteger(), sa.ForeignKey("consignments.id"), nullable=False),
        sa.Column("phone", sa.String(15), nullable=False),  # buyer owner phone
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_delivery_otps_consignment", "delivery_otps", ["consignment_id", "created_at"])

    op.create_table(
        "load_checkposts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("load_id", sa.BigInteger(), sa.ForeignKey("loads.id"), nullable=False),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("note", sa.String(200), nullable=False, server_default=sa.text("''")),
        sa.Column("pinged_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("length(name) > 0", name="ck_checkposts_name"),
    )
    op.create_index("ix_checkposts_load", "load_checkposts", ["load_id"])

    # ---- RLS ----
    op.execute("ALTER TABLE documents ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE documents FORCE ROW LEVEL SECURITY")
    cond = f"{_cond('tenant_id')} OR {_cond('buyer_tenant_id')} OR {_admin()}"
    op.execute(f"CREATE POLICY tenant_isolation ON documents USING ({cond}) WITH CHECK ({cond})")
    for table in ("delivery_otps", "load_checkposts"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        c = f"{_cond('tenant_id')} OR {_admin()}"
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({c}) WITH CHECK ({c})")

    # ---- definer functions: supplier needs consignee name/PAN + owner phone
    # for bilties and VCTS manifests without cross-tenant RLS reads ----
    op.execute(
        """
        CREATE FUNCTION tenant_brief(p_tenant bigint)
        RETURNS TABLE(name text, pan text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT t.name, coalesce(t.pan, '') FROM tenants t WHERE t.id = p_tenant $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION tenant_owner_phone(p_tenant bigint)
        RETURNS text
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT u.phone FROM users u
               WHERE u.tenant_id = p_tenant AND u.role = 'owner'
               ORDER BY u.id LIMIT 1 $$
        """
    )

    # ---- privileges ----
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE documents, delivery_otps, "
        "load_checkposts TO himagiri_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")
    op.execute(
        "GRANT EXECUTE ON FUNCTION tenant_brief(bigint), tenant_owner_phone(bigint) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS tenant_brief(bigint)")
    op.execute("DROP FUNCTION IF EXISTS tenant_owner_phone(bigint)")
    for table in ("documents", "delivery_otps", "load_checkposts"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.drop_column("consignments", "pod_verified_at")
    op.drop_column("loads", "vehicle_no")
