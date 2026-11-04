-- Per-database setup: extensions, schemas, grants, default privileges. Run once for each database
-- (the working database and the test database) AFTER roles.sql, connected to that database:
--   psql -d <database> -v ON_ERROR_STOP=1 -f database.sql
-- Re-runnable: everything below is idempotent. Uses the built-in psql variable DBNAME.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Schemas
ALTER SCHEMA public OWNER TO envdb_owner;
CREATE SCHEMA IF NOT EXISTS analysis AUTHORIZATION envdb_owner;
CREATE SCHEMA IF NOT EXISTS audit    AUTHORIZATION envdb_owner;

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
