-- D62: the "Live" badge (P-03) needs to know whether a series is still reporting. Public sees only validated
-- readings (D13/D14), and USGS approves values weeks after they are measured, so the newest readings are
-- provisional and invisible to Public: RLS hides even that they exist. This function tells any caller the DATE a
-- series last reported, never a value, status or qualifier.
--
-- SECURITY DEFINER, owned by envdb_definer (NOLOGIN, no BYPASSRLS; see 0006), which may read observations only
-- through the narrow policy below. The caller passes the site ids it can already see (Public sees every site), so
-- the definer needs nothing on core_site. Rejected readings never count (docs/analysis.md: never used).

GRANT SELECT ON core_observation TO envdb_definer;
CREATE POLICY definer_last_reported ON core_observation FOR SELECT TO envdb_definer USING (status <> 'rejected');

CREATE FUNCTION public.series_last_reported(p_site_ids bigint[])
RETURNS TABLE (site_id bigint, parameter_id bigint, last_reported date)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT o.site_id, o.parameter_id, (max(o.observed_at) AT TIME ZONE 'America/New_York')::date
    FROM public.core_observation o
    WHERE o.site_id = ANY (p_site_ids)
    GROUP BY o.site_id, o.parameter_id
$$;

-- Public pages (envdb_web) and hand-run Public-equivalent SQL (envdb_readonly, D50) only. Done before the ownership
-- change: once the definer owns the function, the owner can no longer alter its privileges (as in 0006).
REVOKE EXECUTE ON FUNCTION public.series_last_reported(bigint[]) FROM PUBLIC;
GRANT  EXECUTE ON FUNCTION public.series_last_reported(bigint[]) TO envdb_web, envdb_readonly;

GRANT CREATE ON SCHEMA public TO envdb_definer;
ALTER FUNCTION public.series_last_reported(bigint[]) OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
