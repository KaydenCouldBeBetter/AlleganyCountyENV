#!/bin/bash
# Creates the test database (${POSTGRES_DB}_test) on a volume that already exists. A fresh volume
# gets it from db/init/01-roles-schemas.sh. Safe to run again.
#   bash db/bootstrap/test-database.sh
# For a second checkout's own test database (its name must end in _test; put the same line in that checkout's .env):
#   POSTGRES_TEST_DB=envdb_other_test bash db/bootstrap/test-database.sh
# The tables are created by the test runner, which migrates it on every `manage.py test`.
set -euo pipefail
cd "$(dirname "$0")/../.."

# Read two values from .env without executing the file.
env_value() { grep -E "^$1=" .env | head -n1 | cut -d= -f2-; }
POSTGRES_DB=$(env_value POSTGRES_DB)
POSTGRES_USER=$(env_value POSTGRES_USER)
TEST_DB="${POSTGRES_TEST_DB:-$(env_value POSTGRES_TEST_DB || true)}"
TEST_DB="${TEST_DB:-${POSTGRES_DB}_test}"
if [[ "$TEST_DB" != *_test ]]; then
  echo "Refusing: the test database name must end in _test, not '$TEST_DB'." >&2
  exit 1
fi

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
