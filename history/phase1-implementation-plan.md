# Himagiri Phase 1 Implementation Plan

> **For agentic workers:** execute tasks in order, TDD (failing test → run → implement → run → commit). **Milestone gating: implement ONLY the milestone the human has approved. Approved now: Milestone 1.** Milestones 2–6 are outlines; expand each into full tasks only after approval.

**Goal:** Ship the Phase 1 pilot platform for the Birgunj–Kathmandu corridor: a FastAPI modular monolith on PostgreSQL 16 with tenant RLS, covering the 5 core modules, plus the Next.js PWA and WhatsApp webhooks.

**Architecture:** Lean modular monolith — no Redis/Kafka/K8s. One FastAPI app, SQLAlchemy 2 (sync) + Alembic, PostgreSQL 16 hosted in Nepal. Every tenant-scoped table: `ENABLE` + `FORCE ROW LEVEL SECURITY`, always tested as non-superuser role `himagiri_app`. Async work: `SKIP LOCKED` transactional outbox table.

**Tech stack:** Python (uv, ≥3.12) · FastAPI · SQLAlchemy 2 (sync) · Alembic · psycopg 3 · Pydantic v2 · pytest + httpx · PostgreSQL 16. Frontend (Milestone 6): Next.js App Router, TypeScript, Tailwind PWA.

**Spec:** `AGENTS.md` (architecture + binding invariants §3) and `HimagiriBusinessModel.md` (commercial requirements). Where anything here disagrees with `AGENTS.md` §3, §3 wins.

## Global Constraints (binding, from AGENTS.md §3)

1. **Money:** `BIGINT` paisa (or `NUMERIC(14,2)`); never `FLOAT`/`DOUBLE`/JS `number`. Enforced by a schema test that scans all model columns.
2. **Idempotency-Key** header required and enforced on order/ledger/settlement mutations (M1 establishes helper + pattern; M2/M5 endpoints must use it).
3. **Ledger:** `SUM(amount) = 0` per journal entry; `agency` (2300 freight clearing) strictly separate from `principal` (5000 carrier cost). (M5)
4. **RLS:** `ENABLE` + `FORCE ROW LEVEL SECURITY` on tenant-scoped tables; always tested as a non-superuser DB role. Wholesaler downstream contractor lists invisible to anchor suppliers.
5. **Time:** all timestamps UTC (`timestamptz`); deterministic **BS↔AD lookup table** (never approximate offsets); normalize Devanagari digits `०–९` → `0–9` at API ingress.
6. **State guards:** no `sealed`/`in_transit` without declared-value insurance certificate (Civil Code 2074 s606) + VCTS ack; prepaid LTL freight gate before pooled dispatch; offline driver POD held in `delivered_pending_verification` until server-verified Photo+OTP. (M3/M4)
7. **NRB/statutory:** no self-custodied escrow/wallet — load 21+ agency settlement only via licensed bank tripartite escrow/nodal account or NRB-licensed PSP; no balance-sheet lending; no official VAT billing inside Himagiri; PAN/VAT seller verification + written/electronic agreement per Electronic Commerce Act 2081. (M1 enforces the seller gate; M5 the settlement rails)
8. **AI boundary:** human-confirmed tasks only (WhatsApp order-book parsing); never autonomous money movement, freight pricing, load approval, detention payout, or credit decisions.

## Environment (verified 2026-12-14)

- PostgreSQL 16.4 runs as Docker container `nepal_b2b_db` on `127.0.0.1:5432`. Superuser role `b2b_user` (password `user`). Pre-existing DBs: `nepal_b2b`, `nepal_b2b_test`, and a **legacy `himagiri` DB with 40 tables from earlier work — out of scope, must not be touched or dropped**. Non-superuser role `himagiri_app` already exists; M1 resets its dev password to `himagiri_app` (flag: if other tooling used this role, reconcile).
- Tests bootstrap a fresh `himagiri_test` DB and run the app as `himagiri_app` (full RLS in effect for API tests).
- Python via `uv` (system 3.14; fall back to 3.12 if a wheel is missing).

## Milestones

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Foundation, DB RLS Harness & Module 1 (Identity & PAN/VAT KYC) | **Complete** — 39/39 tests green (2026-12-14) |
| 2 | Catalog & Orders (Tally/BUSY import, unit conversions) | **Complete** — 69/69 tests green (2026-12-14) |
| 3 | Zone LTL Pooling Engine (cutoffs, pooling, dispatch guards) | **Complete** — 117/117 tests green, ruff clean (2026-12-14) |
| 4 | Compliance & Docs Generator (Bilty PDF, VCTS manifest, POD) | **Complete** — 141/141 tests green, ruff clean (2026-12-14) |
| 5 | Udharo Ledger & Exports (double-entry, Tally/BUSY export, settlement) | **Complete** — 160/160 tests green, ruff clean (2026-12-14) |
| 6A | Backend WhatsApp Cloud API module + CORS | **Complete** — 173/173 tests green, ruff clean (2026-12-14) |
| 6B | Next.js PWA (frontend) | **Complete** — typecheck/lint clean, 12/12 vitest, production build (2026-12-14) |
| 2A-1 | Pilot-to-production backend readiness | **Complete** — 195/195 tests green, ruff clean (2026-12-14) |
| 2A-2 | Production deploy stack + minimal admin UI | **Complete** — compose config valid, frontend typecheck/lint/test/build, 196/196 backend tests (2026-12-14) |

Verification gate for every milestone: `uv run pytest` green (incl. non-superuser RLS + zero-sum ledger tests where applicable); frontend milestones add `tsc --noEmit`, lint, build.

---

# Milestone 1 — Foundation, Database RLS Harness & Module 1 (Identity & PAN/VAT KYC)

**Scope decisions (recorded):**
- **Sync SQLAlchemy 2** (no async engine): lean monolith; simpler transaction-scoped RLS session variables. Revisit only if a real need appears.
- **Tenant context** = transaction-local GUCs `app.current_tenant_id` / `app.is_admin`, set by the auth dependency after token verification. Only the FastAPI process holds the app role; RLS defends against app bugs and enforces isolation at the DB.
- **Login lookup** via `SECURITY DEFINER` function `find_user_by_phone(phone)` (auth is platform infra; `users` rows stay RLS-protected; the phone→tenant directory is not tenant data).
- **Idempotency** = row in `idempotency_keys (endpoint, key)` inserted in the same transaction as the mutation; unique violation → `409`. Phase A replay contract: duplicate = rejected, not re-served from cache.
- **OTP:** 6-digit codes stored as sha256 hashes, 5-min expiry, single-use, max 5 requests/hour/phone (429 beyond). Codes never returned by the API.
- **Platform admin** (Himagiri ops, `role='platform_admin'`, `tenant_id NULL`) is seeded by migration, phone `9800000001`. Tenants (supplier/wholesaler) and their owner users are created only by the platform admin.
- **Dealer-tier rate gating** (AGENTS.md module 1): supplier-scoped `dealer_tiers` + `dealer_tier_assignments` keyed by the dealer phone the supplier knows. Catalog prices (M2) resolve a buyer's tier through these tables.
- **SaaS pricing** on tenants: `monthly_price_paisa BIGINT` (starter 250000 / growth 500000 / multi-branch 900000 paisa; wholesalers 0).
- **E-Commerce Act 2081 seller gate:** `ensure_seller_active` requires supplier `kyc_status='verified'` AND a signed `seller_contracts` row. Enforced on seller-config endpoints now and on all catalog/order endpoints from M2.
- **Outbox + idempotency tables** land now (foundation infra) with a `FOR UPDATE SKIP LOCKED` claim test; event producers arrive with M2+.
- **BS↔AD:** `bs_ad_months` lookup table seeded BS 2070–2099 (or max range supported by the data source); converter does exact table lookups only. Seed data generated once from the `nepali-datetime` package (dev-time only; runtime never imports it).
- **No frontend in M1** — `tsc`/lint/build N/A until Milestone 6.

**File list (complete, nothing else in M1):**

```
.gitignore
backend/pyproject.toml            # deps + dev group (pytest, httpx, nepali-datetime)
backend/README.md                # dev/test setup commands
backend/alembic.ini
backend/migrations/env.py        # URL from HIMAGIRI_DB_OWNER_URL (migrations run as owner)
backend/migrations/script.py.mako
backend/migrations/versions/0001_foundation_rls_identity.py
backend/scripts/gen_bs_seed.py   # regenerates the bs_ad_months INSERT block
backend/app/__init__.py
backend/app/main.py              # create_app(), includes identity router
backend/app/core/config.py       # pydantic-settings (DATABASE_URL)
backend/app/core/db.py           # engine, SessionLocal, get_db, tenant GUC helpers
backend/app/core/money.py        # format_npr(paisa), SaaS price table (paisa)
backend/app/core/timeutil.py     # utcnow()
backend/app/core/nepali.py       # normalize_digits(), bs_to_ad(), ad_to_bs() via lookup
backend/app/core/idempotency.py  # require_idempotency(db, key, endpoint) → 409 on replay
backend/app/modules/identity/models.py   # Tenant, User, OtpCode, SessionToken,
                                         # SellerContract, DealerTier, DealerTierAssignment
backend/app/modules/identity/schemas.py   # pydantic v2, Devanagari-normalizing validators
backend/app/modules/identity/auth.py       # OTP issue/verify, tokens, get_current_user,
                                           # require_platform_admin / require_tenant_owner / ensure_seller_active
backend/app/modules/identity/terms.py     # SELLER_CONTRACT_VERSION + terms text (ECA 2081)
backend/app/modules/identity/routes.py    # all M1 endpoints
backend/tests/conftest.py        # role+test-DB bootstrap, alembic run, fixtures, OTP monkeypatch
backend/tests/test_core_utils.py
backend/tests/test_schema_invariants.py
backend/tests/test_identity_api.py
backend/tests/test_rls.py
```

**Tables (all money `BIGINT` paisa, all timestamps `TIMESTAMPTZ` UTC):**

| table | tenant-scoped (RLS) | key columns |
|---|---|---|
| `tenants` | yes (policy on `id`) | `kind supplier\|wholesaler`, `pan CHAR(9)`, `vat_registered`, `kyc_status pending\|verified\|rejected`, `kyc_verified_at/by`, `monthly_price_paisa BIGINT` |
| `users` | yes | `tenant_id NULL`=platform admin, `phone UNIQUE`, `role platform_admin\|owner\|staff` |
| `seller_contracts` | yes (unique per tenant) | `contract_version`, `terms_sha256`, `accepted_by`, `accepted_at` |
| `dealer_tiers` | yes | unique `(tenant_id, name)` |
| `dealer_tier_assignments` | yes | `dealer_phone`, `tier_id`, unique `(tenant_id, dealer_phone)` |
| `otp_codes` | no (auth infra) | `phone`, `code_hash`, `expires_at`, `consumed_at` |
| `session_tokens` | no (auth infra) | `token PK`, `user_id`, `tenant_id`, `expires_at`, `revoked_at` |
| `idempotency_keys` | no | unique `(endpoint, key)` |
| `outbox_events` | no (worker infra) | `topic`, `payload JSONB`, `attempts`, `processed_at` |
| `bs_ad_months` | no (reference) | PK `(bs_year, bs_month)`, `ad_start DATE`, seeded |

RLS policy (every tenant-scoped table):
```sql
USING (tenant_col = NULLIF(current_setting('app.current_tenant_id', true), '')::bigint
       OR current_setting('app.is_admin', true) = 'on')
WITH CHECK (same)
```

**M1 endpoints (all money in/out = paisa ints):**

| endpoint | auth | idempotent |
|---|---|---|
| `POST /auth/otp/request {phone}` | — | — |
| `POST /auth/otp/verify {phone, code}` → `{token, user, tenant}` | — | — |
| `GET /tenants/me` | any | — |
| `POST /tenants/me/contract/accept` | supplier owner | ✔ |
| `GET/POST /tenants/me/dealer-tiers` | supplier owner (GET); POST also `ensure_seller_active` | POST ✔ |
| `POST /tenants/me/dealer-tier-assignments {dealer_phone, tier_id}` | supplier owner + active seller | ✔ |
| `POST /platform/tenants {kind, name, pan?, vat_registered?, saas_tier, owner_phone, owner_name}` | platform admin | ✔ |
| `POST /platform/tenants/{id}/kyc/verify` | platform admin | ✔ |

---

### Task 1: Scaffold, git init, dependency lock

**Files:** `.gitignore`, `backend/pyproject.toml`, `backend/app/**` package skeletons, `backend/app/core/config.py`, `backend/app/core/db.py`, `backend/README.md`, `backend/alembic.ini`, `backend/migrations/env.py` (+`script.py.mako`).

- [x] `git init` at repo root; `.gitignore`: `.venv/ __pycache__/ .env .pytest_cache/ *.pyc`
- [x] `pyproject.toml`: deps `fastapi uvicorn[standard] sqlalchemy>=2 alembic psycopg[binary] pydantic pydantic-settings`; dev group `pytest httpx nepali-datetime` (latest is 1.0.8.5 — plan's ">=1.6" was wrong)
- [x] `config.py`: `Settings.database_url` from env `HIMAGIRI_DATABASE_URL`
- [x] `db.py`: sync engine, `sessionmaker`, `get_db` dependency, `set_tenant_guc(db, tenant_id)` / `set_admin_guc(db)`
- [x] Steps: `uv sync` → `uv run python -c "import app.main"` → Expected: exit 0. **Done (commit 2c23897)**

### Task 2: Migration 0001 + test harness + schema-invariant tests

**Files:** `backend/migrations/versions/0001_foundation_rls_identity.py`, `backend/scripts/gen_bs_seed.py`, `backend/tests/conftest.py`, `backend/tests/test_schema_invariants.py`.

- [x] Write failing `test_schema_invariants.py`: no `Float`/`Double`/`REAL` columns in metadata; all 5 tenant tables have `relrowsecurity` AND `relforcerowsecurity` in `pg_class`; `bs_ad_months` seeded (anchor rows: BS 2081-01-01 → 2024-04-13, BS 2082-01-01 → 2025-04-14)
- [x] Run → Expected: FAIL (no tables) — **observed: 38 errors, all `UndefinedTable`**
- [x] `conftest.py`: connect as owner (`HIMAGIRI_DB_OWNER_URL`, default `postgresql+psycopg://b2b_user:user@127.0.0.1:5432/postgres`); ensure role `himagiri_app` (create or `ALTER ROLE ... PASSWORD 'himagiri_app'`); drop/create `himagiri_test`; `GRANT CONNECT`; run `alembic upgrade head` via subprocess; set `HIMAGIRI_DATABASE_URL` to app-role URL **before** importing the app; per-test fixture truncates all tables and re-seeds platform admin (phone `9800000001`); OTP monkeypatched to fixed code
- [x] Migration 0001: create the 10 tables; `ENABLE`+`FORCE` RLS + policies on the 5 tenant tables; `find_user_by_phone(phone) SECURITY DEFINER`; `GRANT SELECT/INSERT/UPDATE/DELETE ON ALL TABLES + USAGE ON SEQUENCES + EXECUTE ON FUNCTIONS TO himagiri_app`; seed platform admin user; embed `bs_ad_months` INSERT block (BS 2070–2099) generated by `scripts/gen_bs_seed.py` from `nepali-datetime` (cross-checked against the two anchor dates)
- [x] Run pytest → Expected: PASS. **Done (commit e23cda1, with Tasks 3–5 in the same TDD flow)**

### Task 3: Core utils — money, time, Nepali localization

**Files:** `backend/app/core/money.py`, `timeutil.py`, `nepali.py`, `backend/tests/test_core_utils.py`.

- [x] Failing tests: `normalize_digits("९८४१२") == "98412"`; `format_npr(250000) == "NPR 2,500.00"`; `utcnow()` tz-aware UTC; `bs_to_ad(2081,1,1) == date(2024,4,13)`, `bs_to_ad(2082,1,1) == date(2025,4,14)`; `ad_to_bs(date(2024,4,13)) == (2081,1,1)`; roundtrip across seeded range; out-of-seeded-range raises `ValueError`
- [x] Run → Expected: FAIL — **observed RED, then GREEN after implementation (commit e23cda1)**
- [x] Implement: pure table lookups (`bs_ad_months` via session), no offset arithmetic beyond exact day addition inside a table-sourced month
- [x] Final-review fix (commit dc7d299): `ad_to_bs` now raises for dates past the last seeded month instead of fabricating a day number

### Task 4: Identity module — models, auth, routes

**Files:** `backend/app/modules/identity/{models,schemas,auth,terms,routes}.py`, `backend/tests/test_identity_api.py`.

**Interfaces produced (consumed by M2+):** `get_current_user`, `require_platform_admin`, `require_tenant_owner`, `ensure_seller_active(db, tenant)`, `require_idempotency(db, key, endpoint)`, `session` fixtures.

- [x] Failing API tests (TestClient, app role, real RLS): OTP request/verify happy path; wrong code 401; OTP single-use; 6th OTP request in an hour → 429; no token → 401; platform admin creates supplier (SaaS starter → `monthly_price_paisa=250000`) and wholesaler (`=0`); replay same `Idempotency-Key` → 409 with only one tenant created; missing `Idempotency-Key` → 422; admin verifies KYC → `/tenants/me` shows `verified`; supplier owner accepts contract; wholesaler owner cannot (403); `dealer-tiers` POST blocked before KYC+contract (403 `seller_not_active`); after verify+accept → tier + assignment created; assignment to unknown tier → 422/404; supplier B owner sees zero of supplier A's tiers via GET; Devanagari digits accepted in phone/PAN at ingress
- [x] Run → Expected: FAIL — **observed RED (`UndefinedTable`), then GREEN**
- [x] Implement models/schemas/auth/routes per the endpoint table above. Ruling while fixing: `db.commit()` clears the transaction-local tenant GUC, so no endpoint queries after commit — responses are built from ORM objects (two endpoints fixed, e23cda1)
- [x] Run → Expected: PASS. **Done (commit e23cda1)**

### Task 5: RLS harness tests (non-superuser, raw SQL)

**Files:** `backend/tests/test_rls.py`.

- [x] Raw `psycopg` connections as `himagiri_app`: GUC tenant A sees only A rows (users/tiers/assignments); tenant B likewise; GUC unset → zero rows; INSERT with other tenant id → RLS violation; `is_admin='on'` GUC sees all; outbox: two connections `SELECT ... FOR UPDATE SKIP LOCKED` while first holds tx → second gets the other row, never blocks
- [x] Run → Expected: PASS. **Done (commit e23cda1)**

### Task 6: Full suite + status update

- [x] `uv run pytest -q` → **39 passed, 1 benign framework deprecation warning**
- [x] Update this file: Milestone 1 status → **Complete**; report to the human; STOP and wait for Milestone 2 approval. **Done (this edit)**

---

# Milestones 2–6 (outlines — expand into full tasks only after approval)

## Milestone 2 — Catalog & Orders

**Scope decisions (recorded):**
- **CSV import only.** Tally/BUSY both export CSV; `.xlsx` is deferred until an anchor actually sends one (openpyxl dep + fixtures not warranted yet). Ruling — flag if you need Excel now.
- Single module `app/modules/catalog_orders/` (matches "Catalog & Orders" in AGENTS.md §2).
- **Exact quantities:** order qty is a rational (`qty_num`/`qty_den` INTEGER, never float); API accepts `"12"`, `"12.5"`, `"25/2"` as strings, parsed via `Fraction`. Unit conversions (`units_per_base`) likewise rational. Line totals: `qty × price_paisa` exact integer math, rounded **half-up to whole paisa** (NPR has no half-paisa) — deterministic, no float anywhere.
- **Price visibility:** `products`/`product_units`/`tier_prices` are supplier-scoped under strict RLS — buyers never read them directly. Buyers get catalog + price resolution through `SECURITY DEFINER` functions `dealer_catalog(tenant, phone)` and `resolve_dealer_price(tenant, phone, product, unit)` so a buyer sees **only their own tier's prices** (dealer-tier rate gating; no cross-tier price leaks).
- **Orders are two-sided:** `orders`/`order_lines` carry `tenant_id` (supplier) + `buyer_tenant_id`; RLS policy is `(tenant_id = current OR buyer_tenant_id = current OR is_admin)`. Endpoints enforce who may write what (buyer creates, supplier confirms).
- **State machine (M2 portion):** `draft → confirmed` (supplier), `draft → cancelled` (either side). `dispatched` exists in the CHECK constraint but no transition exposes it — that lands in M3 behind the insurance + VCTS + prepaid gates (AGENTS.md §3.6).
- **Import semantics:** one CSV row per (sku, unit, tier, price): `sku,name,category,unit,units_per_base,tier,price_npr`; first row of a sku carries name/category; re-import **upserts** (weekly rate-card refresh); all-or-nothing (any error row → 422, nothing written). `dry_run` mode validates and reports without writing; `commit` requires `Idempotency-Key`.
- **Ingress normalization everywhere:** Devanagari digits normalized in sku/unit-per-base/tier/price/qty before parsing.
- No VAT fields on orders — official VAT billing stays in Tally/BUSY (AGENTS.md §3.7).
- Outbox producers: `order.created` / `order.confirmed` / `order.cancelled` with int-paisa payloads.

**New tables (all money BIGINT paisa, timestamptz UTC):**

| table | RLS policy | key columns |
|---|---|---|
| `products` | supplier-scoped | unique `(tenant_id, sku)`, `category` |
| `product_units` | supplier-scoped | unique `(product_id, unit)`, unit ∈ kg/coil/bundle/piece/foot, `per_base_num/den` |
| `tier_prices` | supplier-scoped | unique `(product_id, tier_id, unit)`, `price_paisa BIGINT` |
| `orders` | supplier OR buyer | `state ∈ draft/confirmed/cancelled/dispatched`, `total_paisa BIGINT` |
| `order_lines` | supplier OR buyer | `qty_num/qty_den`, `price_paisa`, `line_total_paisa` |

**New endpoints:**

| endpoint | auth | idempotent |
|---|---|---|
| `POST /catalog/import?mode=dry_run\|commit` (CSV body) | supplier owner, active seller | commit ✔ |
| `GET /catalog/products` | supplier owner | — |
| `GET /catalog/buyer?supplier_tenant_id=` | owner (buyer side) | — |
| `POST /orders {supplier_tenant_id, lines:[{product_id, unit, qty}]}` | buyer owner | ✔ |
| `GET /orders`, `GET /orders/{id}` | either side (RLS scopes) | — |
| `POST /orders/{id}/confirm` | supplier owner | ✔ |
| `POST /orders/{id}/cancel` | either side owner | ✔ |

### Task 1: Migration 0002 + schema-invariant/RLS tests

**Files:** `backend/migrations/versions/0002_catalog_orders.py`, extend `tests/test_schema_invariants.py` + `tests/test_rls.py`.

- [x] RED: extend `TENANT_TABLES` with the 5 new tables; add raw non-superuser test: supplier GUC sees its order, buyer GUC sees it too, third tenant sees none, cross-tenant insert blocked. Run → FAIL (`UndefinedTable`) — **observed: 31 failures, M1's 38 still green**
- [x] Migration 0002: 5 tables (+CHECKs, uniques, indexes), ENABLE+FORCE RLS + policies (orders/order_lines use the OR-buyer form), `dealer_catalog` + `resolve_dealer_price` SECURITY DEFINER, GRANTs for `himagiri_app` (0001's ALL-TABLES grant does not cover new tables)
- [x] GREEN, commit `feat(catalog_orders): migration 0002 tables, rls, price-resolution functions` — **done in 7480e43**

### Task 2: CSV import (dry-run + commit, upsert, Devanagari ingress)

**Files:** `app/core/money.py` (+`npr_str_to_paisa`, `line_total_paisa`), `app/modules/catalog_orders/csv_import.py`, `tests/test_catalog_import_api.py`, extend `tests/test_core_utils.py`.

- [x] RED tests: dry-run valid → report, nothing written; error rows (unknown tier, bad price, dup price, missing name) → 422 all-or-nothing; commit creates products/units/prices with exact paisa (`"1250.50"` → 125050); Devanagari price works; commit requires `Idempotency-Key` (422) and replay → 409; re-import upserts new price; wholesaler/inactive supplier → 403
- [x] Implement parser (pure) + endpoint; commit `feat(catalog): tally/busy csv import with dry-run, upsert, exact paisa` — **done in 7480e43**
- [x] Ruling while fixing: `normalize_digits` strips separators (right for phones) and was mangling SKUs (`ROD-TMT` → `RODTMT`). Added `translate_devanagari_digits` (digits only) for identifiers; also legitimized same-unit-multi-tier price rows (conversion must agree across rows)

### Task 3: Catalog reads with dealer-tier gating

**Files:** `app/modules/catalog_orders/routes.py`, `tests/test_catalog_api.py`.

- [x] RED tests: supplier lists own products with all tier prices; buyer catalog shows **only their tier's prices** (second tier's price absent); buyer without tier assignment → 403 `dealer_not_assigned`; supplier owner gets no backdoor view of their own catalog as a buyer
- [x] Implement via `dealer_catalog`; commit `feat(catalog): buyer-facing gated catalog` — **done in 7480e43**

### Task 4: Orders lifecycle

**Files:** `app/modules/catalog_orders/{models,schemas,routes}.py`, `tests/test_orders_api.py`.

- [x] RED tests: buyer creates order (exact totals, fractional qty `"0.5"` × NPR 1.25 → 63 paisa half-up), no-key 422, replay 409 single order; unknown product/unit/no-tier-price → 422; supplier confirms → `confirmed` + outbox event; confirm non-draft → 409; cancel draft by either side, cancel non-draft → 409; isolation via API: supplier C and buyer D see nothing; outbox events carry int paisa
- [x] Implement; commit `feat(orders): order lifecycle with exact money, idempotency, outbox events` — **done in 7480e43**

### Task 5: Full suite + status update

- [x] `uv run pytest -q` → **69 passed, 0 failed, exit 0**; update this file status; report; STOP for Milestone 3 approval.

### Pre-M3 Hardening — complete (2026-12-14)

Audit fixes applied to the M1+M2 backend before starting Milestone 3. **86/86 tests green, `ruff check .` clean.**

- **Strict money/qty parsing:** `qty`, `price_npr`, `units_per_base` no longer pass through phone-oriented `normalize_digits`; they use `translate_devanagari_digits` + strict regexes (money `^\d+(\.\d{1,2})?$` via `npr_str_to_paisa`, units `^\d+(/\d+)?$`, qty `^\d+(\.\d+)?(/\d+)?$`) → 422 on `"1-2"` / `"1 2"` (negative tests on all three paths).
- **OTP:** per-code `verify_attempts` (max 5 → row invalidated until a new code), atomic single-use consume (`UPDATE ... WHERE consumed_at IS NULL RETURNING id`, 0 rows → 401), HMAC-keyed hash via `HIMAGIRI_OTP_SECRET` (no more bare `sha256(phone:code)`), opportunistic purge of expired codes/tokens on OTP issue (keeps rows the hourly rate limit still needs).
- **Legacy DB footgun removed:** `config.py` + `alembic.ini` defaults now `himagiri_dev` — the legacy `himagiri` DB can never be touched by accident.
- **Migration `0003_hardening`:** `idempotency_keys.tenant_id` + unique `(endpoint, key, tenant_id)` `NULLS NOT DISTINCT` (same key reusable across tenants; NULL/admin scope still collides), partial unique index `uq_tenants_pan` → duplicate PAN → 409 on tenant create and `kyc/verify`, `otp_codes.verify_attempts`.
- **N+1 eliminated:** `GET /orders` and `GET /catalog/products` use batched `IN (...)` reads (SELECT-count regression tests pin the constant query count) + `limit` query param (1–500, default 100).
- **CSV import:** 20 MB cap — Content-Length fast path + streamed size check → 413; `request: Request` signature fixed.
- **Test reset** queries `pg_tables` at runtime (excludes `bs_ad_months`, `alembic_version`) — no hardcoded table list.
- **`bs_to_ad(2099, 12, 1)`** fixed: last seeded month validates against the documented 32-day BS max (shortcut noted — seed one more year for exactness).
- **Tooling:** `ruff` in dev deps (B008 ignored — FastAPI `Depends()` idiom), `.github/workflows/ci.yml` (uv sync, ruff, pytest on a postgres:16 service), README dev-OTP note corrected.

## Milestone 3 — Zone LTL Pooling Engine

**Scope decisions (recorded):**
- **Zones** are platform reference data (no RLS), seeded in migration 0004: `name`, `adjacency_group` (SW/C/E), weekly `cutoff_weekday` + `cutoff_time` (Nepal time NPT +05:45). Seeds: `Kalanki–Balkhu` (SW); `Teku–Tripureshwor`, `Baneshwor–Koteshwor`, `Kalimati–Balaju`, `Gongabu–Chabahil` (C); `Satdobato–Lagankhel`, `Bhaktapur–Thimi` (E).
- **Compatibility, not identical SKUs:** `category_compat(category → compat_group)` seeded table (lowercase match). A load's consignments may mix any products whose categories map to **one** compat group (hardware + electricals + pipes + fasteners all pool as `general`). An unmapped category refuses assembly — ops must classify, never silently pooled.
- **Consignment = one confirmed order's shipment**, created by supplier ops: zone, delivery address, `declared_weight_g` (INTEGER grams, human-entered — no auto-calc), `freight_paisa` (BIGINT, human-entered). Two-sided RLS (supplier OR buyer) so buyers track freight status; loads stay supplier-only (carrier cost + declared value are sensitive).
- **Prepaid freight gate:** consignment `freight_status: awaiting_payment → cheque_received → funds_cleared`. Electronic methods (`connectips`/`fonepay`/`bank_transfer`) clear immediately against a human-entered reference; cheques need the second `cheque_cleared` step. Himagiri only **records** confirmations — no escrow, no wallet, no balance sheet (NRB boundary).
- **Load assembly validations:** consignments all mine + unassigned; zones in **one adjacency group**; **≤ 3 distinct zones**; categories in one compat group; summed weight ≤ `capacity_kg` (default 10000, 10-tonne truck); **stops > 3 → `mini_truck_split = true`** (flag + warning, not a block — the split decision is human). `cutoff_at` recorded from the zone group's next weekly cutoff (NPT → UTC, BS display).
- **State machine (loads):** `assembled → sealed → in_transit → delivered_pending_verification` (+ `cancelled` from assembled). Seal is blocked without **all three**: declared-value insurance record (Civil Code 2074 s606: number + `declared_value_paisa > 0`), VCTS ack on **every** consignment (VCTS entries are per-consignment in Nepal), and `funds_cleared` freight on every consignment — all missing reasons reported together. POD submission moves `in_transit → delivered_pending_verification` and **nothing in M3 leaves that state** — M4's server-verified Photo+OTP completes delivery.
- **No autonomous pricing (AI boundary):** carrier cost, freight quotes, weights are all human-entered reference data; the only computed numbers are sums, cutoff datetimes, and BS display.
- **Outbox worker:** `app/worker.py`, Postgres-only (`FOR UPDATE SKIP LOCKED`, no Redis/Kafka/Celery). One `tick(db)` processes a batch; failures bump `attempts`, `attempts ≥ 5` stops retrying (kept for inspection); default handler logs to stdout; `python -m app.worker` runs the loop. Real consumers (WhatsApp M6, bank packager M5) register later.
- **Idempotency** tenant-scoped on every new mutation (post-hardening `require_idempotency`).
- **BS cutoff display:** `GET /pooling/cutoffs` returns each zone's next cutoff in UTC + BS (`2083-09-16 (Poush 1)`) via the `ad_to_bs` lookup — the calendar's first production consumer. New `NEPALI_MONTHS` constant in `nepali.py`.

**New tables (migration 0004; money BIGINT paisa, weights INTEGER grams, timestamptz UTC):**

| table | RLS | key columns |
|---|---|---|
| `zones` | none (reference, seeded) | unique `name`, `adjacency_group`, `cutoff_weekday`, `cutoff_time` |
| `category_compat` | none (reference, seeded) | PK `category`, `compat_group` |
| `consignments` | supplier OR buyer | unique `order_id`, `zone_id`, `declared_weight_g`, `freight_paisa`, `freight_status`, `payment_method/ref/cleared_at`, `vcts_ack_number/acked_at`, `load_id` nullable |
| `loads` | supplier | `state` CHECK (assembled/sealed/in_transit/delivered_pending_verification/delivered/cancelled), carrier fields + `carrier_cost_paisa`, `capacity_kg`, `mini_truck_split`, insurance fields, `cutoff_at`, transition timestamps |

**New endpoints (all mutations require tenant-scoped `Idempotency-Key`):**

| endpoint | auth | notes |
|---|---|---|
| `POST /consignments {order_id, zone_id, delivery_address, declared_weight_kg, freight_paisa}` | supplier owner, active seller | only from a **confirmed** own order (409 if already consigned) |
| `GET /consignments` | either side (RLS) | buyers track freight status |
| `POST /consignments/{id}/freight/payment {method, reference}` | supplier owner | electronic → `funds_cleared`; cheque → `cheque_received` |
| `POST /consignments/{id}/freight/clear` | supplier owner | cheque_cleared → `funds_cleared` |
| `POST /consignments/{id}/vcts-ack {acknowledgement_number}` | supplier owner | |
| `POST /loads {consignment_ids, carrier_name, carrier_phone, carrier_cost_paisa, capacity_kg?}` | supplier owner, active seller | validations above; `stops > 3` → mini-truck flag |
| `GET /loads`, `GET /loads/{id}` | supplier owner | wholesalers 403 |
| `POST /loads/{id}/insurance {certificate_number, declared_value_paisa}` | supplier owner | s606 record |
| `POST /loads/{id}/seal` | supplier owner | **the guard**: insurance + all VCTS + all freight cleared |
| `POST /loads/{id}/depart` | supplier owner | sealed → in_transit |
| `POST /loads/{id}/pod {received_by, photo_count ≥ 1, notes?}` | supplier owner | → `delivered_pending_verification` (held for M4 verification) |
| `POST /loads/{id}/cancel` | supplier owner | assembled → cancelled |
| `GET /pooling/cutoffs` | any owner | next cutoff per zone: UTC + BS |

Outbox events: `consignment.created`, `load.assembled`, `load.sealed`, `load.in_transit`, `load.pod_pending`, `consignment.freight.cleared`.

### Task 1: Migration 0004 + invariant/RLS tests
**Files:** `backend/migrations/versions/0004_pooling.py`, `tests/test_schema_invariants.py` (+2 tables), `tests/test_rls.py` (+ raw consignment two-sided / load supplier-only tests), `tests/conftest.py` (`RESET_EXEMPT` += zones, category_compat).
- [x] RED → migration (tables, checks, RLS ENABLE+FORCE + policies, grants, seeds) → GREEN, commit. **Done in 204f396.** RED-phase fixes: FK ordering (loads before consignments), GRANT SELECT on the reference tables (missed initially — `permission denied for table zones`), ORM models for zones/category_compat so `consignments.zone_id`'s FK resolves at flush.

### Task 2: Consignment lifecycle + freight gate + VCTS
**Files:** `app/modules/pooling/{__init__,models,schemas,routes}.py`, `tests/test_pooling_api.py`.
- [x] RED: create from confirmed order; draft order 409; other supplier's order 404; connectips clears instantly; cheque two-step; clear-without-cheque 409; vcts ack (409 on repeat); idempotency replay 409; buyer sees own consignment. **All green in 204f396.**

### Task 3: Load assembly + cutoff display
**Files:** `app/modules/pooling/routes.py` (+cutoff helper), `app/core/nepali.py` (+`NEPALI_MONTHS`), tests.
- [x] RED: same-group 2–3 zones OK; mixed groups 422; 4 zones 422; unknown category 422; mixed steel+wires+pipes pools fine; weight over capacity 422; stops > 3 → mini-truck flag; `cutoff_at` UTC + `GET /pooling/cutoffs` BS string cross-checked against `ad_to_bs`. **All green in 204f396.**

### Task 4: Dispatch state machine with all guards
- [x] RED: seal without anything → 403 listing all reasons; partial compliance → remaining reasons (uncleared consignment named); insurance + VCTS + cleared freight → sealed; depart before/after seal; POD hold state (nothing in M3 exits it); cancel only from assembled. **All green in 204f396.**

### Task 5: Outbox worker (Postgres-only)
**Files:** `app/worker.py`, `tests/test_worker.py`, `app/core/config.py` (batch/attempts/poll settings).
- [x] RED: tick processes events; failing handler bumps attempts and retries next tick, then dies at the cap; batches via `outbox_batch`; unknown topic → default logger with topic. **All green in 204f396.**

### Task 6: Full verification + status
- [x] `uv run ruff check .` → **All checks passed** (fixed: import order, unused unpacked vars in tests, `datetime.UTC`, worker catch-all noqa with justification)
- [x] `uv run pytest -q` → **117 passed / 0 failed, exit 0** (86 hardening baseline + 31 new M3). Frontend checks N/A (M6).

## Milestone 4 — Compliance & Docs Generator

**Scope decisions (recorded):**
- **ObjectStore protocol** (`app/core/storage.py`): `put(key, data)` / `get(key)` / `exists(key)`. **Local write-once FS backend** is the default (dev + pytest, zero extra containers): content-addressed keys `f"{tenant_id}/{doc_type}/{sha256}.bin"`, created with `O_CREAT|O_EXCL` so an existing key can never be overwritten. **S3 adapter** (`HIMAGIRI_STORAGE_BACKEND=s3` + `HIMAGIRI_S3_*` env: endpoint/bucket/keys — MinIO or Nepal-hosted S3) uses `IfNoneMatch='*'` puts for the same write-once guarantee; boto3 is imported lazily so local dev never touches it.
- **PDFs via fpdf2** (lean, pure-python). Determinism: fixed `creation_date` passed in → identical input produces identical bytes (tested). Latin-1 sanitization for core-font safety — `shortcut:` Devanagari text in PDFs needs a Noto TTF + shaping pass in M6; Phase A bilties render Latin names/numbers.
- **Bilty is per consignment** (Nepali practice), printable after the load is assembled. Re-generation is refused — one bilty per consignment (partial unique index). Print content: bilty no, AD + BS dates, consignor (supplier name/PAN/owner phone), consignee (buyer name/PAN/owner phone), load/truck block (carrier, vehicle no, capacity, zones, insurance certificate + declared value NPR), items (sku/name/unit/qty/rate/amount in NPR), goods value + freight + total in NPR.
- **DRI VCTS manifest** is per **load**: structured JSON or CSV (`GET /loads/{id}/vcts-manifest?format=json|csv`) with consignment/vehicle/PAN fields for manual portal upload (no VCTS API integration — human submits). Needs `loads.vehicle_no` (migration 0005, human-entered at assembly) and a `tenant_brief(tenant_id)` SECURITY DEFINER function so suppliers can render consignee name/PAN without cross-tenant RLS reads.
- **Documents table + append-only hash chain:** every stored object gets a `documents` row: `sha256`, `size`, `mime`, `storage_key`, `seq`, `prev_hash`, `doc_hash = sha256(prev_hash:content_sha:doc_type)`. Chain scope = (supplier tenant, consignment or NULL for tenant-level docs like contracts). Tampering is detectable by walking the chain. Partial unique indexes: one `bilty` per consignment, one `seller_contract` per tenant.
- **Upload validation:** 10 MB cap (`HIMAGIRI_MAX_UPLOAD_BYTES`), magic-byte sniffing (JPEG/PNG/WebP for POD photos; PDF for contracts) — declared MIME must match sniffed bytes.
- **POD verification completes the M3 hold:** photos are uploaded per consignment after `POST /loads/{id}/pod` (each call stores one object + documents row, type `pod_photo`). Then `POST /consignments/{id}/pod/request-otp` issues a single-use delivery OTP to the **buyer owner's phone** (`tenant_owner_phone` definer function, HMAC hash like M1, 5-min expiry, 3 requests/hour limit). `POST /consignments/{id}/pod/verify {code}` enforces the same hardening as M1: per-code attempt limit with atomic invalidate, atomic consume — and requires ≥1 stored photo. Marks `consignments.pod_verified_at`; when **every** consignment on the load is verified the load flips `delivered_pending_verification → delivered` and emits `pod.verified` (M5's 48h settlement trigger — no autonomous payout).
- **Check-post pings:** `load_checkposts` rows (Mugling, Thankot, …) with UTC timestamps + BS display on GET.
- **RLS:** `documents` two-sided (buyers read their consignments' bilties/PODs and can stream content; cross-tenant blocked); `delivery_otps`, `load_checkposts` supplier-only. All ENABLE+FORCE, tested as non-superuser.
- **Idempotency** tenant-scoped on every mutation; `limit` pagination on new list endpoints (`GET /documents`, `GET /loads/{id}/checkposts`).
- Canonical `*_source.html` files are never touched (none exist in this repo; PDFs are generated, not converted from them).

**New tables (migration 0005):** `documents` (two-sided RLS, chain columns, partial uniques), `delivery_otps` (supplier RLS, M1-style attempts/consume), `load_checkposts` (supplier RLS); new columns `loads.vehicle_no`, `consignments.pod_verified_at`; definer functions `tenant_brief(bigint)`, `tenant_owner_phone(bigint)`; grants.

**New endpoints:**

| endpoint | auth | notes |
|---|---|---|
| `POST /consignments/{id}/bilty` | supplier owner | renders + stores immutable PDF; 409 if one exists |
| `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/content` | either side (RLS) | metadata + bytes stream; `limit` on list |
| `GET /loads/{id}/vcts-manifest?format=json\|csv` | supplier owner | DRI VCTS manual-portal export |
| `POST /loads/{id}/pod-photos` (raw body, `X-Consignment-Id`) | supplier owner | 10 MB cap, magic bytes, idempotent |
| `POST /consignments/{id}/pod/request-otp` | supplier owner | buyer-owner phone, 429 over 3/hour |
| `POST /consignments/{id}/pod/verify {code}` | supplier owner | photo + single-use OTP; load → `delivered` when all consignments verified; `pod.verified` event |
| `POST /tenants/me/contract/document` (raw PDF body) | supplier owner | signed PAN/VAT contract, tenant chain |
| `POST /loads/{id}/checkpost {name, note?}` / `GET /loads/{id}/checkposts` | supplier owner | UTC + BS display, `limit` |

Outbox events: `bilty.generated`, `contract.document.stored`, `pod.verified`.

### Task 1: ObjectStore + storage tests
**Files:** `backend/app/core/storage.py`, `tests/test_storage.py`, `pyproject.toml` (+`boto3`, +`fpdf2`, dev `pypdf`), `app/core/config.py` (storage settings).
- [x] RED: write-once (`O_EXCL`) — second put of same key raises; get/exists roundtrip; unknown backend raises; traversal-key rejection. **GREEN in d90003a** (fix: map `FileExistsError` → `ObjectExistsError`).

### Task 2: Migration 0005 + RLS/invariant tests
**Files:** `migrations/versions/0005_compliance.py`, extend `tests/test_rls.py` + `tests/test_schema_invariants.py`, `pooling/models.py` (+`vehicle_no`, `pod_verified_at`).
- [x] RED → tables/columns/functions/policies/grants → GREEN. Ruling: `documents.storage_key` is **not** unique — content-addressed keys may back several documents (same photo reused across consignments = dedup, not an error); partial uniques instead: one bilty per consignment, one contract per tenant.

### Task 3: Bilty PDF (deterministic, NPR/BS/PAN) + VCTS manifest
**Files:** `app/modules/compliance/{bilty,vcts builder}.py`, `tests/test_bilty_pdf.py` (pypdf text extraction), routes.
- [x] RED: same input → identical bytes (fixed creation date); `%PDF` magic; extracted text contains bilty no, BS + AD date, `NPR 290,500.00`-style totals, supplier + buyer PAN, insurance ref, vehicle, items; sanitizer maps punctuation and replaces non-latin chars. **GREEN in d90003a.**

### Task 4: Documents + hash chain + contract upload + buyer access
**Files:** `compliance/{models,schemas,routes}.py`, `tests/test_compliance_api.py`.
- [x] RED: bilty endpoint stores doc + genesis chain link (`doc_hash = sha256(prev:content:type)`, verified by recomputation); chain links bilty → photo (`prev_hash = bilty.doc_hash`, seq 2); 409 on regenerate; contract upload validates PDF magic before the already-stored check, 409 on duplicate; buyer lists/streams own bilty, other buyer 404, buyer cannot mint bilties; oversized upload 413 (streamed, not just Content-Length). **GREEN in d90003a.**

### Task 5: POD photos + delivery OTP + `delivered` transition + checkposts
- [x] RED: photo upload magic/cap/state guards; request-otp 429 over 3/hour; wrong codes burn attempts (5) then the code is dead; verify requires stored photo (403) and pending state; per-consignment verification → load `delivered` **only when every consignment verified**; `pod.verified` outbox event with int paisa/ids; checkpost pings UTC + BS display with `limit` pagination. **GREEN in d90003a.**

### Task 6: Full verification + status
- [x] `uv run ruff check .` → **All checks passed** (auto-fixed import order, `datetime.UTC`, unused unpacked test vars)
- [x] `uv run pytest -q` → **141 passed / 0 failed, exit 0** (117 M3 baseline + 24 new M4 tests; one hardening test updated to the renamed public `hash_otp`). Frontend checks N/A (M6).

## Milestone 5 — Udharo Ledger & Exports

**Scope decisions (recorded):**
- **Chart of accounts (fixed codes):** `1100` bank/cash confirmations, `1200` Udharo receivable (per buyer), `2100` Carrier payable, `2300` **Freight clearing (agency — bank tripartite escrow / NRB-licensed PSP pass-through)**, `4000` goods trade reference, `5000` **Carrier cost (principal)**. Agency and principal legs live in different codes and never mix in one journal's purpose.
- **Journal postings by business event:** udharo invoice link (dr 1200 buyer / cr 4000, ref order + external Tally invoice no); receipt (dr 1100 / cr 1200 per allocation — partial allocation allowed, sums validated); consignment freight cleared (dr 1100 / cr **2300**, ref consignment+payment ref — hooked into M3's freight endpoints); load departure (dr **5000** / cr 2100, ref load — hooked into M3's depart endpoint); settlement payout confirmed (dr 2300 for bank/PSP rails or dr 1100 for principal pilot loads / cr 2100, ref settlement).
- **Zero-sum enforced twice:** service-level validation (422 before any insert) AND a PostgreSQL **deferred constraint trigger** so an unbalanced journal cannot commit even via raw SQL. Lines have `CHECK (amount <> 0)`.
- **Immutability at the privilege level:** the app role gets only `SELECT, INSERT` on `journal_entries`/`journal_lines` — no `UPDATE`, no `DELETE`, so not even a bug can rewrite a posted journal. Corrections and disputes go through `POST /ledger/journals/{id}/reverse` (a mirrored, negated entry type `reversal`).
- **Buyer visibility:** `journal_entries` is supplier-only; `journal_lines` carries `buyer_tenant_id` and is two-sided (like orders/documents), so a buyer sees exactly the lines about them — dates, memo, refs, balance — never the supplier's full books.
- **Aging** derives from journal lines only (single source of truth): outstanding per invoice = Σ dr1200 − Σ cr1200 for the order ref; buckets 0–30 / 31–60 / 61–90 / 90+ by the invoice line's business `entry_date` (backdatable to the real Tally invoice date, so tests are deterministic without clock tricks).
- **Contractor site ledgers** are **wholesaler-only** tables (`site_ledgers`, `site_ledger_lines`): RLS `tenant_id = current`, no buyer column, no supplier path at all — an anchor supplier cannot read a wholesaler's contractor list or balances (raw non-superuser test). Signed amounts: due positive, payment negative.
- **Tally/BUSY export:** one CSV (`GET /ledger/export`) with voucher rows (UTC + BS dates, buyer PAN via the `tenant_brief` definer function, external invoice no, order ref, NPR-formatted paisa). `shortcut:` Tally's native XML envelope is deferred — BUSY/Excel CSV import covers both tools' Phase A flows; add XML when an anchor's Tally version demands it.
- **48h settlement (per your decision, one worker process):** `HANDLERS` in `app/worker.py` become `(db, payload)`; the `pod.verified` handler idempotently creates a `carrier_settlements` row (`pending_bank_payout`, `due_at = delivered_at + 48h`, amount = the load's carrier cost). Rail choice: supplier's total load count ≤ 20 → `principal`; > 20 → `bank_tripartite_escrow` (the NRB gate — from load 21 agency settlement runs only through a licensed bank escrow/nodal account or an NRB-licensed PSP; the confirm endpoint re-validates and 403s a principal rail past the gate). The worker ticks with the `app.is_admin` GUC (platform infra, same trust as migrations — it only ever *creates an instruction*). **No self-custodied wallet anywhere:** marking `settled` requires an explicit human call with `bank_ref` + `Idempotency-Key` that posts the balancing journal; nothing ever moves money on its own.
- **Bank credit packager:** `bank_consents` are wholesaler-owned (RLS wholesaler-only — suppliers cannot see who consented): bank-named, `expires_at`, revocable with a timestamp (the audit record; generated packs are never stored, so revocation means nothing left to delete). `GET /credit/file?consent_id=` builds the factual 12-month JSON on the fly: order volume, verified-POD rate, udharo receipts/aging, dispute (reversal) count, and **document hash-chain integrity verified live** (walks the M4 chain and recomputes every `doc_hash`; a tampered row flips `chain_intact` to false). Facts only — no score, no recommendation.
- All new tables get `ENABLE` + `FORCE RLS`; every mutation is tenant-scoped-idempotent; new lists paginate with `limit`.

**New tables (migration 0006):** `journal_entries`, `journal_lines` (two-sided, constraint trigger, INSERT-only grants), `carrier_settlements` (unique per load, rail + status checks), `site_ledgers` + `site_ledger_lines` (wholesaler-only), `bank_consents` (wholesaler-only).

**New endpoints:**

| endpoint | auth | notes |
|---|---|---|
| `POST /ledger/udharo-invoice {order_id, external_invoice_no, invoice_date?}` | supplier owner | dr 1200 / cr 4000; invoice link to Tally |
| `POST /ledger/receipts {buyer_tenant_id, amount_paisa, method, reference, allocations}` | supplier owner | partial allocation; sums validated |
| `GET /ledger/udharo/aging`, `GET /ledger/journals`, `GET /ledger/journals/{id}` | supplier owner | limit pagination |
| `POST /ledger/journals/{id}/reverse` | supplier owner | disputes — never in-place edits |
| `GET /ledger/export` (CSV) | supplier owner | UTC + BS, PAN, NPR from paisa |
| `GET /ledger/my` | buyer owner | own lines + balance only |
| `GET /settlements`, `POST /settlements/{id}/confirm {bank_ref, rail?}` | supplier owner | human/bank confirmation; NRB gate re-checked |
| `POST /sites`, `POST /sites/{id}/entries`, `GET /sites`, `GET /sites/{id}` | wholesaler owner | contractor site ledgers, isolated |
| `POST /credit/consents`, `POST /credit/consents/{id}/revoke`, `GET /credit/consents`, `GET /credit/file?consent_id=` | wholesaler owner | bank-named, expiring, revocable |

Outbox events: `settlement.instructed`, `settlement.settled`.

### Task 1: Migration 0006 + ledger service + zero-sum/immutability tests
**Files:** `migrations/versions/0006_ledger.py`, `app/modules/ledger/{__init__,models,service}.py`, `tests/test_ledger_api.py`, extend `tests/test_rls.py` + `test_schema_invariants.py`.
- [x] RED: unbalanced service post → 422; raw SQL unbalanced commit → deferred trigger exception; app-role UPDATE/DELETE on journals → permission denied; RLS: journal_lines two-sided, site ledgers supplier-blind (raw), consents private. **GREEN in 90c9303.** (The trigger even caught my own unbalanced RLS test seed — fixed by inserting both lines in one statement.)

### Task 2: Udharo invoices, receipts, aging, reverse, buyer view, export
- [x] RED→GREEN: invoice link posts dr 1200 / cr 4000 with external invoice no; receipt partial allocation, over-allocation 422, allocation-sum 422; backdated invoices land in 31–60 / 90+ buckets, paid orders show 0 outstanding; reverse mirrors negated (original byte-identical via GET); `GET /ledger/my` buyer view isolated (other buyer empty, `/ledger/journals` 403); export CSV with BS date + buyer PAN + `NPR 290,000.00`. **Done in 90c9303.**

### Task 3: Freight/depart ledger hooks
- [x] RED→GREEN: freight clear (electronic or cheque-cleared) posts dr 1100 / cr **2300**; depart posts dr **5000** / cr 2100. **Done in 90c9303.**

### Task 4: 48h settlement via the worker
**Files:** `app/worker.py` (handlers `(db, payload)` + per-event admin GUC), `app/modules/ledger/handlers.py`, `tests/test_settlements.py`, updated `tests/test_worker.py`.
- [x] RED→GREEN: tick on `pod.verified` creates the instruction (`pending_bank_payout`, `due_at = delivered_at + 48h` verified in SQL, rail by load count) — idempotent re-tick; confirm 403s `principal` past load 20 (NRB 2079) and settles via `bank_tripartite_escrow` posting dr **2300** / cr 2100; principal confirm posts dr 1100 / cr 2100; double confirm 409. **Done in 90c9303.**

### Task 5: Bank credit packager + consents
- [x] RED→GREEN: consent create (201, bank-named, future expiry enforced) / revoke (audit row) / expiry gates the file (expired via time-shifted row); supplier 403 on consent routes (`ensure_wholesaler`); pack JSON: borrower PAN, order volume ints, `verified_rate`, udharo receipts + `aging_open_invoices`, disputes count, live hash-chain check (tampering a document row flips `chain_intact` to false), `no_lending_recommendation: true`, no score keys. **Done in 90c9303.**

### Task 6: Full verification + status
- [x] `uv run ruff check .` → **All checks passed** (auto-fixed: import order, `datetime.UTC`, unused imports/unpacked vars)
- [x] `uv run pytest -q` → **160 passed / 0 failed, exit 0** (141 M4 baseline + 19 new M5 tests). Frontend checks N/A (M6).

## Milestone 6 — Next.js PWA + WhatsApp Cloud API webhooks

**Decisions (user-approved):** pnpm (installed: 12.2.3, Node 26) · Meta WhatsApp Business **Cloud API** (hub challenge + `X-Hub-Signature-256` HMAC-SHA256 + `WhatsAppSender` interface with a dev stub) · frontend lives in `frontend/` beside `backend/`.

**Tooling ruling at 6B start (recorded):** the `frontend/` scaffold was created earlier with **npm** (`package-lock.json`, `node_modules/` present) and no `pnpm` binary exists on this machine, so 6B uses **npm**. Scaffold: Next.js 16.5.1 (App Router, Turbopack, Cache Components), React 19.3.1, TypeScript strict, Tailwind CSS 4.3.3. The existing `node_modules/` was kept (no re-run of `create-next-app`); `vitest` was added as a dev dependency.

**Scope decisions (recorded):**
- **Webhook auth = the signature.** `GET /webhooks/whatsapp` echoes `hub.challenge` when `hub.verify_token` matches `HIMAGIRI_WHATSAPP_VERIFY_TOKEN`; `POST` verifies `X-Hub-Signature-256` (constant-time) against `HIMAGIRI_WHATSAPP_APP_SECRET` before parsing — invalid or missing → 403. Unauthenticated endpoints by design (Meta calls them); every tenant write first re-resolves identity (driver phone ↔ load.carrier_phone; sender phone ↔ buyer owner) and then sets the tenant GUC explicitly.
- **Dedup:** `whatsapp_messages` (unique message id, no RLS — platform log like outbox). Replays return 200 `duplicate` — Meta retries must not error.
- **Photo drafts are intake, never orders:** an inbound image message stores the media metadata + caption immutably in `ObjectStore` and creates an `order_drafts` row (`draft_pending_human_confirmation`) for the sender's buyer tenant. Confirm/discard are human actions; the real order is typed by a human through the normal catalogue flow. `shortcut:` binary media download (Meta Media API + access token) lands with production credentials — Phase A stores the metadata object.
- **Check-post pings:** text `cp <load_id> <place> [note]` (Devanagari digits normalized) from the load's carrier phone → `load_checkposts` row.
- **Read-only contractor messages:** `POST /whatsapp/contractor-quote` and `/whatsapp/contractor-ledger` (wholesaler owner) render factual text — quotation lines / site balance — and send via `WhatsAppSender`. Dev stub logs; Cloud sender posts to Graph API when `HIMAGIRI_WHATSAPP_ACCESS_TOKEN` is set.
- **CORS** for the local frontend origin on the backend.
- **New endpoint `GET /suppliers`** (owner auth, definer `supplier_directory()`): the wholesaler catalogue picker needs the supplier list.
- **Frontend money:** `formatPaisaToNpr(paisa: string | bigint)` — BigInt/string only, zero JS float arithmetic on money; JSON integers < 2^53 are exact on parse and converted to BigInt at the boundary. All money/qty renders go through a `<Money>` component with `tabular-nums`.
- **Auth:** OTP token in localStorage (Phase A; cookie sessions deferred), `useSession` context; PWA `manifest.json` + `Noto Sans` + `Noto Sans Devanagari` via `next/font`; no service worker yet (`shortcut:` offline SW deferred — installability via manifest first).
- **Design direction (frontend-design pass):** a corridor paperwork console — ink-on-paper tables, sindoor red (#C8402A) reserved for actions and gate states, ledger green (#1F6E43) for balances settled, dense mobile-first operational layout; the memorable element is the load **gate checklist** (insurance / VCTS / freight shown as a stamp row before `Seal`). No SaaS card kit.

**Backend additions:** migration 0007 (`whatsapp_messages` log, `order_drafts` buyer-RLS), `app/modules/whatsapp/{__init__,models,schemas,sender,routes}.py`, CORS + settings in `main.py`/`config.py`, `GET /suppliers`, `POST/GET /drafts/{id}/{confirm,discard}` buyer routes.

**Frontend:** `frontend/` (pnpm + Next.js App Router + TypeScript strict + Tailwind): `src/lib/{money.ts (+vitest), api.ts, session.tsx}`, `src/components/{Money,Layout}.tsx`, routes `/login`, `/` (role-aware), `/catalogue`, `/orders`, `/order/[token]`, `/loads`, `/pod/[token]`, `/udharo`, `public/manifest.json`.

### Task 1: Migration 0007 + WhatsApp module (webhooks, drafts, check-posts, sender) — TDD
**Files:** `migrations/versions/0007_whatsapp.py`, `app/modules/whatsapp/{__init__,models,schemas,sender,routes}.py`, `app/main.py` (CORS + router), `config.py`, `tests/test_whatsapp_api.py`.
- [x] RED → GREEN: hub challenge ok/wrong-token 403; signature valid → processed, invalid/missing → 403; replay → 200 duplicate, no double-write; `cp` ping from carrier phone creates a checkpost (Devanagari digits normalized), wrong phone ignored; image → write-once ObjectStore object + draft for the buyer's tenant; drafts list/confirm/discard (human decision, `Idempotency-Key` required); contractor quote/ledger via stub sender; unknown phone ignored.
- [x] RLS: `order_drafts` ENABLE + FORCE in migration 0007; added to `TENANT_TABLES` and covered by a raw non-superuser test (buyer owns its drafts, other buyer + supplier see zero, cross-tenant insert blocked).
- [x] Deliberate design: `schemas.py` types only our own request bodies; Meta webhook payloads stay raw dicts behind the HMAC check.

### Task 2: `GET /suppliers` + CORS + pytest green + ruff clean
- [x] `supplier_directory()` definer fn + `GET /suppliers` (owner auth, id + name only); CORS now reads comma-separated `HIMAGIRI_CORS_ORIGINS` (default `http://localhost:3000`) — **renamed from the planned `HIMAGIRI_FRONTEND_ORIGIN` to the plural origins form approved for 6A**; preflight covered by a test; full backend suite green; ruff clean.

### Session boundary
**6A ends here.** Tasks 3–5 (frontend scaffold, routes, CI/frontend verification) belong to Session 6B. `frontend/` was NOT created or committed in 6A.

### Task 3: Frontend scaffold + money utility (vitest)
- [x] Kept the existing App Router + TS strict + Tailwind scaffold (npm, Next 16.5.1); `money.ts` with `formatPaisaToNpr` BigInt-only plus boundary helpers (`toPaisaString`, `parseNprToPaisa`, `paisaToSafeNumber`) and 12 vitest cases (0, 125050, negatives, huge bigint values, NPR round-trip, unsafe-number refusal); `public/manifest.json` + `public/icon.svg`; `Noto Sans` + `Noto Sans Devanagari` via `next/font`.

### Task 4: Frontend routes (login, dashboard, catalogue, orders, order/[token], loads, pod/[token], udharo)
- [x] `src/lib/{api,session,useApi}.ts(x)` (Idempotency-Key on every mutation, bearer token in localStorage, `NEXT_PUBLIC_API_URL` default `http://localhost:8000`), `src/components/{Money,Layout,ui}.tsx` (`<Money>`/`<Qty>` enforce `tabular-nums`); role-aware dashboard; supplier CSV import + buyer tier catalogue/cart→order; order list/detail with supplier confirm and WhatsApp draft review/confirm/discard; loads gate checklist (insurance/VCTS/freight stamps) + insurance/seal/depart/POD/check-posts; POD photo + OTP; udharo aging/settlements/export and wholesaler ledger/site ledgers/bank consents. Dynamic routes use Suspense boundaries (Cache Components).

### Task 5: Verification + CI + Phase 1 close
- [x] backend `uv run ruff check .` clean + `uv run pytest -q` 173 passed; frontend `npm run typecheck` clean, `npm run lint` clean, `npm test` 12 passed, `npm run build` succeeds (11 routes); `.github/workflows/ci.yml` gained the frontend job (`npm ci` → typecheck → lint → test → build); plan status: Milestone 6 and **Phase 1 complete**.

---

## Phase 2A-1 — Backend pilot-to-production readiness

**Scope:** health/auth hardening, live Sparrow SMS + Meta WhatsApp Cloud API adapters, Devanagari bilty PDF + Tally export date filters, migration 0008 SaaS subscriptions with 90-day pilot caps. Docker/Caddy and `frontend/` were deliberately untouched (2A-2).

**Decisions (recorded):**
- OTP **delivery** is a provider interface (`HIMAGIRI_OTP_PROVIDER=dev|sparrow|whatsapp`, dev stub default); generation + HMAC hashing stay in `auth.py`, and the dev console/file log remains double-gated and never enters an HTTP response. Gateway failures are 502 and leave the stored code retryable. Startup refuses an unknown provider, a live provider with missing credentials, and `HIMAGIRI_ENV=prod` with the dev default `HIMAGIRI_OTP_SECRET`.
- Bilty PDF: bundled Noto Sans (Latin) + Noto Sans Devanagari TTFs (`app/modules/compliance/fonts/`, OFL) with fpdf2 + `uharfbuzz` shaping. Text is split into script runs so mixed names (`PVC पाइप`) render both fonts; the pypdf test asserts Nepali supplier/buyer/item names survive after stripping shaping control chars (HarfBuzz reorders matras into glyphs with no ToUnicode entry).
- Subscriptions: `pilot` = 90 days free at starter caps (500 SKUs / 3 users); `starter` 500/3, `growth` 2,000/10, `multi_branch` unlimited/25 — prices reuse `SAAS_PRICES_PAISA` (BIGINT paisa). Paid periods are 30 days. Wholesalers are free forever (no row, never expired).
- Grace mode is write-only gating: catalog import (dry-run and commit), order creation against the expired supplier, and supplier order confirmation are blocked; reads and `/ledger/export` keep working.
- RLS: `tenant_subscriptions`/`subscription_payments` are ENABLE + FORCE; a supplier reads only its own rows, writes are admin-only. `subscription_state(bigint)` (definer) is the read used by write gates so a buyer can check a supplier's grace state without cross-tenant SELECT.
- `GET /health` is DB-reachability liveness (503 with `{"status":"error"}`); `POST /auth/logout` revokes the presented bearer token in `session_tokens`, so reuse is an immediate 401.
- Tally export gained optional inclusive AD `from_date`/`to_date`; reversed bounds are 422.

### Verification — Phase 2A-1
- [x] `uv run ruff check .` → **All checks passed**.
- [x] `uv run pytest -q` → **195 passed / 0 failed** (includes live-adapter tests with mocked `httpx`, subscription caps/grace/admin flow, raw non-superuser subscription RLS, Nepali bilty text, health/logout, startup guards).
- [x] `uv run python -m alembic upgrade head` on `himagiri_dev` → `0008_subscriptions` (existing supplier backfilled onto a pilot).
- [x] `uv run python scripts/seed_demo.py` re-run (idempotent; now also creates the demo supplier's pilot row).

---

## Phase 2A-2 — Production deploy stack + minimal admin UI

**Scope:** repo-root production deployment (Docker Compose + Caddy) and the minimal platform-admin PWA surface. The backend's business rules are unchanged; only `GET /platform/tenants` was added as the admin console's tenant picker.

**Decisions (recorded):**
- One public entry: Caddy terminates TLS and routes `/` → Next.js, `/api/*` → FastAPI with the prefix stripped. `NEXT_PUBLIC_API_URL` is therefore `https://<domain>/api` and is inlined at frontend build time.
- Postgres and MinIO publish **no host ports**; the `internal` Compose network is `internal: true`. Only Caddy publishes 80/443.
- Migrations run in a one-shot `migrate` service as the owner role before backend/worker start. The API and worker run as the non-superuser `himagiri_app` role, created by the Postgres init script, so RLS is always in effect.
- MinIO bucket + a least-privilege app user are created by a one-shot `minio-init` (`mc`); the backend never uses MinIO root credentials.
- Backend image: multi-stage uv build from `uv.lock`, non-root runtime, Devanagari TTFs included. Frontend image: Next.js `output: "standalone"`, non-root `nextjs` user.
- The backend healthcheck in Compose hits `GET /health` via python urllib (the slim image has no curl).
- Admin console: `/admin` is role-gated in the UI, and every API call is still enforced server-side (403 for non-admins).
- Sign out calls `POST /auth/logout` (token revoked server-side) before clearing the local session.
- Supplier dashboard shows the plan badge plus an expiring-soon (≤14 days) or expired read-only grace-mode banner from `GET /tenants/me/subscription`.
- Secrets only ever live in `.env.prod` (git-ignored); `.env.prod.example` has placeholders, never real values.

---

# Verification log

| date | milestone | commands | result |
|---|---|---|---|
| 2026-12-14 | 1 | `uv sync`; `uv run python -c "import app.main"`; `uv run python scripts/gen_bs_seed.py` (anchor assertions); `uv run pytest -q` (fresh `himagiri_test` DB via Alembic, app runs as non-superuser `himagiri_app`) | 39 passed / 0 failed (after RED→GREEN cycles + review fix dc7d299). Frontend `tsc/lint/build`: N/A in M1 (PWA is Milestone 6). |
| 2026-12-14 | 2 | `uv run pytest -q` (migration 0002 applied to fresh `himagiri_test`; app as `himagiri_app`) | 69 passed / 0 failed (31 new M2 tests; RED observed before implementation). Frontend checks N/A. |
| 2026-12-14 | 3 | `uv run ruff check .`; `uv run pytest -q` (migration 0004 on fresh `himagiri_test`; app + raw RLS tests as non-superuser `himagiri_app`) | ruff: All checks passed. Tests: 117 passed / 0 failed (31 new M3 tests; RED observed before implementation). Frontend checks N/A. |
| 2026-12-14 | 4 | `uv run ruff check .`; `uv run pytest -q` (migration 0005 on fresh `himagiri_test`; storage on local write-once FS) | ruff: All checks passed. Tests: 141 passed / 0 failed (24 new M4 tests; RED observed before implementation). Frontend checks N/A. |
| 2026-12-14 | 5 | `uv run ruff check .`; `uv run pytest -q` (migration 0006 on fresh `himagiri_test`; worker runs in-process) | ruff: All checks passed. Tests: 160 passed / 0 failed (19 new M5 tests incl. zero-sum trigger + supplier-blind site-ledger raw RLS). Frontend checks N/A. |
| 2026-12-14 | 6A | `uv run ruff check .`; `uv run pytest -q` (migration 0007 on a fresh `himagiri_test`; webhooks driven with HMAC-signed Meta payloads; `order_drafts` RLS raw as non-superuser `himagiri_app`) | ruff: All checks passed. Tests: 173 passed / 0 failed (171 from `3d95d16` + CORS preflight test + `order_drafts` raw RLS test). Frontend checks N/A (Session 6B). |
| 2026-12-14 | 6B | `npm run typecheck`; `npm run lint`; `npm test`; `npm run build` (frontend, Next 16.5.1); backend `uv run ruff check .`; `uv run pytest -q` | typecheck clean; lint clean; 12 vitest passed; build OK (11 routes, dynamic routes partial-prerendered behind Suspense); ruff clean; 173 backend tests passed. PWA manifest + Noto Sans/Devanagari; npm (no pnpm binary). |
| 2026-12-14 | pre-M3 hardening | `uv run ruff check .`; `uv run pytest -q` (migration 0003 applied to fresh `himagiri_test`; app as `himagiri_app`) | 86 passed / 0 failed (16 new regression tests; RED observed before implementation). `ruff check .` clean. |
| 2026-12-14 | 2A-1 | `uv run ruff check .`; `uv run pytest -q` (migration 0008 on a fresh `himagiri_test`; adapters mocked with `httpx`; subscription RLS raw as non-superuser `himagiri_app`); `uv run python -m alembic upgrade head` + seed re-run on `himagiri_dev` | ruff: All checks passed. Tests: 195 passed / 0 failed (18 new: health/logout/startup guards, Sparrow + WhatsApp Cloud payload/timeout tests, subscriptions caps/grace/payments, export dates, Nepali bilty). `himagiri_dev` at `0008_subscriptions`; demo seed still idempotent. Frontend/Docker untouched (2A-2). |
| 2026-12-14 | 2A-2 | `docker compose --env-file .env.prod.example -f docker-compose.prod.yml config`; frontend `npm run typecheck && npm run lint && npm test && npm run build`; backend `uv run ruff check .`; `uv run pytest -q` | compose config valid (required secrets fail fast when unset); frontend: typecheck/lint clean, 16 vitest passed, standalone production build (12 routes incl. `/admin`) and the standalone `server.js` serves `/` + `/admin`; backend: ruff clean, 196 passed / 0 failed (new `GET /platform/tenants` test). Backend `docker build` was attempted but not completed here (throttled registry pulls); the Dockerfiles use the standard uv / Next standalone multi-stage patterns. Plan status: **Phase 2A complete**. |
