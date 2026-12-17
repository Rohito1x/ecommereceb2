"""Pre-M3 hardening.

Revision ID: 0003_hardening
Revises: 0002_catalog_orders
Create Date: 2026-12-14

- otp_codes.verify_attempts: brute-force limit per issued code.
- idempotency_keys.tenant_id + unique (endpoint, key, tenant_id) with
  NULLS NOT DISTINCT, so unauthenticated/pre-tenant callers (tenant_id NULL,
  e.g. platform admin) still collide on the same (endpoint, key) pair.
- Partial unique index on tenants.pan: one PAN, one tenant (KYC integrity).
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_hardening"
down_revision = "0002_catalog_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "otp_codes",
        sa.Column("verify_attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("idempotency_keys", sa.Column("tenant_id", sa.BigInteger(), nullable=True))
    op.drop_constraint("uq_idempotency_endpoint_key", "idempotency_keys", type_="unique")
    op.execute(
        "CREATE UNIQUE INDEX uq_idempotency_endpoint_key "
        "ON idempotency_keys (endpoint, key, tenant_id) NULLS NOT DISTINCT"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_tenants_pan ON tenants (pan) WHERE pan IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_tenants_pan")
    op.execute("DROP INDEX IF EXISTS uq_idempotency_endpoint_key")
    op.create_unique_constraint("uq_idempotency_endpoint_key", "idempotency_keys", ["endpoint", "key"])
    op.drop_column("idempotency_keys", "tenant_id")
    op.drop_column("otp_codes", "verify_attempts")
