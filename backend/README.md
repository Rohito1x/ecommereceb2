# Himagiri backend

Phase 1 modular monolith: FastAPI + SQLAlchemy 2 (sync) + Alembic + PostgreSQL 16.
The app always connects as the **non-superuser** role `himagiri_app` so RLS is in
effect; migrations run as the owner role.

## Local development

PostgreSQL 16 runs in the existing docker container `nepal_b2b_db`
(127.0.0.1:5432, owner role `b2b_user`). The legacy `himagiri` database in it
belongs to earlier work — do not run migrations against it. All defaults
(`config.py`, `alembic.ini`) point at `himagiri_dev`, so neither the app nor
Alembic can touch the legacy DB by accident. Create a fresh dev DB:

```bash
docker exec nepal_b2b_db psql -U b2b_user -d postgres \
  -c "CREATE DATABASE himagiri_dev"
```

Then:

```bash
cd backend
uv sync
export HIMAGIRI_DB_OWNER_URL=postgresql+psycopg://b2b_user:user@127.0.0.1:5432/himagiri_dev
export HIMAGIRI_DATABASE_URL=postgresql+psycopg://himagiri_app:himagiri_app@127.0.0.1:5432/himagiri_dev
uv run alembic upgrade head          # also grants privileges to himagiri_app
uv run uvicorn app.main:app --reload
```

The platform admin is seeded by the migration (phone `9800000001`). OTP codes are
never logged, returned by the API, or stored in plain text — `otp_codes` keeps
only HMAC-keyed hashes (set `HIMAGIRI_OTP_SECRET` outside dev).

For local login/demo the code can be printed to the backend console (and only
there) with the double-gated dev switch:

```bash
HIMAGIRI_DEV_LOG_OTP=true uv run uvicorn app.main:app --reload
```

It only takes effect when `HIMAGIRI_ENV=dev` (the default); the code never
appears in an HTTP response. In dev the delivery stub sends nothing; live SMS
uses Sparrow (`HIMAGIRI_OTP_PROVIDER=sparrow` +
`HIMAGIRI_SPARROW_SMS_TOKEN`/`HIMAGIRI_SPARROW_SMS_FROM`) and WhatsApp delivery
uses `HIMAGIRI_OTP_PROVIDER=whatsapp` + the Cloud API credentials below.
`HIMAGIRI_ENV=prod` with the dev default `HIMAGIRI_OTP_SECRET` refuses to
start. Seed a clickable Birgunj–Kathmandu demo (idempotent — safe to re-run;
refuses prod and the legacy `himagiri` DB):

```bash
uv run python scripts/seed_demo.py
```

It prints the login phones (admin `9800000001`, supplier `9801000001`,
wholesalers `9802000001`/`9802000002`, carrier `9803000001`) and the demo steps.

Operational endpoints: `GET /health` (liveness + `SELECT 1` against Postgres),
`POST /auth/logout` (revokes the presented bearer token immediately).
WhatsApp outbound needs `HIMAGIRI_WHATSAPP_ACCESS_TOKEN` and
`HIMAGIRI_WHATSAPP_PHONE_NUMBER_ID`; without them the dev stub logs to stdout.

## SaaS plans & pilot caps

Suppliers start on the free 90-day **pilot** (500 SKUs / 3 users). Paid plans:
`starter` NPR 2,500/mo (500 SKUs / 3 users), `growth` NPR 5,000/mo (2,000 / 10),
`multi_branch` NPR 9,000/mo (unlimited / 25). Wholesalers are free forever. An
expired subscription drops the supplier into **read-only grace mode** — reads
and Tally export keep working; catalog import and new/confirmed orders are
blocked until an admin assigns a plan and records the Fonepay/ConnectIPS
payment (`Idempotency-Key` + unique `bank_ref`).

## Tests

The suite creates and migrates a fresh `himagiri_test` database, then runs the
whole API as `himagiri_app` — every request exercises RLS:

```bash
cd backend
uv run pytest
```

Lint:

```bash
cd backend
uv run ruff check .
```

CI (`.github/workflows/ci.yml`) runs the same three commands — `uv sync`,
`ruff check .`, `pytest -q` — against a PostgreSQL 16 service container.

Override the owner DSN if your local cluster differs:
`HIMAGIRI_TEST_OWNER=postgresql+psycopg://owner:pw@127.0.0.1:5432`.

## Layout

- `app/core/` — config, db session + tenant GUC, money (paisa), utc time,
  BS↔AD lookup, Devanagari ingress normalization, idempotency
- `app/modules/identity/` — Module 1: tenants, OTP login, PAN/VAT KYC,
  E-Commerce Act 2081 seller contract, dealer tiers
- `app/modules/catalog_orders/` — Module 2: Tally/BUSY CSV import (dry-run +
  commit, upsert), products + SKU unit conversions (kg/coil/bundle/piece/foot),
  dealer-tier price cards, orders (exact rational qty, paisa totals,
  `draft → confirmed/cancelled`), outbox events
- `app/modules/pooling/` — Module 3: zones + weekly cutoffs (NPT→UTC, BS
  display), consignments, LTL pooling caps, prepaid freight gate, dispatch
  state machine with insurance + VCTS guards
- `app/modules/compliance/` — Module 4: deterministic bilty PDFs, DRI VCTS
  manifest (JSON/CSV), immutable documents + hash chain (local write-once FS
  or S3 via `HIMAGIRI_STORAGE_BACKEND`), POD Photo+OTP verification,
  check-post pings
- `app/modules/ledger/` — Module 5: double-entry journals (BIGINT paisa,
  zero-sum by deferred trigger, INSERT-only), udharo + aging, receipts with
  partial allocation, Tally/BUSY CSV export (optional `from_date`/`to_date`),
  48h carrier settlement instructions + human bank confirmation (NRB load-21
  gate), contractor site ledgers (wholesaler-only), bank credit packager
  (consented, factual)
- `app/modules/subscriptions/` — SaaS plans, 90-day pilot, SKU/user caps,
  read-only grace mode, admin plan assignment + renewal payment records (RLS:
  own row or platform admin)
- `app/worker.py` — Postgres-only outbox worker (`python -m app.worker`)
- `migrations/` — Alembic (0001: schema, RLS policies, grants, BS calendar seed;
  0008: tenant subscriptions + payments)
- `scripts/gen_bs_seed.py` — regenerates the bs_ad_months data block
- `scripts/seed_demo.py` — idempotent Birgunj–Kathmandu demo seed (dev only)

Milestones and invariants: see `../AGENTS.md` and `../history/phase1-implementation-plan.md`.
