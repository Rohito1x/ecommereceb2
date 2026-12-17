#!/usr/bin/env bash
# Timestamped, gzip-compressed logical backup of the production Postgres DB.
#
#   scripts/backup_pg.sh                 # reads .env.prod, writes ./backups/
#   BACKUP_DIR=/mnt/backup scripts/backup_pg.sh
#
# Postgres is internal-only (no host port), so the dump runs through
# `docker compose exec` in the running postgres container. Restore with:
#   gunzip -c backups/himagiri_<stamp>.sql.gz | \
#     docker compose -f docker-compose.prod.yml exec -T postgres \
#     psql -U <user> -d <db>
set -euo pipefail

cd "$(dirname "$0")/.."

ENV_FILE="${ENV_FILE:-.env.prod}"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
: "${POSTGRES_USER:?set POSTGRES_USER (or provide $ENV_FILE)}"
: "${POSTGRES_DB:?set POSTGRES_DB (or provide $ENV_FILE)}"

BACKUP_DIR="${BACKUP_DIR:-backups}"
mkdir -p "$BACKUP_DIR"
out="$BACKUP_DIR/himagiri_$(date -u +%Y%m%dT%H%M%SZ).sql.gz"

docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --clean --if-exists \
  | gzip -9 > "$out"

echo "backup written: $out ($(du -h "$out" | cut -f1))"
