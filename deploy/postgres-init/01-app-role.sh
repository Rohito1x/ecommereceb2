#!/usr/bin/env bash
# Runs once on first Postgres init (empty data volume): create the
# non-superuser runtime role the API/worker connect as, so Row-Level Security
# is always enforced (AGENTS.md §3.4). The owner role runs migrations.
set -euo pipefail

: "${HIMAGIRI_APP_PASSWORD:?HIMAGIRI_APP_PASSWORD must be set on the postgres service}"

if ! psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT 1 FROM pg_roles WHERE rolname = 'himagiri_app'" | grep -q 1; then
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -v app_pw="$HIMAGIRI_APP_PASSWORD" <<'EOSQL'
CREATE ROLE himagiri_app LOGIN PASSWORD :'app_pw';
EOSQL
fi

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "GRANT CONNECT ON DATABASE \"$POSTGRES_DB\" TO himagiri_app"
