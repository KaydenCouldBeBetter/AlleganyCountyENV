#!/bin/bash
# Runs once, on first start of an empty data volume (docker-entrypoint-initdb.d).
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v migrator_pw="$ENVDB_MIGRATOR_PASSWORD" \
  -v web_pw="$ENVDB_WEB_PASSWORD" \
  -v import_pw="$ENVDB_IMPORT_PASSWORD" \
  -v readonly_pw="$ENVDB_READONLY_PASSWORD" \
  -v backup_pw="$ENVDB_BACKUP_PASSWORD" <<'SQL'

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Roles (design.md section B)
-- None is a superuser (NFR S5); only backup bypasses RLS (pg_dump must see every row).
CREATE ROLE envdb_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_migrator LOGIN PASSWORD :'migrator_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS IN ROLE envdb_owner;
CREATE ROLE envdb_web      LOGIN PASSWORD :'web_pw'      NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_import   LOGIN PASSWORD :'import_pw'   NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_readonly LOGIN PASSWORD :'readonly_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_backup   LOGIN PASSWORD :'backup_pw'   NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS;
-- Owns the SECURITY DEFINER functions (RLS helpers, audit trigger). NOLOGIN, NOBYPASSRLS: it only sees
-- what narrow policies give it. The owner may switch to it (to hand over function ownership) but
-- does not inherit its policies (D41). Same statements as db/bootstrap/definer-role.sql.
CREATE ROLE envdb_definer  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT envdb_definer TO envdb_owner WITH INHERIT FALSE, SET TRUE;

-- Schemas
ALTER SCHEMA public OWNER TO envdb_owner;
CREATE SCHEMA analysis AUTHORIZATION envdb_owner;
CREATE SCHEMA audit    AUTHORIZATION envdb_owner;

-- Lock down the database, then grant back what each role needs
REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"DBNAME" TO envdb_owner, envdb_web, envdb_import, envdb_readonly, envdb_backup;
GRANT CREATE  ON DATABASE :"DBNAME" TO envdb_migrator;

-- public no longer reachable by everyone; PostGIS lives here, so only named roles get in
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public, audit TO envdb_definer;
GRANT USAGE ON SCHEMA public, analysis TO envdb_web, envdb_import, envdb_readonly, envdb_backup;
-- web reads the audit log (Admin only, enforced by RLS); writes happen through trigger functions only
GRANT USAGE ON SCHEMA audit TO envdb_web, envdb_backup;

-- Functions are not callable by PUBLIC; migrations grant EXECUTE explicitly (RLS helpers,
-- analysis functions). Analysis functions are open to the roles that read analysis.
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_owner IN SCHEMA analysis
  GRANT EXECUTE ON FUNCTIONS TO envdb_web, envdb_readonly, envdb_backup;

-- Anything the owner creates later is reachable by the right roles; table-level
-- grants and RLS policies belong in the versioned migrations.
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_owner IN SCHEMA analysis
  GRANT SELECT ON TABLES TO envdb_web, envdb_readonly, envdb_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_owner IN SCHEMA public
  GRANT SELECT ON TABLES TO envdb_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_owner IN SCHEMA audit
  GRANT SELECT ON TABLES TO envdb_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_owner
  GRANT SELECT ON SEQUENCES TO envdb_backup;

-- Same defaults for objects the migrator creates directly (it inherits owner's
-- privileges but does not own what it creates unless it runs SET ROLE envdb_owner).
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_migrator IN SCHEMA analysis
  GRANT EXECUTE ON FUNCTIONS TO envdb_web, envdb_readonly, envdb_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_migrator IN SCHEMA analysis
  GRANT SELECT ON TABLES TO envdb_web, envdb_readonly, envdb_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_migrator IN SCHEMA public
  GRANT SELECT ON TABLES TO envdb_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_migrator IN SCHEMA audit
  GRANT SELECT ON TABLES TO envdb_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE envdb_migrator
  GRANT SELECT ON SEQUENCES TO envdb_backup;
SQL
