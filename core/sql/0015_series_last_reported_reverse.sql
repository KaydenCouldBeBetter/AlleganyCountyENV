-- Reverse of 0015: remove the function and the definer's read access to observations.
DROP FUNCTION public.series_last_reported(bigint[]);
DROP POLICY definer_last_reported ON core_observation;
REVOKE SELECT ON core_observation FROM envdb_definer;
