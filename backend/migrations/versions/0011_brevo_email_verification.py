"""Brevo email OTP verification + verified email address on user accounts.

Revision ID: 0011_brevo_email
Revises: 0010_market_ready_b2b
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_brevo_email"
down_revision = "0010_market_ready_b2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        "CREATE UNIQUE INDEX uq_users_email ON users (lower(email)) WHERE email IS NOT NULL"
    )

    op.create_table(
        "email_otp_codes",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verify_attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "purpose IN ('verify_email','signup','password_reset')",
            name="ck_email_otp_purpose",
        ),
    )
    op.create_index("ix_email_otp_created", "email_otp_codes", ["email", "created_at"])

    op.create_table(
        "email_verification_tokens",
        sa.Column("token", sa.String(96), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "purpose IN ('verify_email','signup')",
            name="ck_email_ver_tokens_purpose",
        ),
    )
    op.create_index("ix_email_ver_tokens_email", "email_verification_tokens", ["email", "purpose"])

    op.execute("DROP FUNCTION IF EXISTS find_user_by_phone(text)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_id(bigint)")
    op.execute("DROP FUNCTION IF EXISTS find_user_auth_by_phone(text)")
    op.execute(
        "DROP FUNCTION IF EXISTS auth_signup_create(text, text, text, text, text, bigint, text, boolean, text)"
    )

    op.execute(
        """
        CREATE FUNCTION find_user_by_phone(p_phone text)
        RETURNS TABLE(
            id bigint,
            tenant_id bigint,
            phone text,
            full_name text,
            role text,
            email text,
            email_verified_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT u.id, u.tenant_id, u.phone, u.full_name, u.role, u.email, u.email_verified_at
               FROM users u WHERE u.phone = p_phone $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION find_user_by_id(p_id bigint)
        RETURNS TABLE(
            id bigint,
            tenant_id bigint,
            phone text,
            full_name text,
            role text,
            password_changed_at timestamptz,
            email text,
            email_verified_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT u.id, u.tenant_id, u.phone, u.full_name, u.role, u.password_changed_at,
                      u.email, u.email_verified_at
               FROM users u WHERE u.id = p_id $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION find_user_auth_by_phone(p_phone text)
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
               FROM users u WHERE u.phone = p_phone $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION auth_signup_create(
            p_phone text,
            p_password_hash text,
            p_business_name text,
            p_full_name text,
            p_role text,
            p_trade_hub_id bigint,
            p_pan text,
            p_vat_registered boolean,
            p_seller_slug text,
            p_email text DEFAULT NULL,
            p_email_verified_at timestamptz DEFAULT NULL
        )
        RETURNS TABLE(tenant_id bigint, user_id bigint, seller_slug text)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_kind text;
          v_can_buy boolean;
          v_can_sell boolean;
          v_hub_id bigint;
          v_tenant_id bigint;
          v_user_id bigint;
          v_slug text;
          v_price bigint;
          v_email text;
        BEGIN
          IF p_role NOT IN ('buyer', 'seller', 'both') THEN
            RAISE EXCEPTION 'invalid_role' USING ERRCODE = 'P0001';
          END IF;
          v_kind := CASE WHEN p_role = 'buyer' THEN 'wholesaler' ELSE 'supplier' END;
          v_can_buy := p_role IN ('buyer', 'both');
          v_can_sell := p_role IN ('seller', 'both');
          v_price := CASE WHEN v_can_sell THEN 250000 ELSE 0 END;
          v_email := NULLIF(lower(btrim(coalesce(p_email, ''))), '');

          IF p_trade_hub_id IS NOT NULL THEN
            SELECT id INTO v_hub_id FROM trade_hubs WHERE id = p_trade_hub_id;
          END IF;
          IF v_hub_id IS NULL THEN
            SELECT id INTO v_hub_id FROM trade_hubs ORDER BY sort_order ASC, id ASC LIMIT 1;
          END IF;

          INSERT INTO tenants (
            kind, name, pan, vat_registered, kyc_status, monthly_price_paisa,
            can_buy, can_sell, trade_hub_id, created_at, updated_at
          ) VALUES (
            v_kind, p_business_name, p_pan, coalesce(p_vat_registered, false), 'pending', v_price,
            v_can_buy, v_can_sell, v_hub_id, now(), now()
          )
          RETURNING id INTO v_tenant_id;

          INSERT INTO users (
            tenant_id, phone, full_name, role, password_hash, password_changed_at,
            email, email_verified_at, created_at
          ) VALUES (
            v_tenant_id, p_phone, coalesce(p_full_name, ''), 'owner', p_password_hash, NULL,
            v_email, p_email_verified_at, now()
          )
          RETURNING id INTO v_user_id;

          IF v_can_sell THEN
            INSERT INTO tenant_subscriptions (
              tenant_id, plan, started_at, expires_at, created_at, updated_at
            ) VALUES (
              v_tenant_id, 'pilot', now(), now() + interval '90 days', now(), now()
            );
            v_slug := coalesce(NULLIF(p_seller_slug, ''), 'seller-' || v_tenant_id::text);
            IF EXISTS (SELECT 1 FROM seller_profiles WHERE slug = v_slug) THEN
              v_slug := v_slug || '-' || v_tenant_id::text;
            END IF;
            INSERT INTO seller_profiles (
              tenant_id, slug, trade_hub_id, trust_seal, response_rate_pct,
              delivery_note, is_published, created_at, updated_at
            ) VALUES (
              v_tenant_id, v_slug, v_hub_id, false, 95, '', true, now(), now()
            );
          ELSE
            v_slug := NULL;
          END IF;

          RETURN QUERY SELECT v_tenant_id, v_user_id, v_slug;
        END;
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION auth_mark_email_verified(p_user_id bigint, p_email text)
        RETURNS TABLE(
            id bigint,
            tenant_id bigint,
            phone text,
            full_name text,
            role text,
            email text,
            email_verified_at timestamptz
        )
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_email text := NULLIF(lower(btrim(coalesce(p_email, ''))), '');
        BEGIN
          IF v_email IS NULL THEN
            RAISE EXCEPTION 'empty_email' USING ERRCODE = 'P0001';
          END IF;
          RETURN QUERY
          UPDATE users u
             SET email = v_email,
                 email_verified_at = now()
           WHERE u.id = p_user_id
          RETURNING u.id, u.tenant_id, u.phone::text, u.full_name::text, u.role::text,
                    u.email, u.email_verified_at;
        END;
        $$
        """
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE email_otp_codes, email_verification_tokens TO himagiri_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")
    op.execute(
        "GRANT EXECUTE ON FUNCTION find_user_by_phone(text), find_user_by_id(bigint), "
        "find_user_auth_by_phone(text), "
        "auth_signup_create(text, text, text, text, text, bigint, text, boolean, text, text, timestamptz), "
        "auth_mark_email_verified(bigint, text) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS auth_mark_email_verified(bigint, text)")
    op.execute(
        "DROP FUNCTION IF EXISTS auth_signup_create(text, text, text, text, text, bigint, text, boolean, text, text, timestamptz)"
    )
    op.execute("DROP FUNCTION IF EXISTS find_user_auth_by_phone(text)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_id(bigint)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_phone(text)")

    op.execute(
        """
        CREATE FUNCTION find_user_by_phone(p_phone text)
        RETURNS TABLE(id bigint, tenant_id bigint, phone text, full_name text, role text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT u.id, u.tenant_id, u.phone, u.full_name, u.role
               FROM users u WHERE u.phone = p_phone $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION find_user_by_id(p_id bigint)
        RETURNS TABLE(id bigint, tenant_id bigint, phone text, full_name text, role text, password_changed_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT u.id, u.tenant_id, u.phone, u.full_name, u.role, u.password_changed_at
               FROM users u WHERE u.id = p_id $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION find_user_auth_by_phone(p_phone text)
        RETURNS TABLE(id bigint, tenant_id bigint, phone text, full_name text, role text, password_hash text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$ SELECT u.id, u.tenant_id, u.phone, u.full_name, u.role, u.password_hash
               FROM users u WHERE u.phone = p_phone $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION auth_signup_create(
            p_phone text,
            p_password_hash text,
            p_business_name text,
            p_full_name text,
            p_role text,
            p_trade_hub_id bigint,
            p_pan text,
            p_vat_registered boolean,
            p_seller_slug text
        )
        RETURNS TABLE(tenant_id bigint, user_id bigint, seller_slug text)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_kind text;
          v_can_buy boolean;
          v_can_sell boolean;
          v_hub_id bigint;
          v_tenant_id bigint;
          v_user_id bigint;
          v_slug text;
          v_price bigint;
        BEGIN
          IF p_role NOT IN ('buyer', 'seller', 'both') THEN
            RAISE EXCEPTION 'invalid_role' USING ERRCODE = 'P0001';
          END IF;
          v_kind := CASE WHEN p_role = 'buyer' THEN 'wholesaler' ELSE 'supplier' END;
          v_can_buy := p_role IN ('buyer', 'both');
          v_can_sell := p_role IN ('seller', 'both');
          v_price := CASE WHEN v_can_sell THEN 250000 ELSE 0 END;

          IF p_trade_hub_id IS NOT NULL THEN
            SELECT id INTO v_hub_id FROM trade_hubs WHERE id = p_trade_hub_id;
          END IF;
          IF v_hub_id IS NULL THEN
            SELECT id INTO v_hub_id FROM trade_hubs ORDER BY sort_order ASC, id ASC LIMIT 1;
          END IF;

          INSERT INTO tenants (
            kind, name, pan, vat_registered, kyc_status, monthly_price_paisa,
            can_buy, can_sell, trade_hub_id, created_at, updated_at
          ) VALUES (
            v_kind, p_business_name, p_pan, coalesce(p_vat_registered, false), 'pending', v_price,
            v_can_buy, v_can_sell, v_hub_id, now(), now()
          )
          RETURNING id INTO v_tenant_id;

          INSERT INTO users (
            tenant_id, phone, full_name, role, password_hash, password_changed_at, created_at
          ) VALUES (
            v_tenant_id, p_phone, coalesce(p_full_name, ''), 'owner', p_password_hash, NULL, now()
          )
          RETURNING id INTO v_user_id;

          IF v_can_sell THEN
            INSERT INTO tenant_subscriptions (
              tenant_id, plan, started_at, expires_at, created_at, updated_at
            ) VALUES (
              v_tenant_id, 'pilot', now(), now() + interval '90 days', now(), now()
            );
            v_slug := coalesce(NULLIF(p_seller_slug, ''), 'seller-' || v_tenant_id::text);
            IF EXISTS (SELECT 1 FROM seller_profiles WHERE slug = v_slug) THEN
              v_slug := v_slug || '-' || v_tenant_id::text;
            END IF;
            INSERT INTO seller_profiles (
              tenant_id, slug, trade_hub_id, trust_seal, response_rate_pct,
              delivery_note, is_published, created_at, updated_at
            ) VALUES (
              v_tenant_id, v_slug, v_hub_id, false, 95, '', true, now(), now()
            );
          ELSE
            v_slug := NULL;
          END IF;

          RETURN QUERY SELECT v_tenant_id, v_user_id, v_slug;
        END;
        $$
        """
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION find_user_by_phone(text), find_user_by_id(bigint), "
        "find_user_auth_by_phone(text), "
        "auth_signup_create(text, text, text, text, text, bigint, text, boolean, text) TO himagiri_app"
    )

    op.drop_table("email_verification_tokens")
    op.drop_table("email_otp_codes")
    op.execute("DROP INDEX IF EXISTS uq_users_email")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "email")
