"""Market-ready B2B: password auth + brute-force lockout, OTP purpose tokens,
persistent bulk cart, saved delivery addresses, payment gateway events, audit logs.

Revision ID: 0010_market_ready_b2b
Revises: 0009_marketplace_core
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_market_ready_b2b"
down_revision = "0009_marketplace_core"
branch_labels = None
depends_on = None

ALL_UNITS_CHECK = "unit IN ('kg','coil','bundle','piece','foot','bora','carton')"


def _cond(col: str) -> str:
    return f"{col} = NULLIF(pg_catalog.current_setting('app.current_tenant_id', true), '')::bigint"


def _admin() -> str:
    return "pg_catalog.current_setting('app.is_admin', true) = 'on'"


def _std_rls(table: str, col: str = "tenant_id") -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    c = f"{_cond(col)} OR {_admin()}"
    op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({c}) WITH CHECK ({c})")


def upgrade() -> None:
    # ---- Auth & multi-role tenant extensions ----
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("tenants", sa.Column("can_buy", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("tenants", sa.Column("can_sell", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("tenants", sa.Column("trade_hub_id", sa.BigInteger(), sa.ForeignKey("trade_hubs.id"), nullable=True))
    op.execute("UPDATE tenants SET can_buy = (kind = 'wholesaler'), can_sell = (kind = 'supplier')")

    op.add_column(
        "otp_codes",
        sa.Column("purpose", sa.String(20), nullable=False, server_default=sa.text("'login'")),
    )
    op.create_check_constraint("ck_otp_purpose", "otp_codes", "purpose IN ('login','signup','password_reset')")

    op.create_table(
        "purpose_tokens",
        sa.Column("token", sa.String(96), primary_key=True),
        sa.Column("phone", sa.String(15), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("purpose IN ('signup','password_reset')", name="ck_purpose_tokens_purpose"),
    )
    op.create_index("ix_purpose_tokens_phone", "purpose_tokens", ["phone", "purpose"])

    op.create_table(
        "auth_login_attempts",
        sa.Column("phone", sa.String(15), primary_key=True),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    # Update auth definer lookups so password_changed_at invalidates old sessions
    op.execute("DROP FUNCTION IF EXISTS find_user_by_phone(text)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_id(bigint)")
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

    # ---- Persistent bulk cart & saved buyer delivery addresses ----
    op.create_table(
        "cart_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("qty_num", sa.Integer(), nullable=False),
        sa.Column("qty_den", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(ALL_UNITS_CHECK, name="ck_cart_items_unit"),
        sa.CheckConstraint("qty_num > 0 AND qty_den > 0", name="ck_cart_items_qty"),
        sa.UniqueConstraint("tenant_id", "product_id", "unit", name="uq_cart_items_tenant_prod_unit"),
    )
    op.create_index("ix_cart_items_tenant", "cart_items", ["tenant_id"])

    op.create_table(
        "buyer_addresses",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("label", sa.String(60), nullable=False),
        sa.Column("district", sa.String(60), nullable=False),
        sa.Column("hub_id", sa.BigInteger(), sa.ForeignKey("trade_hubs.id"), nullable=True),
        sa.Column("address_line", sa.String(300), nullable=False),
        sa.Column("contact_phone", sa.String(15), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_buyer_addresses_tenant", "buyer_addresses", ["tenant_id"])

    # ---- Payment gateway verification events (zero self-custody / NRB-safe) ----
    op.create_table(
        "payment_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("gateway", sa.String(16), nullable=False),
        sa.Column("transaction_uuid", sa.String(100), nullable=False, unique=True),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default=sa.text("'initiated'")),
        sa.Column("gateway_ref", sa.String(120), nullable=True),
        sa.Column("raw_payload", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("gateway IN ('fonepay','esewa')", name="ck_payment_events_gateway"),
        sa.CheckConstraint("purpose IN ('subscription','freight')", name="ck_payment_events_purpose"),
        sa.CheckConstraint("status IN ('initiated','verified','failed')", name="ck_payment_events_status"),
        sa.CheckConstraint("amount_paisa > 0", name="ck_payment_events_amount"),
    )
    op.create_index("ix_payment_events_tenant", "payment_events", ["tenant_id"])

    # ---- Append-only audit logs ----
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("actor_user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("target_type", sa.String(50), nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=True),
        sa.Column("detail_json", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_audit_logs_tenant", "audit_logs", ["actor_tenant_id"])

    for table in ("cart_items", "buyer_addresses", "payment_events"):
        _std_rls(table, "tenant_id")
    _std_rls("audit_logs", "actor_tenant_id")

    # ---- Cart helper definer functions (read published item metadata safely) ----
    op.execute(
        """
        CREATE FUNCTION marketplace_cart_item_view(p_product_id bigint, p_unit text, p_qty_num integer, p_qty_den integer, p_viewer_tenant_id bigint)
        RETURNS TABLE(
            supplier_tenant_id bigint,
            seller_slug text,
            seller_name text,
            seller_phone text,
            product_slug text,
            sku text,
            name text,
            title_np text,
            moq_num integer,
            moq_den integer,
            indicative_min_paisa bigint,
            indicative_max_paisa bigint,
            primary_image_id bigint,
            resolved_price_paisa bigint
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            p.tenant_id,
            sp.slug,
            t.name,
            coalesce((SELECT u.phone FROM users u WHERE u.tenant_id = t.id AND u.role = 'owner' ORDER BY u.id LIMIT 1), ''),
            p.slug,
            p.sku,
            p.name,
            p.title_np,
            p.moq_num,
            p.moq_den,
            p.indicative_min_paisa,
            p.indicative_max_paisa,
            (SELECT pi.id FROM product_images pi WHERE pi.product_id = p.id ORDER BY pi.is_primary DESC, pi.sort_order ASC, pi.id ASC LIMIT 1),
            CASE
              WHEN EXISTS (SELECT 1 FROM tenants vt WHERE vt.id = p_viewer_tenant_id AND vt.kyc_status = 'verified')
              THEN resolve_marketplace_slab_price(p.id, p_unit, p_qty_num, p_qty_den)
              ELSE NULL
            END
          FROM products p
          JOIN tenants t ON t.id = p.tenant_id
          JOIN seller_profiles sp ON sp.tenant_id = t.id
          WHERE p.id = p_product_id
            AND p.is_published = true
            AND sp.is_published = true
            AND t.kyc_status = 'verified'
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_order_tracking(p_order_id bigint, p_viewer_tenant_id bigint, p_is_admin boolean)
        RETURNS TABLE(
            order_id bigint,
            state text,
            channel text,
            supplier_tenant_id bigint,
            supplier_name text,
            seller_slug text,
            buyer_tenant_id bigint,
            total_paisa bigint,
            delivery_address_text text,
            suraksha_status text,
            order_created_at timestamptz,
            order_updated_at timestamptz,
            consignment_id bigint,
            freight_status text,
            freight_cleared_at timestamptz,
            vcts_ack_number text,
            vcts_acked_at timestamptz,
            pod_verified_at timestamptz,
            load_id bigint,
            load_state text,
            vehicle_no text,
            carrier_name text,
            sealed_at timestamptz,
            departed_at timestamptz,
            pod_submitted_at timestamptz,
            delivered_at timestamptz,
            bilty_doc_id bigint,
            pod_photo_doc_id bigint,
            checkposts_json jsonb
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            o.id,
            o.state,
            o.channel,
            o.tenant_id,
            st.name,
            sp.slug,
            o.buyer_tenant_id,
            o.total_paisa,
            o.delivery_address_text,
            o.suraksha_status,
            o.created_at,
            o.updated_at,
            c.id,
            c.freight_status,
            c.freight_cleared_at,
            c.vcts_ack_number,
            c.vcts_acked_at,
            c.pod_verified_at,
            l.id,
            l.state,
            l.vehicle_no,
            l.carrier_name,
            l.sealed_at,
            l.departed_at,
            l.pod_submitted_at,
            l.delivered_at,
            (SELECT d.id FROM documents d WHERE d.consignment_id = c.id AND d.doc_type = 'bilty' ORDER BY d.id DESC LIMIT 1),
            (SELECT d.id FROM documents d WHERE d.consignment_id = c.id AND d.doc_type = 'pod_photo' ORDER BY d.id DESC LIMIT 1),
            coalesce(
              (
                SELECT jsonb_agg(
                  jsonb_build_object('name', lc.name, 'note', lc.note, 'pinged_at', lc.pinged_at)
                  ORDER BY lc.pinged_at ASC, lc.id ASC
                )
                FROM load_checkposts lc
                WHERE lc.load_id = l.id
              ),
              '[]'::jsonb
            )
          FROM orders o
          JOIN tenants st ON st.id = o.tenant_id
          LEFT JOIN seller_profiles sp ON sp.tenant_id = st.id
          LEFT JOIN consignments c ON c.order_id = o.id
          LEFT JOIN loads l ON l.id = c.load_id
          WHERE o.id = p_order_id
            AND (p_is_admin OR o.tenant_id = p_viewer_tenant_id OR o.buyer_tenant_id = p_viewer_tenant_id)
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_buyer_recent_orders(p_buyer_tenant_id bigint, p_limit integer DEFAULT 12)
        RETURNS TABLE(
            order_id bigint,
            state text,
            channel text,
            supplier_tenant_id bigint,
            supplier_name text,
            seller_slug text,
            total_paisa bigint,
            suraksha_status text,
            freight_status text,
            vcts_ack_number text,
            load_state text,
            pod_verified_at timestamptz,
            created_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            o.id,
            o.state,
            o.channel,
            o.tenant_id,
            st.name,
            sp.slug,
            o.total_paisa,
            o.suraksha_status,
            c.freight_status,
            c.vcts_ack_number,
            l.state,
            c.pod_verified_at,
            o.created_at
          FROM orders o
          JOIN tenants st ON st.id = o.tenant_id
          LEFT JOIN seller_profiles sp ON sp.tenant_id = st.id
          LEFT JOIN consignments c ON c.order_id = o.id
          LEFT JOIN loads l ON l.id = c.load_id
          WHERE o.buyer_tenant_id = p_buyer_tenant_id
          ORDER BY o.id DESC
          LIMIT greatest(1, least(coalesce(p_limit, 12), 50))
        $$
        """
    )

    op.drop_constraint("ck_subscription_payment_method", "subscription_payments", type_="check")
    op.create_check_constraint(
        "ck_subscription_payment_method",
        "subscription_payments",
        "method IN ('fonepay','connectips','esewa')",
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
        """
        CREATE FUNCTION auth_reset_password(p_phone text, p_password_hash text)
        RETURNS TABLE(user_id bigint, tenant_id bigint)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_user_id bigint;
          v_tenant_id bigint;
        BEGIN
          UPDATE users
             SET password_hash = p_password_hash,
                 password_changed_at = clock_timestamp()
           WHERE phone = p_phone
          RETURNING id, users.tenant_id INTO v_user_id, v_tenant_id;

          IF v_user_id IS NULL THEN
            RETURN;
          END IF;

          UPDATE session_tokens
             SET revoked_at = now()
           WHERE session_tokens.user_id = v_user_id
             AND revoked_at IS NULL;

          DELETE FROM auth_login_attempts WHERE phone = p_phone;

          RETURN QUERY SELECT v_user_id, v_tenant_id;
        END;
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION apply_verified_subscription_payment(
            p_tenant_id bigint,
            p_plan text,
            p_amount_paisa bigint,
            p_method text,
            p_bank_ref text,
            p_recorded_by_user_id bigint
        )
        RETURNS TABLE(payment_id bigint, expires_at timestamptz)
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_now timestamptz := now();
          v_base timestamptz;
          v_end timestamptz;
          v_existing_exp timestamptz;
          v_existing_plan text;
          v_pay_id bigint;
        BEGIN
          SELECT ts.expires_at, ts.plan
            INTO v_existing_exp, v_existing_plan
            FROM tenant_subscriptions ts
           WHERE ts.tenant_id = p_tenant_id
           FOR UPDATE;

          IF v_existing_exp IS NOT NULL AND v_existing_exp > v_now AND v_existing_plan <> 'pilot' THEN
            v_base := v_existing_exp;
          ELSE
            v_base := v_now;
          END IF;
          v_end := v_base + interval '30 days';

          INSERT INTO subscription_payments (
            tenant_id, plan, amount_paisa, method, bank_ref,
            period_start, period_end, recorded_by_user_id, created_at
          ) VALUES (
            p_tenant_id, p_plan, p_amount_paisa, p_method, p_bank_ref,
            v_base, v_end, p_recorded_by_user_id, v_now
          )
          RETURNING id INTO v_pay_id;

          IF v_existing_exp IS NULL THEN
            INSERT INTO tenant_subscriptions (
              tenant_id, plan, started_at, expires_at, created_at, updated_at
            ) VALUES (
              p_tenant_id, p_plan, v_base, v_end, v_now, v_now
            );
          ELSE
            UPDATE tenant_subscriptions
               SET plan = p_plan, started_at = v_base, expires_at = v_end, updated_at = v_now
             WHERE tenant_id = p_tenant_id;
          END IF;

          RETURN QUERY SELECT v_pay_id, v_end;
        END;
        $$
        """
    )

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE purpose_tokens, auth_login_attempts, "
        "cart_items, buyer_addresses, payment_events TO himagiri_app"
    )
    op.execute("GRANT SELECT, INSERT ON TABLE audit_logs TO himagiri_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")
    op.execute(
        "GRANT EXECUTE ON FUNCTION find_user_by_phone(text), find_user_by_id(bigint), "
        "find_user_auth_by_phone(text), marketplace_cart_item_view(bigint, text, integer, integer, bigint), "
        "marketplace_order_tracking(bigint, bigint, boolean), "
        "marketplace_buyer_recent_orders(bigint, integer), "
        "auth_signup_create(text, text, text, text, text, bigint, text, boolean, text), "
        "auth_reset_password(text, text), "
        "apply_verified_subscription_payment(bigint, text, bigint, text, text, bigint) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS apply_verified_subscription_payment(bigint, text, bigint, text, text, bigint)")
    op.execute("DROP FUNCTION IF EXISTS auth_reset_password(text, text)")
    op.execute("DROP FUNCTION IF EXISTS auth_signup_create(text, text, text, text, text, bigint, text, boolean, text)")
    op.drop_constraint("ck_subscription_payment_method", "subscription_payments", type_="check")
    op.create_check_constraint(
        "ck_subscription_payment_method",
        "subscription_payments",
        "method IN ('fonepay','connectips')",
    )
    op.execute("DROP FUNCTION IF EXISTS marketplace_buyer_recent_orders(bigint, integer)")
    op.execute("DROP FUNCTION IF EXISTS marketplace_order_tracking(bigint, bigint, boolean)")
    op.execute("DROP FUNCTION IF EXISTS marketplace_cart_item_view(bigint, text, integer, integer, bigint)")
    op.execute("DROP FUNCTION IF EXISTS find_user_auth_by_phone(text)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_id(bigint)")
    op.execute("DROP FUNCTION IF EXISTS find_user_by_phone(text)")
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
    op.execute("GRANT EXECUTE ON FUNCTION find_user_by_phone(text), find_user_by_id(bigint) TO himagiri_app")

    for table in ("audit_logs", "payment_events", "buyer_addresses", "cart_items", "auth_login_attempts", "purpose_tokens"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")

    op.drop_constraint("ck_otp_purpose", "otp_codes", type_="check")
    op.drop_column("otp_codes", "purpose")
    op.drop_column("tenants", "trade_hub_id")
    op.drop_column("tenants", "can_sell")
    op.drop_column("tenants", "can_buy")
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "password_hash")
