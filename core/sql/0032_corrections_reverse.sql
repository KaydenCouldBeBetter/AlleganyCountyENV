REVOKE SELECT (id, site_id, parameter_id, observed_at, value, data_source_id, source_record_id, import_run_id,
               entered_by_id, status, reject_reason, reviewed_by_id, reviewed_at)
    ON core_observation FROM envdb_readonly;
GRANT SELECT ON core_observation TO envdb_readonly;

-- As in 0009.
ALTER POLICY staff_insert ON core_observation WITH CHECK (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward'
        AND EXISTS (SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))));
REVOKE UPDATE (value, status, reject_reason, correction_reason) ON core_observation FROM envdb_web;
GRANT UPDATE ON core_observation TO envdb_web;

-- As in 0014.
ALTER POLICY import_delete ON core_observationqualifier
    USING (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id
                   AND (o.status = 'provisional'
                        OR (o.status = 'validated' AND o.import_run_id IS NOT NULL AND o.reviewed_by_id IS NULL))));
ALTER POLICY import_insert ON core_observationqualifier
    WITH CHECK (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id
                        AND (o.status = 'provisional'
                             OR (o.status = 'validated' AND o.import_run_id IS NOT NULL AND o.reviewed_by_id IS NULL))));
ALTER POLICY import_update ON core_observation
    USING (status = 'provisional'
           OR (status = 'validated' AND import_run_id IS NOT NULL AND reviewed_by_id IS NULL));

DROP TRIGGER observation_stamp_correction ON core_observation;
DROP FUNCTION public.observation_stamp_correction();
