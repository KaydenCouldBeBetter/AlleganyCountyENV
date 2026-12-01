-- Import requests (S-09, US-13; docs/session-11-staff-imports.md). The web app saves a request; a separate worker,
-- signed in as envdb_import, runs it. Web requests never use the import login.

ALTER TABLE core_importrequest ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_importrequest FORCE ROW LEVEL SECURITY;

-- 1. The web app names the importer, the county and who is asking, and nothing else (column grants). The defaults set
--    the status and time; only the worker can set the rest. Nobody may delete a request, so the table is the record.
GRANT SELECT ON core_importrequest TO envdb_web;
GRANT INSERT (importer, locality_id, requested_by_id) ON core_importrequest TO envdb_web;

-- An import covers a whole county, so a Steward must be assigned the county itself. app_localities() holds a county's
-- id only then; being assigned each of its towns doesn't put it there.
CREATE POLICY staff_insert ON core_importrequest FOR INSERT TO envdb_web WITH CHECK (
    requested_by_id = (SELECT app_user_id())
    AND EXISTS (SELECT 1 FROM core_locality l WHERE l.id = locality_id AND l.level = 'county')
    AND ((SELECT app_role()) = 'admin'
         OR ((SELECT app_role()) = 'steward' AND locality_id = ANY ((SELECT app_localities())::bigint[]))));
-- Who sees which requests follows import runs (0009).
CREATE POLICY staff_read ON core_importrequest FOR SELECT TO envdb_web USING (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward'
        AND (requested_by_id = (SELECT app_user_id()) OR locality_id = ANY ((SELECT app_localities())::bigint[]))));

-- 2. The worker records what happened to a request. It can't add one, or change who asked or what for.
GRANT SELECT ON core_importrequest TO envdb_import;
GRANT UPDATE (status, started_at, finished_at, import_run_id, error_message) ON core_importrequest TO envdb_import;
CREATE POLICY import_read ON core_importrequest FOR SELECT TO envdb_import USING (true);
CREATE POLICY import_update ON core_importrequest FOR UPDATE TO envdb_import USING (true) WITH CHECK (true);

CREATE POLICY migrator_all ON core_importrequest FOR ALL TO envdb_migrator USING (true) WITH CHECK (true);

-- 3. The web app only reads import history. 0009 let staff add and change runs, which nothing needs: a bug there could
--    have added or changed a "succeeded" run, and with it the public "last retrieved" date.
DROP POLICY staff_insert ON core_importrun;
DROP POLICY staff_update ON core_importrun;
REVOKE INSERT, UPDATE ON core_importrun FROM envdb_web;
