-- D81: site pages show "Source: <name> · retrieved <date>" (US-03). The date is when the source was last imported
-- successfully, but import runs are staff-only (0009: Admins, and Stewards for their own runs or localities), so
-- Public cannot read them. This function tells any caller, per data source, the local DATE of its latest succeeded
-- import run, and nothing else: no counts, errors, users or localities.
--
-- SECURITY DEFINER, owned by envdb_definer (NOLOGIN, no BYPASSRLS; see 0006), as series_last_reported (0015). The
-- definer may read only the three columns the function needs, and only succeeded runs, so even a later mistake in
-- the function could not expose an error message, a row count or who ran an import. Failed and running runs never
-- count; dry runs roll back their run record and are never seen at all.

GRANT SELECT (data_source_id, status, finished_at) ON core_importrun TO envdb_definer;
CREATE POLICY definer_last_retrieved ON core_importrun FOR SELECT TO envdb_definer USING (status = 'succeeded');

CREATE FUNCTION public.source_last_retrieved(p_source_ids bigint[])
RETURNS TABLE (data_source_id bigint, last_retrieved date)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT r.data_source_id, (max(r.finished_at) AT TIME ZONE 'America/New_York')::date
    FROM public.core_importrun r
    WHERE r.data_source_id = ANY (p_source_ids) AND r.status = 'succeeded'
    GROUP BY r.data_source_id
$$;

-- Public pages (envdb_web) and hand-run Public-equivalent SQL (envdb_readonly, D50) only. Done before the ownership
-- change: once the definer owns the function, the owner can no longer alter its privileges (as in 0006, 0015).
REVOKE EXECUTE ON FUNCTION public.source_last_retrieved(bigint[]) FROM PUBLIC;
GRANT  EXECUTE ON FUNCTION public.source_last_retrieved(bigint[]) TO envdb_web, envdb_readonly;

GRANT CREATE ON SCHEMA public TO envdb_definer;
ALTER FUNCTION public.source_last_retrieved(bigint[]) OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
