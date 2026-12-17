# Himagiri — Completion & Morning Review Report

## 1. Summary of Completed Work
Himagiri is built and verified end-to-end as a **Nepal B2B Hardware & Electricals Wholesale Marketplace + LTL Corridor Trade Desk** (`0010_market_ready_b2b (head)`), featuring:
- **PostgreSQL 16 + Non-Superuser FORCE RLS Backend (`backend/`):**
  - Migrations `0009_marketplace_core.py` and `0010_market_ready_b2b.py` on top of `0008_subscriptions` (`alembic downgrade 0008_subscriptions && alembic upgrade head` verified).
  - Public storefront queries via parameterized `SECURITY DEFINER SET search_path = pg_catalog, public` functions (unpublished stock/media return `404`; slab pricing stays locked until 9-digit PAN KYC verification).
  - Complete B2B authentication: phone-OTP + Argon2id password signup (`/auth/signup`), brute-force locked password login (`/auth/login/password`), forgot/reset password (`/auth/password/forgot`, `/auth/password/reset` revoking prior sessions), and GDPR/Privacy Act export (`/account/privacy/export`).
  - Persistent multi-supplier bulk cart (`/market/cart*`), server-side MOQ slab resolution & multi-order checkout (`/market/cart/checkout`), saved addresses (`/market/addresses*`), multi-facet search/filters (`/market/products`, `/market/filters`, `/market/suggest`), 6-stage LTL/VCTS order tracking (`/market/orders/{id}/tracking`), buyer/seller dashboard (`/market/dashboard`), RFQs with DB-enforced 7-quote limit (`/market/rfq*`), WhatsApp `#HG-<code>` inquiries (`/market/whatsapp-inquiries`, `/webhooks/whatsapp`), and Fonepay (HMAC-SHA512) + eSewa v2 (HMAC-SHA256) payment verification adapters (`backend/app/modules/payments/{fonepay.py,esewa.py}`).
  - Validated product image & seller logo uploads (`<= 5 MB`, real magic bytes + Pillow decode, max `5` images/product, streamed cleanly from MinIO via `/market/media/{id}`).
- **Alibaba-Inspired Professional B2B UI (`frontend/`):**
  - Rebuilt storefront & B2B customer flows (`/`, `/categories/[slug]`, `/search`, `/products/[slug]`, `/sellers/[slug]`, `/login`, `/signup`, `/forgot-password`, `/dashboard`, `/cart`, `/orders/[id]/track`, `/rfq`, `/rfq/[id]`, `/seller/listings`, `/seller/inquiries`, `/seller/subscription`) preserving existing supplier/wholesaler/admin corridor console views (`/catalogue`, `/orders`, `/loads`, `/udharo`, `/admin`).
  - Bilingual English / **नेपाली** toggle (`Noto_Sans_Devanagari`), `BigInt` paisa arithmetic (`tabular-nums`), TrustSEAL Verified badges, and `Buy on WhatsApp` CTAs.
- **Seeded Realistic Nepal B2B Catalog (`backend/scripts/seed_marketplace.py`):**
  - Seeded **18 products** across **5 trade hubs** (`Birgunj`, `Kathmandu`, `Pokhara`, `Butwal`, `Biratnagar`), **6 categories**, **6 Dashain/Tihar Festival Super Deals**, **3 MOQ slabs per product**, and generated MinIO-hosted product images & seller logos (`storage=s3`).

---

## 2. Verification Results (Post-Final-Edit)
- **Backend (`pytest`, `ruff`, `bandit`, `pip-audit`):**
  - `ruff check --ignore EXE002 .`: **All checks passed!**
  - `pytest -q` (against real PostgreSQL 16 as non-superuser `himagiri_app`): **207 passed**, `0` failed, `0` skipped (`175.34s`).
  - `bandit -r app -c pyproject.toml`: `8,555` lines scanned -> **0 High**, **0 Medium**, **5 Low** (dev/sandbox literals & validated guard).
  - `pip-audit` on frozen non-dev dependencies: **No known vulnerabilities found**.
- **Frontend (`typecheck`, `lint`, `vitest`, `build`, `npm audit`):**
  - `npm run typecheck`: **Passed** (`next typegen && tsc --noEmit`).
  - `npm run lint`: **Passed** (`0` errors, `0` warnings).
  - `npm test` (`vitest run src`): **2 test files, 18 passed**.
  - `npm run build`: **Passed** (`26/26` App Router routes).
  - `npm audit --omit=dev`: **0 vulnerabilities**.
- **Playwright E2E + `axe-core` against Live Docker Stack (`http://localhost:8080`):**
  - `7 passed (14.8s)` (`corridor.spec.ts` 4 flows + `market_ready.spec.ts` 3 flows, including desktop `1280x800`, mobile `360x800` PDP & populated `/cart` zero horizontal overflow, and `0` critical `axe-core` violations).
  - *Note on E2E setup:* `corridor.spec.ts` falls back to Docker `himagiri-backend-1` dev logs when no `dev_otp.log` file exists and scopes Flow B `/catalogue` selection inside `<main>` (because `<header>` now includes global category search); dev OTP fixture rows were cleared prior to the final 7/7 run after earlier repeated runs hit the active 5-OTP rate limit cleanly.
- **Security Audit:** See [security-owasp-gdpr-audit.md](file:///C:/Users/Rohit/Videos/himagiri-master/himagiri-master/history/security-owasp-gdpr-audit.md) (**PASS** — including live remediation of `HIMAGIRI_DB_OWNER_URL` in runtime Docker containers).

---

## 3. Live Local Stack & Test Accounts (`http://localhost:8080`)
Live Docker Compose stack running: `himagiri-caddy-1` (`:8080`), `himagiri-frontend-1`, `himagiri-backend-1` (healthy), `himagiri-worker-1`, `himagiri-postgres-1` (healthy), `himagiri-minio-1`.

- **Verified Buyer (Password or OTP):** `9802000099` / `Himagiri#2082` (*Patan Hardware & Builders Supply*)
- **Anchor Corridor Supplier (Password or OTP):** `9801000001` / `Himagiri#2082` (*Himalayan Hardware & Electricals*)
- **TrustSEAL Marketplace Sellers (Password or OTP):**
  - `9801100001` / `Himagiri#2082` (*Narayani Cables*, Birgunj)
  - `9801100002` / `Himagiri#2082` (*Annapurna Pipes*, Pokhara)
  - `9801100003` / `Himagiri#2082` (*Lumbini Steel*, Butwal)
- **Corridor Buyers & Admin (OTP Login — read dev OTP from backend logs):**
  - Buyer Gold Tier: `9802000001`
  - Buyer Standard Tier: `9802000002`
  - Platform Admin: `9800000001`
  - Command to read dev OTP: `docker logs --tail 25 himagiri-backend-1`

---

## 4. Production `.env.prod` Keys Remaining for External Gateways
Copy `.env.prod.example` to `.env.prod` (never commit real secrets) and populate strong secrets plus gateway credentials before going live:

- **SMS OTP (`Sparrow`):** `HIMAGIRI_OTP_PROVIDER=sparrow`, `HIMAGIRI_SPARROW_SMS_TOKEN`, `HIMAGIRI_SPARROW_SMS_FROM`
- **WhatsApp Cloud API:** `HIMAGIRI_WHATSAPP_VERIFY_TOKEN`, `HIMAGIRI_WHATSAPP_APP_SECRET`, `HIMAGIRI_WHATSAPP_PHONE_NUMBER_ID`, `HIMAGIRI_WHATSAPP_ACCESS_TOKEN`
- **Fonepay (HMAC-SHA512):** `HIMAGIRI_FONEPAY_MERCHANT_CODE`, `HIMAGIRI_FONEPAY_SECRET_KEY`
- **eSewa v2 (HMAC-SHA256):** `HIMAGIRI_ESEWA_PRODUCT_CODE`, `HIMAGIRI_ESEWA_SECRET_KEY`

---

## 5. Free Production Deployment Options (`$0/month`)
Because Himagiri uses **Next.js 16 + FastAPI + Worker (`app.worker`) + PostgreSQL 16 (with `ENABLE` + `FORCE RLS` & custom roles) + S3/MinIO**, choose one of these two free paths:

1. **Best Overall `$0/month` Always-Free VM (Runs Full `docker-compose.prod.yml` With Zero Sleep & Zero Code Changes):**
   - **Oracle Cloud Infrastructure (OCI) Always Free Tier:** Up to **2 Ampere ARM OCPUs, 12 GB RAM, 200 GB storage, 10 TB egress/month** free forever. Point a domain + deploy `docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build` (includes `caddy` auto-HTTPS, `frontend`, `backend`, `worker`, `postgres`, `minio`). *(Note: Oracle requires card verification and ARM capacity varies by region; keep light traffic/healthchecks active so idle instances aren't reclaimed.)*
   - **GCP Always Free `e2-micro` (`us-central1`/`us-east1`/`us-west1`):** Free forever (`1 GB RAM`, `30 GB` disk), viable if you offload Postgres to **Neon** and object storage to **Cloudflare R2** instead of running local Postgres+MinIO containers in `1 GB` RAM.
2. **Zero-VPS PaaS Free Stack (`$0/month`, Managed Services):**
   - **Database:** **Neon Free** (`1 GB` storage/project, PostgreSQL 16 with custom `himagiri_app` role + FORCE RLS support, persistent unlike Render's 30-day expiring free Postgres).
   - **Object Storage:** **Cloudflare R2 Free** (`10 GB` storage, `$0` egress fees) via `HIMAGIRI_STORAGE_BACKEND=s3` + `HIMAGIRI_S3_ENDPOINT`.
   - **Frontend (`frontend/`):** **Cloudflare Pages / Workers Free** or **Vercel Hobby** (`NEXT_PUBLIC_API_URL=https://<your-backend>/api`).
   - **Backend (`backend/` Docker):** **Koyeb Free** (`512 MB` RAM, sleeps after ~1h idle, requires card check) or **Render Free Web Service** (no card, sleeps after 15m idle -> ~50s cold start). *(Note: free PaaS tiers don't run a separate 24/7 `worker` container for free — deploy OCI Always Free if you need uninterrupted background `worker` ticks + instant response times.)*
