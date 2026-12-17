# Himagiri PWA (frontend)

Mobile-first Next.js App Router PWA for the Himagiri corridor console:
supplier and wholesaler sign-in, catalogue, orders, LTL loads, POD and udharo.
Money is rendered from BIGINT paisa through `src/lib/money.ts` (BigInt/string
math only) and the `<Money>` component (`tabular-nums`).

## Run

```bash
cd frontend
npm install            # package manager is npm (package-lock.json)
export NEXT_PUBLIC_API_URL=http://localhost:8000   # default
npm run dev            # http://localhost:3000
```

The backend must be running for anything beyond the static shell:
`cd ../backend && uv run uvicorn app.main:app --reload`.

## Checks

```bash
npm run typecheck   # next typegen && tsc --noEmit
npm run lint
npm test            # vitest (money + phone invariants)
npm run build
```

## E2E (Playwright)

Headless browser flows for supplier, wholesaler, platform admin and the
unregistered-phone rejection. They need the full local stack:

```bash
# 1. seed the demo corridor (also resets the demo OTP rate-limit rows)
cd ../backend && uv run python scripts/seed_demo.py

# 2. backend with the dev OTP log file (never exposed over HTTP)
HIMAGIRI_ENV=dev HIMAGIRI_DEV_LOG_OTP=true \
  HIMAGIRI_DEV_OTP_LOG_FILE=var/dev_otp.log \
  uv run uvicorn app.main:app --port 8000

# 3. frontend (another terminal)
npm run dev

# 4. run the suite
npm run test:e2e
```

The spec reads OTPs from `backend/var/dev_otp.log` (override with
`E2E_OTP_LOG`) and the API from `E2E_API_URL` (default `http://localhost:8000`).
Re-run the seed after ~5 logins per phone to reset the hourly OTP budget.


## Pages

| route | role | purpose |
|---|---|---|
| `/login` | both | phone-OTP login |
| `/` | both | role-aware dashboard (supplier console / wholesaler view) |
| `/catalogue` | both | supplier Tally/BUSY CSV import; wholesaler tier catalogue + order |
| `/orders` | both | order list, supplier confirm, WhatsApp photo drafts (human review) |
| `/order/[token]` | both | order detail + confirm/cancel |
| `/loads` | supplier | consignments, freight/VCTS gates, load assembly, seal/depart, check-posts |
| `/pod/[token]` | supplier | POD photo upload + delivery OTP verification |
| `/udharo` | both | aging + settlements + export (supplier); ledger, site ledgers, bank consents (wholesaler) |
| `/admin` | platform_admin | create tenants, verify PAN/VAT KYC, manage supplier subscriptions + renewal payments |

Auth is a bearer token in `localStorage` for Phase A; **Sign out** revokes it
server-side (`POST /auth/logout`) before clearing the local session.
`public/manifest.json` makes the app installable; a service worker is deferred.
