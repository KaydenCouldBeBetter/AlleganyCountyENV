-- USGS importer policies (docs/session-5-usgs-importer-plan.md, D54-D56). Replaces the session-3 rule
-- "envdb_import may only write provisional observations".
--
-- D55: USGS-approved values arrive as 'validated', provisional ones as 'provisional'; the importer never rejects.
-- D54: human review wins. A row is the importer's own to change only while it is provisional, or validated BY
--      THE IMPORTER: import_run_id set and reviewed_by_id NULL. observation_stamp_review fills reviewed_by from
--      app_user_id() on every status change; that is NULL for envdb_import (no web user) and the user's id for a
--      Steward or Admin, so a person's validation or rejection always takes the row out of the importer's reach.
-- D56: qualifier flags follow their observation, and the importer may now remove a flag USGS has dropped.

-- An import always records its run (provenance), whether the value is provisional or USGS-approved.
ALTER POLICY import_insert ON core_observation
    WITH CHECK (status IN ('provisional', 'validated') AND import_run_id IS NOT NULL);

-- USING looks at the row as it is; WITH CHECK at the row after BEFORE triggers ran. Allows provisional <->
-- validated as USGS approves or revises, never 'rejected'.
ALTER POLICY import_update ON core_observation
    USING (status = 'provisional'
           OR (status = 'validated' AND import_run_id IS NOT NULL AND reviewed_by_id IS NULL))
    WITH CHECK (status IN ('provisional', 'validated'));

ALTER POLICY import_insert ON core_observationqualifier
    WITH CHECK (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id
                        AND (o.status = 'provisional'
                             OR (o.status = 'validated' AND o.import_run_id IS NOT NULL AND o.reviewed_by_id IS NULL))));

GRANT DELETE ON core_observationqualifier TO envdb_import;
-- IF EXISTS: a database that ran this file under its pre-merge number (0012_import_policies) re-runs it once as 0014.
-- Everything else in this file is already safe to repeat.
DROP POLICY IF EXISTS import_delete ON core_observationqualifier;
CREATE POLICY import_delete ON core_observationqualifier FOR DELETE TO envdb_import
    USING (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id
                   AND (o.status = 'provisional'
                        OR (o.status = 'validated' AND o.import_run_id IS NOT NULL AND o.reviewed_by_id IS NULL))));
