# Himagiri — Market-Ready B2B Implementation & Security Plan

**Baseline verified on disk:** `0008_subscriptions` (`196` backend pytest passing, `18` frontend vitest passing, `AGENTS.md` §3 invariants active).

## 1. Database & Migration Plan (Chaining off `0008_subscriptions`)

### Migration `0009_marketplace_core.py` (`down_revision = "0008_subscriptions"`)
- **Reference tables (no RLS, seeded):**
  - `trade_hubs` (`id`, `slug` UNIQUE, `name`, `name_np`, `district`, `sort_order`) — Birgunj, Kathmandu, Pokhara, Butwal, Biratnagar.
  - `market_categories` (`id`, `slug` UNIQUE, `name`, `name_np`, `description`, `sort_order`) — wires, pipes, steel, switchgear, fasteners, electricals.
- **Tenant-scoped tables (`ENABLE` + `FORCE ROW LEVEL SECURITY` for `himagiri_app`):**
  - `seller_profiles` (`id`, `tenant_id` UNIQUE FK, `slug` UNIQUE, `trade_hub_id` FK, `trust_seal` bool, `response_rate_pct` int, `delivery_note`, `logo_key`, `logo_mime_type`, `is_published` bool, `created_at`, `updated_at`) — policy `tenant_id = GUC OR admin`.
  - `marketplace_slabs` (`id`, `tenant_id` FK, `product_id` FK, `unit`, `min_qty_num` int, `min_qty_den` int, `price_paisa` BIGINT, `created_at`) — unique `(product_id, unit, min_qty_num, min_qty_den)`, `CHECK (price_paisa > 0 AND min_qty_num > 0 AND min_qty_den > 0)`, policy `tenant_id = GUC OR admin`.
  - `product_images` (`id`, `tenant_id` FK, `product_id` FK, `image_key`, `mime_type`, `size_bytes`, `sort_order`, `is_primary` bool, `created_at`) — max 5 images/product enforced, policy `tenant_id = GUC OR admin`.
  - `rfqs` (`id`, `tenant_id` buyer FK, `product_id` nullable FK, `category`, `title`, `unit`, `qty_num`, `qty_den`, `target_price_paisa` nullable BIGINT, `trade_hub_id` FK, `notes`, `state` `'open'|'quoted'|'awarded'|'closed'`, `created_at`, `updated_at`) — policy `tenant_id = GUC OR admin`.
  - `rfq_quotes` (`id`, `rfq_id` FK, `tenant_id` seller FK, `buyer_tenant_id` FK, `unit`, `qty_num`, `qty_den`, `unit_price_paisa` BIGINT, `total_paisa` BIGINT, `delivery_days` int, `notes`, `state` `'submitted'|'accepted'|'rejected'`, `created_at`) — two-sided policy `tenant_id = GUC OR buyer_tenant_id = GUC OR admin`; max 7 quotes per RFQ.
  - `whatsapp_inquiries` (`id`, `tenant_id` supplier FK, `product_id` FK, `inquiry_code` UNIQUE, `buyer_tenant_id` nullable FK, `wa_phone` nullable, `unit`, `qty_text`, `price_ref_paisa` nullable BIGINT, `message_text`, `status` `'new'|'contacted'|'converted'|'closed'`, `draft_order_id` nullable FK, `created_at`) — policy `tenant_id = GUC OR admin`.
- **Table Extensions:**
  - `products`: add nullable storefront columns (`slug`, `title_np`, `brand`, `hsn_code`, `specs_json` JSONB, `moq_num` default 1, `moq_den` default 1, `indicative_min_paisa` BIGINT, `indicative_max_paisa` BIGINT, `default_unit` default `'piece'`, `delivery_note`, `is_published` bool default false, `is_festival_deal` bool default false, `festival_tag`, `image_key`). **Strict RLS unchanged (`tenant_id = GUC OR admin`) — never add `OR is_published`.**
  - `orders`: add `channel` (`'corridor'|'direct'|'rfq'`, default `'corridor'`), `delivery_address_text` nullable text, `suraksha_status` (`'eligible'|'none'`, default `'eligible'`).
- **`SECURITY DEFINER SET search_path = pg_catalog, public` functions (parameterized, zero dynamic SQL):**
  - `marketplace_product_cards(...)` (supports `p_query`, `p_category`, `p_hub_slug`, `p_min_paisa`, `p_max_paisa`, `p_max_moq`, `p_verified_only`, `p_unit`, `p_brand`, `p_festival_only`, `p_sort`, `p_limit`) returning `primary_image_id bigint` (never raw `image_key`).
  - `marketplace_product_detail(p_slug)` returning product metadata + ordered `image_ids bigint[]` + seller summary.
  - `marketplace_seller_products(p_slug)` returning seller profile + published product cards with `primary_image_id`.
  - `marketplace_festival_products(p_tag)` returning curated festival items with `primary_image_id`.
  - `marketplace_product_slabs(p_product_id, p_viewer_tenant_id)` (returns slab prices only if viewer tenant has `kyc_status='verified'` or owns the product).
  - `resolve_marketplace_slab_price(p_product_id, p_unit, p_qty_num, p_qty_den)` (exact `BIGINT` paisa resolution for published products).
  - `marketplace_media_lookup(p_image_id)` & `marketplace_seller_logo_lookup(p_slug)` (returns storage key + mime type ONLY when published).
  - `marketplace_open_rfqs()` (anonymized open RFQs for verified suppliers — zero buyer phone/PAN).

### Migration `0010_market_ready_b2b.py` (`down_revision = "0009_marketplace_core"`)
- **Auth & Multi-Role Extensions:**
  - `users`: `password_hash text`, `password_changed_at timestamptz`.
  - `tenants`: `can_buy boolean NOT NULL DEFAULT false`, `can_sell boolean NOT NULL DEFAULT false`, `trade_hub_id bigint` FK (backfilled: `wholesaler -> can_buy=true`, `supplier -> can_sell=true`).
  - `purpose_tokens` (auth infra, no RLS): `token` PK, `phone`, `purpose` `'signup'|'password_reset'`, `expires_at`, `consumed_at`, `created_at`.
  - `auth_login_attempts` (auth infra, no RLS): `phone` PK, `failed_count`, `locked_until`, `updated_at`.
  - Update `find_user_by_phone`, `find_user_by_id`, plus `find_user_auth_by_phone` (`SECURITY DEFINER SET search_path = pg_catalog, public`) to support Argon2id password verify and session invalidation when `session_tokens.created_at < users.password_changed_at`.
- **Persistent Bulk Cart & Saved Delivery Addresses (`ENABLE` + `FORCE RLS`):**
  - `cart_items` (`id`, `tenant_id`, `product_id` FK, `unit`, `qty_num`, `qty_den`, `created_at`, `updated_at`), unique `(tenant_id, product_id, unit)`.
  - `buyer_addresses` (`id`, `tenant_id`, `label`, `district`, `hub_id` FK, `address_line`, `contact_phone`, `is_default`, `created_at`, `updated_at`).
- **Payment Events & Audit Trail (`ENABLE` + `FORCE RLS`):**
  - `payment_events` (`id`, `tenant_id`, `gateway` `'fonepay'|'esewa'`, `transaction_uuid` UNIQUE, `purpose` `'subscription'|'freight'`, `target_id` bigint, `amount_paisa` BIGINT, `status` `'initiated'|'verified'|'failed'`, `gateway_ref`, `raw_payload` JSONB, `created_at`, `verified_at`) — zero self-custody/wallet.
  - `audit_logs` (`id`, `actor_user_id`, `actor_tenant_id`, `action`, `target_type`, `target_id`, `detail_json` JSONB, `created_at`) — `SELECT, INSERT` grants only for `himagiri_app`.

---

## 2. Backend API Contracts & Security Controls

### Auth & Privacy
- `POST /auth/otp/request {phone, purpose?}` (supports `login|signup|password_reset`; hourly rate limit `429`).
- `POST /auth/otp/verify-token {phone, code, purpose}` → returns single-use `verification_token` (`15m` TTL, 5-attempt lockout).
- `POST /auth/signup` (`Idempotency-Key`, consumes `signup` `verification_token`, validates password ≥ 8 chars, hashes with **Argon2id**, creates `user`, `tenant` (`buyer`/`seller`/`both` -> `wholesaler`/`supplier` + `can_buy`/`can_sell`), and `seller_profiles` if seller/both).
- `POST /auth/login/password` (Argon2id verify, persistent `auth_login_attempts` lockout → `429`, generic `"Invalid phone or password"`).
- `POST /auth/password/forgot` & `POST /auth/password/reset` (consumes `password_reset` `verification_token`, sets `password_changed_at = now()`, revokes all active `session_tokens` for that user).
- `GET /account/privacy/export` (authenticated RLS-scoped personal/tenant export + legal retention metadata).

### Public Marketplace, Media & Filters
- `GET /market/home` (hubs, categories with counts, festival deals, featured products).
- `GET /market/products` (multi-facet search/filter: `q`, `category`, `hub`, `min_paisa`, `max_paisa`, `max_moq`, `verified_only`, `unit`, `brand`, `festival`, `sort`, `limit`; 60 req/min rate limit → `429`).
- `GET /market/suggest` (typeahead suggestions; rate-limited).
- `GET /market/filters` (available brands, units, hubs, price bounds for category/query).
- `GET /market/products/{slug}` (detail + `image_ids` + conditional slab prices only if caller is KYC-verified or owner).
- `GET /market/sellers/{slug}` (seller profile + published products).
- `GET /market/media/{image_id}` (strict int ID, `X-Content-Type-Options: nosniff`, `Cache-Control: public, max-age=86400`, `404` if unpublished).
- `GET /market/sellers/{slug}/logo` (published seller logo stream).

### Seller Storefront, Images & Inquiries
- `GET/PUT /market/sellers/profile` (update hub, delivery note, publish status).
- `POST /market/sellers/logo` (JPEG/PNG/WebP magic-byte verified, ≤ 5 MB).
- `GET /market/sellers/products` & `POST /market/sellers/products` & `PATCH /market/sellers/products/{id}` (manage listing, bilingual `title_np`, specs, MOQ, indicative band, slabs, publish toggle).
- `POST /market/sellers/products/{id}/images` (`Idempotency-Key`, JPEG/PNG/WebP magic bytes, ≤ 5 MB, max 5 images/product, stored under `marketplace/products/{tenant_id}/{product_id}/{uuid}.{ext}`), `DELETE .../images/{image_id}`, `PATCH .../images/{image_id}/primary`.
- `POST /market/inquiries/whatsapp` (creates `#HG-<code>` log entry + returns sanitized `wa.me` link without leaking buyer phone/PAN).
- `GET /market/sellers/inquiries` & `POST /market/sellers/inquiries/{id}/convert-draft` (human-confirmed inquiry tracking).
- WhatsApp webhook captures `#HG-<code>` messages into `whatsapp_inquiries`.

### Bulk Cart, Addresses, RFQs, Tracking & Payments
- `GET /market/cart`, `POST /market/cart/items`, `PATCH /market/cart/items/{id}`, `DELETE /market/cart/items/{id}` (validates published product, valid unit, `qty >= MOQ`, server-side slab price preview).
- `POST /market/cart/checkout` (`Idempotency-Key`, verified buyer KYC required `403 kyc_required`, optional `supplier_tenant_id` & `address_id`, resolves price strictly via `resolve_marketplace_slab_price()`, creates per-supplier `orders(channel='direct')` + `order_lines`, clears checked-out cart items).
- `GET /market/addresses`, `POST /market/addresses`, `PATCH /market/addresses/{id}`, `DELETE /market/addresses/{id}`.
- `POST /market/rfq`, `GET /market/rfq`, `GET /market/rfq/{id}`, `GET /market/sellers/rfqs`, `POST /market/rfq/{id}/quotes` (max 7 quotes, no self-quote), `POST /market/rfq/quotes/{quote_id}/accept` (creates `orders(channel='rfq')`, single-accept `409`).
- `GET /market/orders/{order_id}/tracking` (buyer, supplier, or admin; real corridor timeline from `orders` → `consignments` → `loads` → `load_checkposts` → `documents` → `delivery_otps` + Suraksha status).
- `GET /market/dashboard` (buyer/seller summary: counts, recent tracking, RFQs, cart count, KYC/TrustSEAL, quick-reorder items).
- `backend/app/modules/payments/fonepay.py` (HMAC-SHA512) & `esewa.py` (HMAC-SHA256 `total_amount,transaction_uuid,product_code`) + `POST /payments/{gateway}/initiate` + `POST /payments/{gateway}/verify` (strict constant-time HMAC, replay-safe, zero self-custody/wallets).

### Security & OWASP Hardening
- Middleware security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`).
- `config.py` production guards: reject `*` CORS, reject `change-me-*` / empty secrets on `env=prod`.
- CSV formula injection neutralization (`=`, `+`, `-`, `@`, `\t`, `\r`, including after leading whitespace) in `tally_export` & `vcts_manifest`.

---

## 3. Frontend Storefront & Customer Pages

Preserve warm-paper/ink/sindoor/ledger design tokens (`Noto_Sans`, `Noto_Sans_Devanagari`, `tabular-nums`, `BigInt` paisa math) + backward-compatible E2E selectors on `/login`, `/catalogue`, `/orders`, `/loads`, `/udharo`, `/admin`:
- `/` (public marketplace storefront + role-aware workspace banner / admin & supplier corridor links).
- `/categories/[slug]` & `/search` (collapsible desktop filter sidebar + mobile drawer, multi-facet filters, sort, active chips, product cards with `/market/media/{primary_image_id}`, `Add to Bulk Cart`, `Buy on WhatsApp`).
- `/products/[slug]` (photo gallery + zoom lightbox, seller TrustSEAL card, interactive MOQ slab selector + `BigInt` total or "Verify PAN to Unlock Wholesale Prices", `Add to Bulk Cart`, `Buy on WhatsApp` `#HG-<code>`, Suraksha strip, sticky mobile bar).
- `/sellers/[slug]` (seller storefront, hub, TrustSEAL, logo, catalog).
- `/signup`, `/login` (Password + OTP tabs), `/forgot-password`.
- `/dashboard` (Customer B2B Hub: KPIs, Live Tracking widget, RFQs/Quotes, Saved Addresses, Quick Reorder, PAN KYC link).
- `/cart` (grouped by supplier, MOQ/tier savings, address selector, `Place Bulk Order`, `Send Cart on WhatsApp`) + header cart count badge.
- `/orders/[id]/track` (visual milestone stepper, VCTS number, Bilty PDF download, checkposts with dual BS+AD, POD status, Suraksha info).
- `/rfq` & `/rfq/[id]` (post & compare up to 7 quotes, 1-click accept).
- `/seller/listings` (multi-photo uploader ≤5 photos, primary/delete, MOQ slabs), `/seller/inquiries`, `/seller/subscription` (Fonepay/eSewa/Bank Transfer).

---

## 4. Verification Plan (Failure-First)
1. `backend/tests/test_marketplace_images.py` (magic bytes, >5 MB, >5 images, cross-tenant block, unpublished→404, published→200, `product_images` FORCE RLS).
2. `backend/tests/test_payment_adapters.py` (Fonepay SHA-512 & eSewa SHA-256 valid, tampered HMAC→403, replay idempotency, amount mismatch→422).
3. `backend/tests/test_market_ready_b2b.py` (Argon2id hash, brute-force `429`, generic login error, forgot-password token revocation, `cart_items`/`buyer_addresses` FORCE RLS, below-MOQ block, client price-tampering ignored, unverified buyer checkout `403`, multi-supplier checkout split, tracking IDOR `404`, hostile filter queries).
4. `backend/tests/test_security_owasp_gdpr.py` (OWASP A01–A10, CSV formula injection with leading space, security headers, prod placeholder rejection, search `429` rate limit, GDPR `/account/privacy/export`, dual-role ledger isolation).
5. `alembic downgrade 0008_subscriptions && alembic upgrade head` roundtrip + `test_schema_invariants.py`.
6. `uv run ruff check .`, `uv run pytest -q`, `bandit`, `npm run typecheck && npm run lint && npm test && npm run build`, `npm audit --omit=dev`, `pip-audit`, and live browser E2E verification.
