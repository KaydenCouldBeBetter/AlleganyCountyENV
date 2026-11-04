#!/bin/bash
# Creates the test database (${POSTGRES_DB}_test) on a volume that already exists. A fresh volume
# gets it from db/init/01-roles-schemas.sh. Safe to run again.
#   bash db/bootstrap/test-database.sh
# The tables are created by the test runner, which migrates it on every `manage.py test`.
set -euo pipefail
cd "$(dirname "$0")/../.."

# Read two values from .env without executing the file.
env_value() { grep -E "^$1=" .env | head -n1 | cut -d= -f2-; }
POSTGRES_DB=$(env_value POSTGRES_DB)
POSTGRES_USER=$(env_value POSTGRES_USER)
TEST_DB="${POSTGRES_DB}_test"

run_psql() {  # run_psql <database> [psql options...]
  local db=$1; shift
  docker compose exec -T db psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$db" "$@"
}

run_psql "$POSTGRES_DB" -v testdb="$TEST_DB" <<'SQL'
SELECT format('CREATE DATABASE %I', :'testdb')
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'testdb') \gexec
SQL
run_psql "$TEST_DB" -f - < db/init/sql/database.sql

echo "Test database $TEST_DB is ready."
