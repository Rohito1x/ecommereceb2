# Himagiri

B2B trade corridor, shared-cargo LTL logistics and credit-data operating
system for Nepal's Birgunj–Kathmandu corridor.

- `backend/` — FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16 (modular
  monolith, RLS enforced as the non-superuser `himagiri_app` role)
- `frontend/` — Next.js App Router PWA (TypeScript, Tailwind)
- `history/` — implementation plan and milestone log

Local development lives in `backend/README.md` and `frontend/README.md`.

## Production deployment (Docker Compose + Caddy)

`docker-compose.prod.yml` runs the full stack:

| service | role |
| --- | --- |
| `caddy` | public edge, automatic HTTPS; `/` → frontend, `/api/*` → backend |
| `frontend` | Next.js standalone production server (non-root) |
| `backend` | FastAPI (`GET /health` healthcheck, non-root) |
| `worker` | `python -m app.worker` outbox worker |
| `migrate` | one-shot `alembic upgrade head` (owner role), then exits |
| `postgres` | PostgreSQL 16, internal network only (no host port) |
| `minio` | S3-compatible immutable document storage, internal only |
| `minio-init` | one-shot bucket + least-privilege app user creation |

### 1. Prerequisites

- Docker Engine with the Compose plugin
- A DNS record (A/AAAA) for your domain pointing at the host
- Ports 80 and 443 reachable from the internet (Caddy issues the certificate)

### 2. Configure

```bash
cp .env.prod.example .env.prod
```

Edit `.env.prod` and replace every placeholder. Generate secrets, e.g.:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # OTP secret
python3 -c "import secrets; print(secrets.token_urlsafe(24))"   # passwords
```

Keep `.env.prod` out of git (already ignored). `HIMAGIRI_ENV=prod` with the
dev-default OTP secret makes the backend refuse to start on purpose.

### 3. Bring it up

Validate the rendered configuration first (fails fast on a missing secret):

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml config -q
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
```

First boot: Postgres initializes and creates the `himagiri_app` role, MinIO
gets its bucket, `migrate` applies all migrations, then `backend`/`worker`
start. Check:

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
curl -fsS https://<your-domain>/api/health   # {"status":"ok","db":"ok"}
```

Open `https://<your-domain>/` and sign in with OTP (the platform admin phone
is seeded by the migration: `9800000001`). The admin console is at `/admin`.

### 4. Backups

```bash
scripts/backup_pg.sh
```

Writes `backups/himagiri_<UTC timestamp>.sql.gz` via `pg_dump` inside the
Postgres container. Schedule it with cron, e.g. nightly at 02:15:

```
15 2 * * * cd /srv/himagiri && BACKUP_DIR=/srv/backups scripts/backup_pg.sh >> /var/log/himagiri-backup.log 2>&1
```

Restore:

```bash
gunzip -c backups/himagiri_<stamp>.sql.gz | \
  docker compose -f docker-compose.prod.yml exec -T postgres \
  psql -U himagiri -d himagiri
```

### 5. Upgrades

```bash
git pull
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
```

The `migrate` one-shot runs the new migrations before the backend restarts.

### Operational notes

- Postgres and MinIO publish no host ports; they are reachable only on the
  internal Compose network. For the MinIO console, use an SSH tunnel to
  `minio:9001`.
- The `himagiri_app` role is created by the Postgres init script on the first
  boot of an empty `pgdata` volume. On an existing volume (or an imported
  database), create it once by hand:
  `docker compose ... exec postgres psql -U himagiri -c "CREATE ROLE himagiri_app LOGIN PASSWORD '<HIMAGIRI_APP_PASSWORD>'"`.
- `/api/*` is stripped by Caddy before reaching FastAPI, so the backend keeps
  its plain paths (`/auth/...`, `/catalog/...`).
- Health: `GET /api/health` (Caddy) or `GET /health` (inside the network).
- Never commit `.env.prod`, `backups/`, or real credentials.
