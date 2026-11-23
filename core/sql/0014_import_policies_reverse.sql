-- Back to the 0009 rule: envdb_import may only write provisional observations, and never delete flags.
DROP POLICY import_delete ON core_observationqualifier;
REVOKE DELETE ON core_observationqualifier FROM envdb_import;

ALTER POLICY import_insert ON core_observationqualifier
    WITH CHECK (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id AND o.status = 'provisional'));

ALTER POLICY import_update ON core_observation
    USING (status = 'provisional') WITH CHECK (status = 'provisional');

ALTER POLICY import_insert ON core_observation
    WITH CHECK (status = 'provisional');
