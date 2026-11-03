-- Run after first start:
--   docker compose exec -T db psql -U postgres -d envdb -v ON_ERROR_STOP=1 -f - < db/tests/verify-roles.sql
-- Raises an exception on the first failed check.
DO $$
DECLARE r text;
BEGIN
  -- no superusers among envdb roles; only backup bypasses RLS; owner can't log in
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname LIKE 'envdb\_%' AND (rolsuper OR rolcreaterole OR rolcreatedb)) THEN
    RAISE EXCEPTION 'an envdb role has superuser/createrole/createdb';
  END IF;
  IF (SELECT array_agg(rolname::text ORDER BY rolname) FROM pg_roles WHERE rolname LIKE 'envdb\_%' AND rolbypassrls) <> ARRAY['envdb_backup'] THEN
    RAISE EXCEPTION 'BYPASSRLS must be envdb_backup only';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'envdb_definer' AND (rolcanlogin OR rolbypassrls OR rolsuper)) THEN
    RAISE EXCEPTION 'envdb_definer must be NOLOGIN, NOBYPASSRLS, not superuser';
  END IF;
  IF pg_has_role('envdb_owner', 'envdb_definer', 'USAGE') OR NOT pg_has_role('envdb_owner', 'envdb_definer', 'MEMBER') THEN
    RAISE EXCEPTION 'owner must be a non-inheriting member of envdb_definer (D41)';
  END IF;
  IF (SELECT rolcanlogin FROM pg_roles WHERE rolname = 'envdb_owner') THEN
    RAISE EXCEPTION 'envdb_owner must be NOLOGIN';
  END IF;
  IF NOT pg_has_role('envdb_migrator', 'envdb_owner', 'USAGE') THEN
    RAISE EXCEPTION 'migrator must inherit owner';
  END IF;

  -- schema ownership and access
  IF (SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'public') <> 'envdb_owner'
     OR (SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'analysis') <> 'envdb_owner'
     OR (SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = 'audit') <> 'envdb_owner' THEN
    RAISE EXCEPTION 'schemas must be owned by envdb_owner';
  END IF;
  FOREACH r IN ARRAY ARRAY['envdb_web','envdb_import','envdb_readonly','envdb_backup'] LOOP
    IF NOT has_schema_privilege(r, 'public', 'USAGE') OR NOT has_schema_privilege(r, 'analysis', 'USAGE') THEN
      RAISE EXCEPTION '% lacks USAGE on public/analysis', r;
    END IF;
    IF has_schema_privilege(r, 'public', 'CREATE') OR has_schema_privilege(r, 'analysis', 'CREATE') OR has_schema_privilege(r, 'audit', 'CREATE') THEN
      RAISE EXCEPTION '% can create objects in a schema', r;
    END IF;
  END LOOP;
  IF has_schema_privilege('envdb_import', 'audit', 'USAGE') OR has_schema_privilege('envdb_readonly', 'audit', 'USAGE') THEN
    RAISE EXCEPTION 'import/readonly must not reach audit';
  END IF;
  IF NOT has_schema_privilege('envdb_web', 'audit', 'USAGE') OR NOT has_schema_privilege('envdb_backup', 'audit', 'USAGE') THEN
    RAISE EXCEPTION 'web and backup need USAGE on audit';
  END IF;
END $$;

-- database-level: PUBLIC cannot connect; migrator alone can create
DO $$
BEGIN
  IF NOT (has_database_privilege('envdb_migrator', current_database(), 'CREATE')
      AND NOT has_database_privilege('envdb_web', current_database(), 'CREATE')
      AND has_database_privilege('envdb_web', current_database(), 'CONNECT')
      AND NOT EXISTS (SELECT 1 FROM pg_database d, aclexplode(d.datacl) a
                       WHERE d.datname = current_database() AND a.grantee = 0)) THEN
    RAISE EXCEPTION 'database-level grants are wrong';
  END IF;
END $$;

-- default privileges present for owner and migrator
SELECT count(*) AS default_acl_rows FROM pg_default_acl WHERE defaclrole IN
  ('envdb_owner'::regrole, 'envdb_migrator'::regrole);

-- extensions
SELECT extname FROM pg_extension WHERE extname IN ('postgis','btree_gist') ORDER BY 1;
