-- Reverse of 0025: remove the function and the definer's read access to import runs. A table-level REVOKE would not
-- remove column grants, so the same three columns are named.
DROP FUNCTION public.source_last_retrieved(bigint[]);
DROP POLICY definer_last_retrieved ON core_importrun;
REVOKE SELECT (data_source_id, status, finished_at) ON core_importrun FROM envdb_definer;
