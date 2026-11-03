-- Run as the Postgres superuser BEFORE `manage.py migrate`. Idempotent.
-- The migrator is not a superuser and postgis is not a trusted extension, so it
-- cannot create it. (db/init/01-roles-schemas.sh already does this on a fresh
-- volume; use this file for a restored or pre-existing database.)
--   docker compose exec -T db psql -U postgres -d envdb -v ON_ERROR_STOP=1 -f - < db/bootstrap/extensions.sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;
