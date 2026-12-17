"""Marketplace core: trade hubs, categories, seller profiles, MOQ slabs,
product images, RFQs/quotes, WhatsApp inquiries, and public SECURITY DEFINER reads.

Revision ID: 0009_marketplace_core
Revises: 0008_subscriptions
Create Date: 2026-12-17

Notes:
- products/marketplace_slabs/product_images/seller_profiles remain strictly
  tenant-scoped under ENABLE + FORCE RLS (never add `OR is_published` to RLS).
- Public storefront reads and slab resolution go exclusively through
  SECURITY DEFINER SET search_path = pg_catalog, public functions.
- Media lookup exposes storage keys to the API stream handler only when the
  product/seller is currently published; public JSON returns integer image IDs.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_marketplace_core"
down_revision = "0008_subscriptions"
branch_labels = None
depends_on = None

ALL_UNITS_CHECK = "unit IN ('kg','coil','bundle','piece','foot','bora','carton')"
OLD_UNITS_CHECK = "unit IN ('kg','coil','bundle','piece','foot')"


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
    # ---- Reference tables (no RLS) ----
    op.create_table(
        "trade_hubs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_np", sa.String(100), nullable=False),
        sa.Column("district", sa.String(60), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_table(
        "market_categories",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_np", sa.String(100), nullable=False),
        sa.Column("description", sa.String(300), nullable=False, server_default=sa.text("''")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )

    op.execute(
        """
        INSERT INTO trade_hubs (slug, name, name_np, district, sort_order) VALUES
        ('birgunj', 'Birgunj Industrial Corridor', 'वीरगञ्ज औद्योगिक कोरिडोर', 'Parsa', 1),
        ('kathmandu', 'Kathmandu Valley Hub', 'काठमाडौं उपत्यका हब', 'Kathmandu', 2),
        ('pokhara', 'Pokhara Trade Hub', 'पोखरा व्यापार हब', 'Kaski', 3),
        ('butwal', 'Butwal–Bhairahawa Hub', 'बुटवल–भैरहवा हब', 'Rupandehi', 4),
        ('biratnagar', 'Biratnagar Corridor', 'विराटनगर कोरिडोर', 'Morang', 5)
        """
    )
    op.execute(
        """
        INSERT INTO market_categories (slug, name, name_np, description, sort_order) VALUES
        ('wires', 'Wires & Cables', 'तार र केबल', 'FR PVC copper wires, submersible & armoured cables', 1),
        ('pipes', 'Pipes & Fittings', 'पाइप र फिटिङ्स', 'CPVC, uPVC SWR, HDPE pipes and solvent fittings', 2),
        ('steel', 'TMT Steel & Hardware', 'टीएमटी डण्डी र हार्डवेयर', 'Fe-500D TMT bars, binding wires and structural steel', 3),
        ('switchgear', 'Switchgear & Protection', 'स्विचगियर र सुरक्षा', 'MCBs, RCCBs, distribution boards and isolators', 4),
        ('fasteners', 'Fasteners & Anchors', 'फास्टनर र एङ्कर', 'Anchor bolts, GI nails, hex nuts and screws', 5),
        ('electricals', 'Electricals & Lighting', 'विद्युतीय सामग्री', 'Modular sockets, PVC conduits and industrial LEDs', 6)
        """
    )

    # ---- Widen unit checks cleanly for Nepali wholesale units (bora, carton) ----
    op.drop_constraint("ck_product_units_unit", "product_units", type_="check")
    op.create_check_constraint("ck_product_units_unit", "product_units", ALL_UNITS_CHECK)
    op.drop_constraint("ck_tier_prices_unit", "tier_prices", type_="check")
    op.create_check_constraint("ck_tier_prices_unit", "tier_prices", ALL_UNITS_CHECK)
    op.drop_constraint("ck_order_lines_unit", "order_lines", type_="check")
    op.create_check_constraint("ck_order_lines_unit", "order_lines", ALL_UNITS_CHECK)

    # ---- Extend products for marketplace storefront (RLS unchanged!) ----
    op.add_column("products", sa.Column("slug", sa.String(120), nullable=True))
    op.add_column("products", sa.Column("title_np", sa.String(250), nullable=True))
    op.add_column("products", sa.Column("brand", sa.String(100), nullable=True))
    op.add_column("products", sa.Column("hsn_code", sa.String(20), nullable=True))
    op.add_column("products", sa.Column("specs_json", postgresql.JSONB(), nullable=True))
    op.add_column("products", sa.Column("moq_num", sa.Integer(), nullable=False, server_default=sa.text("1")))
    op.add_column("products", sa.Column("moq_den", sa.Integer(), nullable=False, server_default=sa.text("1")))
    op.add_column("products", sa.Column("indicative_min_paisa", sa.BigInteger(), nullable=True))
    op.add_column("products", sa.Column("indicative_max_paisa", sa.BigInteger(), nullable=True))
    op.add_column("products", sa.Column("default_unit", sa.String(16), nullable=False, server_default=sa.text("'piece'")))
    op.add_column("products", sa.Column("delivery_note", sa.String(250), nullable=True))
    op.add_column("products", sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("products", sa.Column("is_festival_deal", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("products", sa.Column("festival_tag", sa.String(40), nullable=True))
    op.add_column("products", sa.Column("image_key", sa.Text(), nullable=True))
    op.create_check_constraint("ck_products_moq", "products", "moq_num > 0 AND moq_den > 0")
    op.create_check_constraint("ck_products_default_unit", "products", f"default_{ALL_UNITS_CHECK}")
    op.create_check_constraint(
        "ck_products_indicative",
        "products",
        "(indicative_min_paisa IS NULL OR indicative_min_paisa >= 0) AND "
        "(indicative_max_paisa IS NULL OR indicative_min_paisa IS NULL OR indicative_max_paisa >= indicative_min_paisa)",
    )
    op.execute("CREATE UNIQUE INDEX uq_products_slug ON products (slug) WHERE slug IS NOT NULL")

    # ---- Extend orders with channel, delivery address text, and Suraksha status ----
    op.add_column("orders", sa.Column("channel", sa.String(16), nullable=False, server_default=sa.text("'corridor'")))
    op.add_column("orders", sa.Column("delivery_address_text", sa.String(500), nullable=True))
    op.add_column("orders", sa.Column("suraksha_status", sa.String(24), nullable=False, server_default=sa.text("'eligible'")))
    op.create_check_constraint("ck_orders_channel", "orders", "channel IN ('corridor','direct','rfq')")

    # ---- Seller profiles ----
    op.create_table(
        "seller_profiles",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False, unique=True),
        sa.Column("slug", sa.String(100), nullable=False, unique=True),
        sa.Column("trade_hub_id", sa.BigInteger(), sa.ForeignKey("trade_hubs.id"), nullable=False),
        sa.Column("trust_seal", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("response_rate_pct", sa.Integer(), nullable=False, server_default=sa.text("95")),
        sa.Column("delivery_note", sa.String(250), nullable=False, server_default=sa.text("''")),
        sa.Column("logo_key", sa.String(300), nullable=True),
        sa.Column("logo_mime_type", sa.String(50), nullable=True),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("response_rate_pct >= 0 AND response_rate_pct <= 100", name="ck_seller_response_rate"),
    )

    # ---- MOQ wholesale slabs ----
    op.create_table(
        "marketplace_slabs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("min_qty_num", sa.Integer(), nullable=False),
        sa.Column("min_qty_den", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("price_paisa", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(ALL_UNITS_CHECK, name="ck_marketplace_slabs_unit"),
        sa.CheckConstraint("min_qty_num > 0 AND min_qty_den > 0", name="ck_marketplace_slabs_qty"),
        sa.CheckConstraint("price_paisa > 0", name="ck_marketplace_slabs_price"),
        sa.UniqueConstraint("product_id", "unit", "min_qty_num", "min_qty_den", name="uq_marketplace_slabs"),
    )
    op.create_index("ix_marketplace_slabs_prod", "marketplace_slabs", ["product_id"])

    # ---- Product images (max 5/product) ----
    op.create_table(
        "product_images",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("image_key", sa.String(300), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 5242880", name="ck_product_images_size"),
        sa.CheckConstraint("sort_order >= 0", name="ck_product_images_sort"),
    )
    op.create_index("ix_product_images_prod", "product_images", ["product_id"])

    # ---- RFQs & Quotes ----
    op.create_table(
        "rfqs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id"), nullable=True),
        sa.Column("category", sa.String(50), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("qty_num", sa.Integer(), nullable=False),
        sa.Column("qty_den", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("target_price_paisa", sa.BigInteger(), nullable=True),
        sa.Column("trade_hub_id", sa.BigInteger(), sa.ForeignKey("trade_hubs.id"), nullable=False),
        sa.Column("notes", sa.String(500), nullable=False, server_default=sa.text("''")),
        sa.Column("state", sa.String(16), nullable=False, server_default=sa.text("'open'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(ALL_UNITS_CHECK, name="ck_rfqs_unit"),
        sa.CheckConstraint("qty_num > 0 AND qty_den > 0", name="ck_rfqs_qty"),
        sa.CheckConstraint("target_price_paisa IS NULL OR target_price_paisa > 0", name="ck_rfqs_target"),
        sa.CheckConstraint("state IN ('open','quoted','awarded','closed')", name="ck_rfqs_state"),
    )
    op.create_index("ix_rfqs_tenant", "rfqs", ["tenant_id"])

    op.create_table(
        "rfq_quotes",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("rfq_id", sa.BigInteger(), sa.ForeignKey("rfqs.id"), nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("buyer_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("qty_num", sa.Integer(), nullable=False),
        sa.Column("qty_den", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("unit_price_paisa", sa.BigInteger(), nullable=False),
        sa.Column("total_paisa", sa.BigInteger(), nullable=False),
        sa.Column("delivery_days", sa.Integer(), nullable=False, server_default=sa.text("3")),
        sa.Column("notes", sa.String(500), nullable=False, server_default=sa.text("''")),
        sa.Column("state", sa.String(16), nullable=False, server_default=sa.text("'submitted'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(ALL_UNITS_CHECK, name="ck_rfq_quotes_unit"),
        sa.CheckConstraint("qty_num > 0 AND qty_den > 0", name="ck_rfq_quotes_qty"),
        sa.CheckConstraint("unit_price_paisa > 0 AND total_paisa > 0", name="ck_rfq_quotes_price"),
        sa.CheckConstraint("delivery_days >= 0", name="ck_rfq_quotes_days"),
        sa.CheckConstraint("state IN ('submitted','accepted','rejected')", name="ck_rfq_quotes_state"),
        sa.UniqueConstraint("rfq_id", "tenant_id", name="uq_rfq_quote_seller"),
    )
    op.create_index("ix_rfq_quotes_rfq", "rfq_quotes", ["rfq_id"])

    # ---- WhatsApp Buy Inquiries ----
    op.create_table(
        "whatsapp_inquiries",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.BigInteger(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("inquiry_code", sa.String(24), nullable=False, unique=True),
        sa.Column("buyer_tenant_id", sa.BigInteger(), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("wa_phone", sa.String(20), nullable=True),
        sa.Column("unit", sa.String(16), nullable=False),
        sa.Column("qty_text", sa.String(32), nullable=False),
        sa.Column("price_ref_paisa", sa.BigInteger(), nullable=True),
        sa.Column("message_text", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default=sa.text("'new'")),
        sa.Column("draft_order_id", sa.BigInteger(), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('new','contacted','converted','closed')", name="ck_wa_inq_status"),
    )
    op.create_index("ix_wa_inquiries_tenant", "whatsapp_inquiries", ["tenant_id"])

    # ---- RLS on all new tenant tables ----
    for table in ("seller_profiles", "marketplace_slabs", "product_images", "rfqs", "whatsapp_inquiries"):
        _std_rls(table, "tenant_id")

    op.execute("ALTER TABLE rfq_quotes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rfq_quotes FORCE ROW LEVEL SECURITY")
    qcond = f"{_cond('tenant_id')} OR {_cond('buyer_tenant_id')} OR {_admin()}"
    op.execute(f"CREATE POLICY tenant_isolation ON rfq_quotes USING ({qcond}) WITH CHECK ({qcond})")

    # ---- SECURITY DEFINER public storefront & price resolution functions ----
    op.execute(
        """
        CREATE FUNCTION marketplace_product_cards(
            p_query text DEFAULT NULL,
            p_category text DEFAULT NULL,
            p_hub_slug text DEFAULT NULL,
            p_min_paisa bigint DEFAULT NULL,
            p_max_paisa bigint DEFAULT NULL,
            p_max_moq integer DEFAULT NULL,
            p_verified_only boolean DEFAULT false,
            p_unit text DEFAULT NULL,
            p_brand text DEFAULT NULL,
            p_festival_only boolean DEFAULT false,
            p_festival_tag text DEFAULT NULL,
            p_sort text DEFAULT 'relevance',
            p_limit integer DEFAULT 48
        )
        RETURNS TABLE(
            product_id bigint,
            supplier_tenant_id bigint,
            seller_slug text,
            seller_name text,
            seller_phone text,
            trust_seal boolean,
            hub_slug text,
            hub_name text,
            sku text,
            slug text,
            name text,
            title_np text,
            category text,
            brand text,
            default_unit text,
            moq_num integer,
            moq_den integer,
            indicative_min_paisa bigint,
            indicative_max_paisa bigint,
            delivery_note text,
            is_festival_deal boolean,
            festival_tag text,
            primary_image_id bigint
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            p.id,
            p.tenant_id,
            sp.slug,
            t.name,
            coalesce((SELECT u.phone FROM users u WHERE u.tenant_id = t.id AND u.role = 'owner' ORDER BY u.id LIMIT 1), ''),
            sp.trust_seal,
            th.slug,
            th.name,
            p.sku,
            p.slug,
            p.name,
            p.title_np,
            p.category,
            p.brand,
            p.default_unit,
            p.moq_num,
            p.moq_den,
            p.indicative_min_paisa,
            p.indicative_max_paisa,
            coalesce(NULLIF(p.delivery_note, ''), sp.delivery_note),
            p.is_festival_deal,
            p.festival_tag,
            (
              SELECT pi.id FROM product_images pi
               WHERE pi.product_id = p.id
               ORDER BY pi.is_primary DESC, pi.sort_order ASC, pi.id ASC
               LIMIT 1
            )
          FROM products p
          JOIN tenants t ON t.id = p.tenant_id
          JOIN seller_profiles sp ON sp.tenant_id = t.id
          JOIN trade_hubs th ON th.id = sp.trade_hub_id
          WHERE p.is_published = true
            AND sp.is_published = true
            AND t.kyc_status = 'verified'
            AND p.slug IS NOT NULL
            AND (p_query IS NULL OR p_query = '' OR (
                 p.name ILIKE '%' || p_query || '%'
              OR coalesce(p.title_np, '') ILIKE '%' || p_query || '%'
              OR p.sku ILIKE '%' || p_query || '%'
              OR coalesce(p.brand, '') ILIKE '%' || p_query || '%'
              OR p.category ILIKE '%' || p_query || '%'
              OR t.name ILIKE '%' || p_query || '%'
            ))
            AND (p_category IS NULL OR p_category = '' OR p.category = p_category)
            AND (p_hub_slug IS NULL OR p_hub_slug = '' OR th.slug = p_hub_slug)
            AND (p_min_paisa IS NULL OR coalesce(p.indicative_max_paisa, p.indicative_min_paisa, 0) >= p_min_paisa)
            AND (p_max_paisa IS NULL OR coalesce(p.indicative_min_paisa, p.indicative_max_paisa, 0) <= p_max_paisa)
            AND (p_max_moq IS NULL OR (p.moq_num::numeric / p.moq_den::numeric) <= p_max_moq)
            AND (NOT coalesce(p_verified_only, false) OR sp.trust_seal = true)
            AND (p_unit IS NULL OR p_unit = '' OR p.default_unit = p_unit OR EXISTS (
                 SELECT 1 FROM marketplace_slabs ms WHERE ms.product_id = p.id AND ms.unit = p_unit
            ))
            AND (p_brand IS NULL OR p_brand = '' OR lower(coalesce(p.brand, '')) = lower(p_brand))
            AND (NOT coalesce(p_festival_only, false) OR p.is_festival_deal = true)
            AND (p_festival_tag IS NULL OR p_festival_tag = '' OR p.festival_tag = p_festival_tag)
          ORDER BY
            CASE WHEN p_sort = 'price_asc' THEN coalesce(p.indicative_min_paisa, 9223372036854775807) END ASC,
            CASE WHEN p_sort = 'price_desc' THEN coalesce(p.indicative_max_paisa, p.indicative_min_paisa, 0) END DESC,
            CASE WHEN p_sort = 'moq_asc' THEN (p.moq_num::numeric / p.moq_den::numeric) END ASC,
            CASE WHEN p_sort = 'verified' THEN (CASE WHEN sp.trust_seal THEN 0 ELSE 1 END) END ASC,
            sp.trust_seal DESC,
            p.is_festival_deal DESC,
            p.id DESC
          LIMIT greatest(1, least(coalesce(p_limit, 48), 100))
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_seller_products(p_slug text)
        RETURNS TABLE(
            product_id bigint,
            supplier_tenant_id bigint,
            seller_slug text,
            seller_name text,
            seller_phone text,
            trust_seal boolean,
            hub_slug text,
            hub_name text,
            sku text,
            slug text,
            name text,
            title_np text,
            category text,
            brand text,
            default_unit text,
            moq_num integer,
            moq_den integer,
            indicative_min_paisa bigint,
            indicative_max_paisa bigint,
            delivery_note text,
            is_festival_deal boolean,
            festival_tag text,
            primary_image_id bigint
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            p.id, p.tenant_id, sp.slug, t.name,
            coalesce((SELECT u.phone FROM users u WHERE u.tenant_id = t.id AND u.role = 'owner' ORDER BY u.id LIMIT 1), ''),
            sp.trust_seal, th.slug, th.name, p.sku, p.slug, p.name, p.title_np,
            p.category, p.brand, p.default_unit, p.moq_num, p.moq_den,
            p.indicative_min_paisa, p.indicative_max_paisa,
            coalesce(NULLIF(p.delivery_note, ''), sp.delivery_note),
            p.is_festival_deal, p.festival_tag,
            (SELECT pi.id FROM product_images pi WHERE pi.product_id = p.id
              ORDER BY pi.is_primary DESC, pi.sort_order ASC, pi.id ASC LIMIT 1)
          FROM products p
          JOIN tenants t ON t.id = p.tenant_id
          JOIN seller_profiles sp ON sp.tenant_id = t.id
          JOIN trade_hubs th ON th.id = sp.trade_hub_id
          WHERE sp.slug = p_slug AND p.is_published = true AND sp.is_published = true AND t.kyc_status = 'verified'
          ORDER BY p.id DESC
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_festival_products(p_tag text DEFAULT NULL)
        RETURNS TABLE(
            product_id bigint,
            supplier_tenant_id bigint,
            seller_slug text,
            seller_name text,
            seller_phone text,
            trust_seal boolean,
            hub_slug text,
            hub_name text,
            sku text,
            slug text,
            name text,
            title_np text,
            category text,
            brand text,
            default_unit text,
            moq_num integer,
            moq_den integer,
            indicative_min_paisa bigint,
            indicative_max_paisa bigint,
            delivery_note text,
            is_festival_deal boolean,
            festival_tag text,
            primary_image_id bigint
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT * FROM marketplace_product_cards(
            NULL, NULL, NULL, NULL, NULL, NULL, false, NULL, NULL, true, p_tag, 'relevance', 24
          )
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_product_detail(p_slug text)
        RETURNS TABLE(
            product_id bigint,
            supplier_tenant_id bigint,
            seller_slug text,
            seller_name text,
            seller_phone text,
            trust_seal boolean,
            response_rate_pct integer,
            hub_slug text,
            hub_name text,
            sku text,
            slug text,
            name text,
            title_np text,
            category text,
            brand text,
            hsn_code text,
            specs_json jsonb,
            default_unit text,
            moq_num integer,
            moq_den integer,
            indicative_min_paisa bigint,
            indicative_max_paisa bigint,
            delivery_note text,
            is_festival_deal boolean,
            festival_tag text,
            image_ids bigint[]
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            p.id, p.tenant_id, sp.slug, t.name,
            coalesce((SELECT u.phone FROM users u WHERE u.tenant_id = t.id AND u.role = 'owner' ORDER BY u.id LIMIT 1), ''),
            sp.trust_seal, sp.response_rate_pct, th.slug, th.name,
            p.sku, p.slug, p.name, p.title_np, p.category, p.brand, p.hsn_code,
            p.specs_json, p.default_unit, p.moq_num, p.moq_den,
            p.indicative_min_paisa, p.indicative_max_paisa,
            coalesce(NULLIF(p.delivery_note, ''), sp.delivery_note),
            p.is_festival_deal, p.festival_tag,
            coalesce(
              ARRAY(
                SELECT pi.id FROM product_images pi
                 WHERE pi.product_id = p.id
                 ORDER BY pi.is_primary DESC, pi.sort_order ASC, pi.id ASC
              ),
              ARRAY[]::bigint[]
            )
          FROM products p
          JOIN tenants t ON t.id = p.tenant_id
          JOIN seller_profiles sp ON sp.tenant_id = t.id
          JOIN trade_hubs th ON th.id = sp.trade_hub_id
          WHERE p.slug = p_slug
            AND p.is_published = true
            AND sp.is_published = true
            AND t.kyc_status = 'verified'
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_product_slabs(p_product_id bigint, p_viewer_tenant_id bigint)
        RETURNS TABLE(id bigint, unit text, min_qty_num integer, min_qty_den integer, price_paisa bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT ms.id, ms.unit, ms.min_qty_num, ms.min_qty_den, ms.price_paisa
            FROM marketplace_slabs ms
            JOIN products p ON p.id = ms.product_id
            JOIN seller_profiles sp ON sp.tenant_id = p.tenant_id
            JOIN tenants st ON st.id = p.tenant_id
           WHERE ms.product_id = p_product_id
             AND (
               p.tenant_id = p_viewer_tenant_id
               OR (
                 p.is_published = true AND sp.is_published = true AND st.kyc_status = 'verified'
                 AND EXISTS (
                   SELECT 1 FROM tenants vt
                    WHERE vt.id = p_viewer_tenant_id AND vt.kyc_status = 'verified'
                 )
               )
             )
           ORDER BY ms.unit, (ms.min_qty_num::numeric / ms.min_qty_den::numeric) ASC
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION resolve_marketplace_slab_price(
            p_product_id bigint,
            p_unit text,
            p_qty_num integer,
            p_qty_den integer
        )
        RETURNS bigint
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT ms.price_paisa
            FROM marketplace_slabs ms
            JOIN products p ON p.id = ms.product_id
            JOIN seller_profiles sp ON sp.tenant_id = p.tenant_id
            JOIN tenants t ON t.id = p.tenant_id
           WHERE p.id = p_product_id
             AND p.is_published = true
             AND sp.is_published = true
             AND t.kyc_status = 'verified'
             AND ms.unit = p_unit
             AND (p_qty_num::bigint * ms.min_qty_den::bigint) >= (ms.min_qty_num::bigint * p_qty_den::bigint)
           ORDER BY (ms.min_qty_num::numeric / ms.min_qty_den::numeric) DESC
           LIMIT 1
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_media_lookup(p_image_id bigint)
        RETURNS TABLE(image_key text, mime_type text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT pi.image_key, pi.mime_type
            FROM product_images pi
            JOIN products p ON p.id = pi.product_id
            JOIN seller_profiles sp ON sp.tenant_id = p.tenant_id
            JOIN tenants t ON t.id = p.tenant_id
           WHERE pi.id = p_image_id
             AND p.is_published = true
             AND sp.is_published = true
             AND t.kyc_status = 'verified'
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_seller_logo_lookup(p_slug text)
        RETURNS TABLE(logo_key text, logo_mime_type text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT sp.logo_key, sp.logo_mime_type
            FROM seller_profiles sp
            JOIN tenants t ON t.id = sp.tenant_id
           WHERE sp.slug = p_slug
             AND sp.is_published = true
             AND t.kyc_status = 'verified'
             AND sp.logo_key IS NOT NULL
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_seller_public(p_slug text)
        RETURNS TABLE(
            tenant_id bigint,
            slug text,
            name text,
            phone text,
            trust_seal boolean,
            response_rate_pct integer,
            delivery_note text,
            hub_slug text,
            hub_name text,
            has_logo boolean
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            t.id, sp.slug, t.name,
            coalesce((SELECT u.phone FROM users u WHERE u.tenant_id = t.id AND u.role = 'owner' ORDER BY u.id LIMIT 1), ''),
            sp.trust_seal, sp.response_rate_pct, sp.delivery_note,
            th.slug, th.name, (sp.logo_key IS NOT NULL)
          FROM seller_profiles sp
          JOIN tenants t ON t.id = sp.tenant_id
          JOIN trade_hubs th ON th.id = sp.trade_hub_id
          WHERE sp.slug = p_slug AND sp.is_published = true AND t.kyc_status = 'verified'
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_open_rfqs()
        RETURNS TABLE(
            id bigint,
            buyer_tenant_id bigint,
            product_id bigint,
            category text,
            title text,
            unit text,
            qty_num integer,
            qty_den integer,
            target_price_paisa bigint,
            hub_slug text,
            hub_name text,
            notes text,
            state text,
            quote_count bigint,
            created_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            r.id, r.tenant_id, r.product_id, r.category, r.title, r.unit,
            r.qty_num, r.qty_den, r.target_price_paisa, th.slug, th.name,
            r.notes, r.state,
            (SELECT count(*) FROM rfq_quotes q WHERE q.rfq_id = r.id),
            r.created_at
          FROM rfqs r
          JOIN trade_hubs th ON th.id = r.trade_hub_id
          WHERE r.state IN ('open', 'quoted')
          ORDER BY r.id DESC
          LIMIT 100
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_rfq_summary(p_rfq_id bigint)
        RETURNS TABLE(
            id bigint,
            buyer_tenant_id bigint,
            product_id bigint,
            unit text,
            qty_num integer,
            qty_den integer,
            state text,
            quote_count bigint
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          SELECT
            r.id, r.tenant_id, r.product_id, r.unit, r.qty_num, r.qty_den, r.state,
            (SELECT count(*) FROM rfq_quotes q WHERE q.rfq_id = r.id)
          FROM rfqs r
          WHERE r.id = p_rfq_id
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_rfq_mark_quoted(p_rfq_id bigint)
        RETURNS void
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          UPDATE rfqs
             SET state = 'quoted', updated_at = now()
           WHERE id = p_rfq_id
             AND state = 'open'
             AND EXISTS (SELECT 1 FROM rfq_quotes q WHERE q.rfq_id = p_rfq_id)
        $$
        """
    )

    op.execute(
        """
        CREATE FUNCTION record_whatsapp_inquiry_reply(p_code text, p_wa_phone text)
        RETURNS bigint
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
          UPDATE whatsapp_inquiries
             SET wa_phone = coalesce(NULLIF(wa_phone, ''), p_wa_phone),
                 status = CASE WHEN status = 'new' THEN 'contacted' ELSE status END
           WHERE inquiry_code = p_code
          RETURNING id
        $$
        """
    )

    # Concurrency-safe DB caps: max 5 images/product, max 7 quotes/RFQ
    op.execute(
        """
        CREATE FUNCTION enforce_product_image_cap()
        RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE n integer;
        BEGIN
          PERFORM 1 FROM products WHERE id = NEW.product_id FOR UPDATE;
          SELECT count(*) INTO n FROM product_images WHERE product_id = NEW.product_id;
          IF n >= 5 THEN
            RAISE EXCEPTION 'max_product_images_reached' USING ERRCODE = 'P0001';
          END IF;
          RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER trg_product_images_cap BEFORE INSERT ON product_images "
        "FOR EACH ROW EXECUTE FUNCTION enforce_product_image_cap()"
    )

    op.execute(
        """
        CREATE FUNCTION enforce_rfq_quote_cap()
        RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE n integer;
        BEGIN
          PERFORM 1 FROM rfqs WHERE id = NEW.rfq_id FOR UPDATE;
          SELECT count(*) INTO n FROM rfq_quotes WHERE rfq_id = NEW.rfq_id;
          IF n >= 7 THEN
            RAISE EXCEPTION 'rfq_quote_cap_reached' USING ERRCODE = 'P0001';
          END IF;
          RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER trg_rfq_quotes_cap BEFORE INSERT ON rfq_quotes "
        "FOR EACH ROW EXECUTE FUNCTION enforce_rfq_quote_cap()"
    )

    op.execute(
        """
        CREATE FUNCTION marketplace_log_whatsapp_inquiry(
            p_product_id bigint,
            p_buyer_tenant_id bigint,
            p_code text,
            p_unit text,
            p_qty_text text,
            p_price_ref_paisa bigint,
            p_message_text text
        )
        RETURNS TABLE(
            inquiry_id bigint,
            supplier_tenant_id bigint,
            product_name text,
            seller_name text,
            seller_phone text
        )
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public
        AS $$
        DECLARE
          v_sup_id bigint;
          v_pname text;
          v_sname text;
          v_phone text;
          v_inq_id bigint;
        BEGIN
          SELECT
            p.tenant_id,
            p.name,
            t.name,
            coalesce((SELECT u.phone FROM users u WHERE u.tenant_id = t.id AND u.role = 'owner' ORDER BY u.id LIMIT 1), '')
          INTO v_sup_id, v_pname, v_sname, v_phone
          FROM products p
          JOIN tenants t ON t.id = p.tenant_id
          JOIN seller_profiles sp ON sp.tenant_id = t.id
          WHERE p.id = p_product_id
            AND p.is_published = true
            AND sp.is_published = true
            AND t.kyc_status = 'verified';

          IF v_sup_id IS NULL THEN
            RETURN;
          END IF;

          INSERT INTO whatsapp_inquiries (
            tenant_id, product_id, inquiry_code, buyer_tenant_id,
            wa_phone, unit, qty_text, price_ref_paisa, message_text, status, created_at
          ) VALUES (
            v_sup_id, p_product_id, p_code, p_buyer_tenant_id,
            NULL, p_unit, p_qty_text, p_price_ref_paisa, p_message_text, 'new', now()
          )
          RETURNING id INTO v_inq_id;

          RETURN QUERY SELECT v_inq_id, v_sup_id, v_pname, v_sname, v_phone;
        END;
        $$
        """
    )

    # ---- Privileges ----
    op.execute("GRANT SELECT ON TABLE trade_hubs, market_categories TO himagiri_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE seller_profiles, marketplace_slabs, "
        "product_images, rfqs, rfq_quotes, whatsapp_inquiries TO himagiri_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO himagiri_app")
    op.execute(
        "GRANT EXECUTE ON FUNCTION "
        "marketplace_product_cards(text, text, text, bigint, bigint, integer, boolean, text, text, boolean, text, text, integer), "
        "marketplace_seller_products(text), "
        "marketplace_festival_products(text), "
        "marketplace_product_detail(text), "
        "marketplace_product_slabs(bigint, bigint), "
        "resolve_marketplace_slab_price(bigint, text, integer, integer), "
        "marketplace_media_lookup(bigint), "
        "marketplace_seller_logo_lookup(text), "
        "marketplace_seller_public(text), "
        "marketplace_open_rfqs(), "
        "marketplace_rfq_summary(bigint), "
        "marketplace_rfq_mark_quoted(bigint), "
        "record_whatsapp_inquiry_reply(text, text), "
        "marketplace_log_whatsapp_inquiry(bigint, bigint, text, text, text, bigint, text) TO himagiri_app"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_rfq_quotes_cap ON rfq_quotes")
    op.execute("DROP FUNCTION IF EXISTS enforce_rfq_quote_cap()")
    op.execute("DROP TRIGGER IF EXISTS trg_product_images_cap ON product_images")
    op.execute("DROP FUNCTION IF EXISTS enforce_product_image_cap()")
    for fn in (
        "marketplace_log_whatsapp_inquiry(bigint, bigint, text, text, text, bigint, text)",
        "record_whatsapp_inquiry_reply(text, text)",
        "marketplace_rfq_mark_quoted(bigint)",
        "marketplace_rfq_summary(bigint)",
        "marketplace_open_rfqs()",
        "marketplace_seller_public(text)",
        "marketplace_seller_logo_lookup(text)",
        "marketplace_media_lookup(bigint)",
        "resolve_marketplace_slab_price(bigint, text, integer, integer)",
        "marketplace_product_slabs(bigint, bigint)",
        "marketplace_product_detail(text)",
        "marketplace_festival_products(text)",
        "marketplace_seller_products(text)",
        "marketplace_product_cards(text, text, text, bigint, bigint, integer, boolean, text, text, boolean, text, text, integer)",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")

    for table in ("whatsapp_inquiries", "rfq_quotes", "rfqs", "product_images", "marketplace_slabs", "seller_profiles"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")

    op.drop_constraint("ck_orders_channel", "orders", type_="check")
    op.drop_column("orders", "suraksha_status")
    op.drop_column("orders", "delivery_address_text")
    op.drop_column("orders", "channel")

    op.execute("DROP INDEX IF EXISTS uq_products_slug")
    for ck in ("ck_products_indicative", "ck_products_default_unit", "ck_products_moq"):
        op.drop_constraint(ck, "products", type_="check")
    for col in (
        "image_key", "festival_tag", "is_festival_deal", "is_published", "delivery_note",
        "default_unit", "indicative_max_paisa", "indicative_min_paisa", "moq_den", "moq_num",
        "specs_json", "hsn_code", "brand", "title_np", "slug",
    ):
        op.drop_column("products", col)

    op.drop_constraint("ck_order_lines_unit", "order_lines", type_="check")
    op.create_check_constraint("ck_order_lines_unit", "order_lines", OLD_UNITS_CHECK)
    op.drop_constraint("ck_tier_prices_unit", "tier_prices", type_="check")
    op.create_check_constraint("ck_tier_prices_unit", "tier_prices", OLD_UNITS_CHECK)
    op.drop_constraint("ck_product_units_unit", "product_units", type_="check")
    op.create_check_constraint("ck_product_units_unit", "product_units", OLD_UNITS_CHECK)

    op.execute("DROP TABLE IF EXISTS market_categories CASCADE")
    op.execute("DROP TABLE IF EXISTS trade_hubs CASCADE")
