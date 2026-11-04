#!/bin/bash
# Runs once, on first start of an empty data volume (docker-entrypoint-initdb.d).
#
# 1. Creates the cluster-wide roles (sql/roles.sql).
# 2. Sets up the working database $POSTGRES_DB (sql/database.sql).
# 3. Creates ${POSTGRES_DB}_test and sets it up the same way, so `manage.py test` never touches
#    real data. For a volume that already exists, run db/bootstrap/test-database.sh instead.
set -euo pipefail

SQL_DIR=/docker-entrypoint-initdb.d/sql
TEST_DB="${POSTGRES_DB}_test"

run_psql() {  # run_psql <database> [psql options...]
  local db=$1; shift
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" "$@"
}

run_psql "$POSTGRES_DB" \
  -v migrator_pw="$ENVDB_MIGRATOR_PASSWORD" \
  -v web_pw="$ENVDB_WEB_PASSWORD" \
  -v import_pw="$ENVDB_IMPORT_PASSWORD" \
  -v readonly_pw="$ENVDB_READONLY_PASSWORD" \
  -v backup_pw="$ENVDB_BACKUP_PASSWORD" \
  -f "$SQL_DIR/roles.sql"

run_psql "$POSTGRES_DB" -f "$SQL_DIR/database.sql"

run_psql "$POSTGRES_DB" -v testdb="$TEST_DB" <<'SQL'
SELECT format('CREATE DATABASE %I', :'testdb') \gexec
SQL
run_psql "$TEST_DB" -f "$SQL_DIR/database.sql"
