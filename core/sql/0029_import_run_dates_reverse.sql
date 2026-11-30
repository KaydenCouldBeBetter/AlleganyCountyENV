-- Reverse of 0029: remove the function and the definer's read access to the id column (0025's grants stay).
DROP FUNCTION public.import_run_dates(bigint[]);
REVOKE SELECT (id) ON core_importrun FROM envdb_definer;
