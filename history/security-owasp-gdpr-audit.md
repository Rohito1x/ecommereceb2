# Himagiri — Security, OWASP Top 10, Business-Logic & GDPR / Nepal Privacy Audit

**Audit Verdict:** **PASS** (0 Critical / 0 High open findings; 1 High container-env misconfiguration discovered during live verification and remediated + regression-tested).

**Scope & Environment Verified:**
- Real **PostgreSQL 16** (`himagiri_test` for pytest, `himagiri_local` for Docker runtime) queried by non-superuser role `himagiri_app` with `ENABLE` + `FORCE ROW LEVEL SECURITY`.
- Backend test suite: `207 passed, 1 warning in 175.34s` (`ruff check --ignore EXE002 .` -> `All checks passed!`).
- Static security & dependency scans:
  - `bandit -r app -c pyproject.toml`: `8,555` LOC scanned -> **0 High**, **0 Medium**, **5 Low** (all 5 reviewed below).
  - `pip-audit` against frozen non-dev `uv.lock` export: **No known vulnerabilities found**.
  - `npm audit --omit=dev`: **0 vulnerabilities** (`found 0 vulnerabilities`).
- Live Playwright E2E + `axe-core`: `7 passed (14.8s)` with **0 critical accessibility violations**.

---

## 1. Remediated Finding During Verification

### [HIGH → FIXED] `HIMAGIRI_DB_OWNER_URL` Leaked into Runtime Containers via YAML Anchor
- **What we found:** `docker-compose.prod.yml` placed `HIMAGIRI_DB_OWNER_URL` inside the shared `&backend-env` YAML anchor, which caused live `himagiri-backend-1` and `himagiri-worker-1` containers to receive the PostgreSQL owner connection string (`himagiri`), bypassing `FORCE ROW LEVEL SECURITY` if runtime env were ever exposed. The existing test in `backend/tests/test_security_owasp_gdpr.py` only sliced text between service blocks and missed the YAML anchor.
- **Root-cause fix applied:**
  1. Removed `HIMAGIRI_DB_OWNER_URL` from `&backend-env` in `docker-compose.prod.yml` and attached it strictly to the one-shot `migrate` service (`alembic upgrade head`).
  2. Strengthened `test_a02_a05_secrets_cors_headers_and_docker` in `backend/tests/test_security_owasp_gdpr.py` to assert `"HIMAGIRI_DB_OWNER_URL" not in shared_env_block` in addition to `backend_block` and `worker_block`.
  3. Recreated `himagiri-backend-1` and `himagiri-worker-1`, verified `env` contains `HIMAGIRI_DATABASE_URL` only (`HIMAGIRI_DB_OWNER_URL` absent), and re-ran full backend `pytest -q` (`207 passed`).

---

## 2. OWASP Top 10 & Business-Logic Matrix

| Control | Implementation & Verification | Status | Evidence |
| :--- | :--- | :--- | :--- |
| **A01 Broken Access Control** | All `34` tenant-scoped tables in `TENANT_TABLES` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` for `himagiri_app`; 0 rows returned without tenant GUC (`test_a01_no_guc_zero_rows_and_cross_tenant_idor`). Cross-tenant IDOR blocked on addresses, cart, orders, tracking, product images, and `rfq_quotes`. Dual-role buyer/seller blocked from buying own listing (`422`) and blocked from posting seller `udharo-invoice` on own PO (`404`). Unpublished products/media return `404`; sellers cannot self-grant PAN KYC or `trust_seal`. | **Verified** | `test_schema_invariants.py`, `test_security_owasp_gdpr.py`, `test_market_ready_b2b.py` |
| **A02 Cryptographic Failures** | Passwords hashed with **Argon2id** (`$argon2id$`, `backend/app/modules/identity/passwords.py`); dummy constant-time verification when phone is unknown. Constant-time `hmac.compare_digest` on WhatsApp (SHA-256), Fonepay (SHA-512), and eSewa v2 (SHA-256 base64). `validate_startup_settings()` rejects empty/`change-me-*` placeholders when `env == "prod"`. | **Verified** | `test_market_ready_b2b.py`, `test_payment_adapters.py`, `test_security_owasp_gdpr.py` |
| **A03 Injection (SQLi, XSS, CSV Formula)** | All storefront `SECURITY DEFINER SET search_path = pg_catalog, public` functions use typed parameterized SQL with zero dynamic string interpolation. Search SQLi payloads (`' OR 1=1--`, `';DROP TABLE products;--`) return `200 []`. Tally/BUSY CSV exports sanitize `=`, `+`, `-`, `@`, `\t`, `\r` including after leading whitespace (`csv_safe(" =2+2") == "' =2+2"`). | **Verified** | `test_market_ready_b2b.py`, `test_security_owasp_gdpr.py` |
| **A04 Insecure Design / Business Logic** | Server-side slab pricing via `resolve_marketplace_slab_price()` (client-tampered cart/checkout prices ignored); MOQ checks; 7-quote hard cap per RFQ enforced in DB (`409` on 8th quote); single quote acceptance (`409` on double accept); self-quoting blocked (`403`); unit mismatch rejected (`422`); expired subscription sellers blocked (`403`). Zero self-custody/wallets and `0` journal entries generated on marketplace purchases. Currency stored exclusively as `BIGINT` paisa (`test_no_floating_point_columns`). | **Verified** | `test_schema_invariants.py`, `test_market_ready_b2b.py`, `test_security_owasp_gdpr.py` |
| **A05 Security Misconfiguration** | Prod startup rejects wildcard `"*"` CORS (`validate_startup_settings()`). Security middleware sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`. Backend runs non-root `uid=999(himagiri)`, frontend runs non-root `uid=1001(nextjs)`, and `HIMAGIRI_DB_OWNER_URL` is excluded from runtime containers. | **Verified** | `test_security_owasp_gdpr.py`, live container `id` & `env` inspection |
| **A06 Vulnerable & Outdated Components** | `bandit`: `0 High / 0 Medium / 5 Low`; `pip-audit` on frozen non-dev dependencies: `No known vulnerabilities found`; `npm audit --omit=dev`: `0 vulnerabilities`. | **Verified** | `bandit`, `pip-audit`, `npm audit` |
| **A07 Identification & Authentication Failures** | Brute-force password lockout triggers `429` (`auth_login_attempts`) and returns uniform `"invalid phone or password"` (`401`) to prevent account enumeration. OTP verification enforces attempt caps (`otp_max_verify_attempts`), per-phone rate limiting (`429`), and purpose-scoped single-use tokens. Password reset sets `password_changed_at` and invalidates prior bearer sessions immediately (`401`); `/auth/logout` revokes active tokens. Search endpoint rate-limited (`429` past `market_search_rpm`). | **Verified** | `test_market_ready_b2b.py`, `test_security_owasp_gdpr.py`, `market_ready.spec.ts` |
| **A08 Software & Data Integrity Failures** | Tampered/missing HMAC signatures on Fonepay, eSewa v2 (including `signed_field_names` downgrade protection), and WhatsApp webhooks return `403`; amount tampering returns `422`; replay returns idempotent result without duplicating records. Image uploads (`backend/app/modules/marketplace/media.py`) validate real JPEG/PNG/WebP magic bytes **plus** full Pillow `verify()` decode, `<= 5 MB` size cap (`413`), and max `5` images/product DB trigger. Financial mutations require `Idempotency-Key`. | **Verified** | `test_payment_adapters.py`, `test_marketplace_images.py`, `test_security_owasp_gdpr.py` |
| **A09 Security Logging & Monitoring Failures** | `audit_logs` records sensitive state transitions (`auth.signup`, `payment.verified.fonepay`, KYC/admin actions) with `SELECT, INSERT` grants only for `himagiri_app`, omitting passwords, hashes, OTP codes, and bearer tokens. Dev OTP logging is double-gated (`HIMAGIRI_ENV=dev` + `HIMAGIRI_DEV_LOG_OTP=true`). | **Verified** | `test_security_owasp_gdpr.py` |
| **A10 SSRF & Path Traversal** | Public media endpoints (`/market/media/{image_id}`, `/market/sellers/{slug}/logo`) accept typed integer IDs / sanitized slugs only and return `404`/`422` for `..%2f` traversal probes or unpublished items; no user-supplied URLs are fetched by the backend. | **Verified** | `test_security_owasp_gdpr.py`, `test_marketplace_images.py` |

---

## 3. Bandit Low Findings Review (5 Low / 0 Medium / 0 High)
1. `app/core/config.py:3` (`B105`): `DEV_OTP_SECRET = "dev-only-otp-secret-change-in-production"` — startup fails hard in `prod` if unchanged.
2. `app/core/config.py:111` (`B105`): Literal check `settings.whatsapp_app_secret == "dev-app-secret"` inside production startup validator rejecting dev defaults.
3. `app/modules/catalog_orders/csv_import.py:117` (`B101`): Internal `assert price is not None` guard directly after schema validation.
4. `app/modules/payments/esewa.py:16` (`B105`): Official eSewa UAT sandbox test key (`EPAYTEST`), strictly disabled (`503`) when `settings.env == "prod"`.
5. `app/modules/payments/fonepay.py:12` (`B105`): Dev/test sandbox secret, strictly disabled (`503`) when `settings.env == "prod"`.

---

## 4. GDPR & Nepal Privacy Act (2075) Compliance Summary
- **Data Minimization:** Public `/market/*` endpoints, WhatsApp `wa.me` inquiry URLs (`#HG-<code>`), and anonymized supplier RFQ feeds omit buyer phone numbers, PAN values, and contractor site lists.
- **Consent Control:** `/credit/file` enforces active non-revoked `bank_consents`; revoking consent immediately locks access (`403`).
- **Right of Access / Portability:** `GET /account/privacy/export` returns RLS-scoped tenant/user profile, saved addresses, RFQs, and inquiries, explicitly stripping `password_hash` and auth secrets.
- **Retention Boundary:** API export includes `retention_boundary_note` explaining statutory retention boundaries for immutable financial journals, tax records, and Electronic Commerce Act 2081 trade/POD trails.
