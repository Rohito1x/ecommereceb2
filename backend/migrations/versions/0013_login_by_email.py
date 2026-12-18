"""Support password sign-in by verified email (plus widened brute-force attempt keys).

Revision ID: 0013_login_by_email
Revises: 0012_db_object_storage
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0013_login_by_email"
down_revision = "0012_db_object_storage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "auth_login_attempts",
        "phone",
        type_=sa.Text(),
        existing_type=sa.String(15),
    )

    op.execute(
        """
        CREATE FUNCTION find_user_auth_by_email(p_email text)
        RETURNS TABLE(
            id bigint,
            tenant_id bigint,
            phone text,
            full_name text,
            role text,
            password_hash text,
            email text,
            email_verified_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT u.id, u.tenant_id, u.phone, u.full_name, u.role, u.password_hash,
                      u.email, u.email_verified_at
               FROM users u
              WHERE u.email IS NOT NULL
                AND u.email_verified_at IS NOT NULL
                AND lower(u.email) = lower(btrim(p_email)) $$
        """
    )
    op.execute("GRANT EXECUTE ON FUNCTION find_user_auth_by_email(text) TO himagiri_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS find_user_auth_by_email(text)")
    op.execute("DELETE FROM auth_login_attempts WHERE length(phone) > 15")
    op.alter_column(
        "auth_login_attempts",
        "phone",
        type_=sa.String(15),
        existing_type=sa.Text(),
    )
