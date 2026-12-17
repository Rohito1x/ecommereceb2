"""Write-once PostgreSQL blob storage backend (for stateless container deployments).

Revision ID: 0012_db_object_storage
Revises: 0011_brevo_email
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0012_db_object_storage"
down_revision = "0011_brevo_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "object_blobs",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    # Prevent direct table scanning or bulk enumeration of KYC / unpublished blobs
    op.execute("REVOKE ALL ON TABLE object_blobs FROM PUBLIC, himagiri_app")

    op.execute(
        """
        CREATE FUNCTION blob_put(p_key text, p_data bytea)
        RETURNS boolean
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_rows integer;
        BEGIN
          IF p_key IS NULL
             OR p_key !~ '^[A-Za-z0-9][A-Za-z0-9._/-]*$'
             OR position('..' in p_key) > 0 THEN
            RAISE EXCEPTION 'invalid storage key' USING ERRCODE = '22023';
          END IF;
          INSERT INTO object_blobs (key, data, created_at)
          VALUES (p_key, p_data, now())
          ON CONFLICT (key) DO NOTHING;
          GET DIAGNOSTICS v_rows = ROW_COUNT;
          RETURN v_rows > 0;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION blob_get(p_key text)
        RETURNS bytea
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT b.data FROM object_blobs b WHERE b.key = p_key $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION blob_exists(p_key text)
        RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT EXISTS(SELECT 1 FROM object_blobs b WHERE b.key = p_key) $$
        """
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION blob_put(text, bytea), blob_get(text), blob_exists(text) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS blob_exists(text)")
    op.execute("DROP FUNCTION IF EXISTS blob_get(text)")
    op.execute("DROP FUNCTION IF EXISTS blob_put(text, bytea)")
    op.drop_table("object_blobs")
