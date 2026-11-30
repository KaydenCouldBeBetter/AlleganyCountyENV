-- Session 9, Q1 (Kayden, Nov 30): every row of an Analyze CSV export (A-07, US-11) carries its provenance, including
-- the date its import run finished. Import runs are staff-only (0009), so Analysts cannot read them. This function
-- tells the caller, for the run ids it is given, the local DATE each succeeded run finished, and nothing else: no
-- source, counts, errors, users or localities. Run ids are already visible on each reading (core_observation).
--
-- SECURITY DEFINER, owned by envdb_definer, as source_last_retrieved (0025). The definer already reads
-- (data_source_id, status, finished_at) of succeeded runs only (0025's column grants and policy definer_last_retrieved);
-- this adds only the id column. Failed runs change nothing (they roll back), so no reading points at one.

GRANT SELECT (id) ON core_importrun TO envdb_definer;

CREATE FUNCTION public.import_run_dates(p_run_ids bigint[])
RETURNS TABLE (import_run_id bigint, retrieved date)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT r.id, (r.finished_at AT TIME ZONE 'America/New_York')::date
    FROM public.core_importrun r
    WHERE r.id = ANY (p_run_ids) AND r.status = 'succeeded'
$$;

-- The app only (exports are made by signed-in Analysts and above through envdb_web). Done before the ownership
-- change: once the definer owns the function, the owner can no longer alter its privileges (as in 0025).
REVOKE EXECUTE ON FUNCTION public.import_run_dates(bigint[]) FROM PUBLIC;
GRANT  EXECUTE ON FUNCTION public.import_run_dates(bigint[]) TO envdb_web;

GRANT CREATE ON SCHEMA public TO envdb_definer;
ALTER FUNCTION public.import_run_dates(bigint[]) OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
