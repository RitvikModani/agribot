#!/usr/bin/env bash
# Apply every migration, in order, to a throwaway local Postgres, then run the checks in checks.sql.
# Needs Postgres 15+ installed locally (initdb, pg_ctl, psql). Touches nothing outside its own temp folder.
#   bash supabase/tests/migrations/run.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MIGRATIONS="$HERE/../../migrations"
PGBIN="${PGBIN:-$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)}"
WORK="$(mktemp -d)"
RUNAS=()
if [ "$(id -u)" = 0 ]; then chown postgres "$WORK"; RUNAS=(runuser -u postgres --); fi
cleanup() {
  "${RUNAS[@]}" "$PGBIN/pg_ctl" -D "$WORK/data" -m immediate stop >/dev/null 2>&1 || true
  case "$WORK" in /tmp/tmp.*) rm -r -f -- "$WORK" ;; esac
}
trap cleanup EXIT
"${RUNAS[@]}" "$PGBIN/initdb" -D "$WORK/data" -A trust -U postgres >/dev/null
"${RUNAS[@]}" "$PGBIN/pg_ctl" -D "$WORK/data" -o "-k $WORK -c listen_addresses='' -c wal_level=logical" -l "$WORK/log" -w start >/dev/null
PSQL=("${RUNAS[@]}" "$PGBIN/psql" -h "$WORK" -U postgres -d postgres -v ON_ERROR_STOP=1 -q -X)
"${PSQL[@]}" -f "$HERE/supabase_stub.sql"
for f in "$MIGRATIONS"/*.sql; do
  echo "apply $(basename "$f")"
  "${PSQL[@]}" -f "$f"
done
# The last three must be safe to paste twice: people run them by hand in the SQL editor.
for f in "$MIGRATIONS"/0007_multicrop.sql "$MIGRATIONS"/0008_safety_gate.sql "$MIGRATIONS"/0009_india_crops.sql; do
  echo "apply $(basename "$f") again"
  "${PSQL[@]}" -f "$f"
done
"${PSQL[@]}" -f "$HERE/checks.sql"
echo "all migration checks passed"
