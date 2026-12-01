-- Corrections (US-17, S-05; docs/session-11-staff-readings.md). A person who changes a reading's value must say why,
-- the database records who and when, and an import never puts the old value back. Reproduced Dec 1, 2026: after a
-- Steward's correction, the next USGS import restored the old value, provisional or approved.

-- 1. The stamp. BEFORE ROW, like observation_stamp_review (0008). A person is whoever app_user_id() names: an import
--    has none, so its own updates need no reason and leave these columns alone.
CREATE FUNCTION public.observation_stamp_correction() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        NEW.correction_reason := ''; NEW.corrected_by_id := NULL; NEW.corrected_at := NULL;
    ELSIF NEW.value IS DISTINCT FROM OLD.value AND public.app_user_id() IS NOT NULL THEN
        NEW.correction_reason := btrim(coalesce(NEW.correction_reason, ''), E' \t\r\n');
        -- An UPDATE that doesn't set the reason still carries the last one, so it must differ: an old reason can't
        -- pass for a new one.
        IF char_length(NEW.correction_reason) < 10 OR NEW.correction_reason = OLD.correction_reason THEN
            RAISE EXCEPTION 'envdb: a correction needs a new reason of at least 10 characters'
                USING ERRCODE = 'check_violation';
        END IF;
        NEW.corrected_by_id := public.app_user_id(); NEW.corrected_at := now();
    ELSE  -- nobody forges or clears them
        NEW.correction_reason := OLD.correction_reason;
        NEW.corrected_by_id := OLD.corrected_by_id; NEW.corrected_at := OLD.corrected_at;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER observation_stamp_correction BEFORE INSERT OR UPDATE ON core_observation
    FOR EACH ROW EXECUTE FUNCTION public.observation_stamp_correction();

-- 2. An import leaves a corrected reading and its flags alone (extends D54; the loaders' owned_by_importer matches).
ALTER POLICY import_update ON core_observation
    USING (corrected_at IS NULL
           AND (status = 'provisional'
                OR (status = 'validated' AND import_run_id IS NOT NULL AND reviewed_by_id IS NULL)));
ALTER POLICY import_insert ON core_observationqualifier
    WITH CHECK (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id AND o.corrected_at IS NULL
                        AND (o.status = 'provisional'
                             OR (o.status = 'validated' AND o.import_run_id IS NOT NULL AND o.reviewed_by_id IS NULL))));
ALTER POLICY import_delete ON core_observationqualifier
    USING (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id AND o.corrected_at IS NULL
                   AND (o.status = 'provisional'
                        OR (o.status = 'validated' AND o.import_run_id IS NOT NULL AND o.reviewed_by_id IS NULL))));

-- 3. The web app changes a reading's value, status and the two reasons, and nothing else: its site, measure, time,
--    source and who entered it stay as they were first recorded. (The stamps above and in 0008 are set by triggers,
--    which need no grant.)
REVOKE UPDATE ON core_observation FROM envdb_web;
GRANT UPDATE (value, status, reject_reason, correction_reason) ON core_observation TO envdb_web;

-- 4. A reading from the web starts provisional, entered by the person signed in, never as if imported (US-14).
ALTER POLICY staff_insert ON core_observation WITH CHECK (
    status = 'provisional' AND entered_by_id = (SELECT app_user_id())
    AND import_run_id IS NULL AND source_record_id IS NULL
    AND ((SELECT app_role()) = 'admin'
         OR ((SELECT app_role()) = 'steward'
             AND EXISTS (SELECT 1 FROM core_site s
                         WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[])))));

-- 5. envdb_readonly sees what Public sees (D50): named columns, so it doesn't get staff notes about corrections.
REVOKE SELECT ON core_observation FROM envdb_readonly;
GRANT SELECT (id, site_id, parameter_id, observed_at, value, data_source_id, source_record_id, import_run_id,
              entered_by_id, status, reject_reason, reviewed_by_id, reviewed_at)
    ON core_observation TO envdb_readonly;
