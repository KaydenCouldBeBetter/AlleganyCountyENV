-- Run as the Postgres superuser BEFORE `manage.py migrate`. Idempotent.
-- db/init/01-roles-schemas.sh does the same on a fresh volume; use this file for an existing one.
--   docker compose exec -T db psql -U postgres -d envdb -v ON_ERROR_STOP=1 -f - < db/bootstrap/definer-role.sql
--
-- envdb_definer owns the SECURITY DEFINER functions (RLS helpers, audit trigger). It is NOLOGIN and
-- does NOT bypass RLS: it sees only what narrow policies grant it, on the few tables the helpers read.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'envdb_definer') THEN
    CREATE ROLE envdb_definer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
END $$;
GRANT USAGE ON SCHEMA public, audit TO envdb_definer;
-- Lets migrations ALTER FUNCTION ... OWNER TO envdb_definer. INHERIT FALSE: the owner must not
-- pick up the definer's policies (D41: the owner sees nothing).
GRANT envdb_definer TO envdb_owner WITH INHERIT FALSE, SET TRUE;
