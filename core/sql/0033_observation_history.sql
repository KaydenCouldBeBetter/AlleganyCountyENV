-- A reading's history for S-06 (US-17, answer 7; docs/session-11-staff-readings.md). Only Admins can read the audit
-- log. This function gives a Steward one reading's entries, and only while its site is in their towns. It returns the
-- fields S-06 shows, with people's names (core_account) and never an email: a username is an email.
--
-- It takes the reading's site from the audit log, NOT from core_observation. series_last_reported (0015, the Live
-- badge) relies on the definer's one policy there to leave out rejected readings; a wider policy for this function
-- would add to it, and rejected readings would count as live. An entry's site can't be out of date: the web role may
-- not change a reading's site (0032), the importers never do, and any such change would be in the log as well.

-- The definer reads the log for the two readings tables only.
GRANT SELECT ON audit.audit_log TO envdb_definer;
CREATE POLICY audit_history_read ON audit.audit_log FOR SELECT TO envdb_definer
    USING (table_name IN ('core_observation', 'core_observationqualifier'));
GRANT SELECT (id, locality_id) ON core_site TO envdb_definer;
CREATE POLICY definer_read ON core_site FOR SELECT TO envdb_definer USING (true);
GRANT SELECT (user_id, full_name) ON core_account TO envdb_definer;  -- outside row-level security (0026)

-- A flag has its own id, so finding a reading's flags reads every flag entry: 3 ms for the 15,305 in envdb and 33 ms
-- for ten times as many (Dec 1, 2026). An index on the reading's id in the JSON doesn't help. Under row-level security
-- PostgreSQL won't search by ->> (it isn't leakproof), so it still read and filtered every flag entry.

CREATE FUNCTION public.observation_history(p_observation_id bigint)
RETURNS TABLE (occurred_at timestamptz, user_name text, db_role text, action text,
               old_value numeric, new_value numeric, old_status text, new_status text,
               old_observed_at timestamptz, new_observed_at timestamptz,
               reject_reason text, correction_reason text, flag_id bigint, import_run_id bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    WITH allowed AS MATERIALIZED (
        SELECT 1
        WHERE public.app_role() = 'admin'
           OR EXISTS (  -- app_localities() is empty for anyone but a Steward
               SELECT 1 FROM public.core_site s
               WHERE s.locality_id = ANY (public.app_localities())
                 AND s.id = (SELECT (coalesce(a.new_row, a.old_row) ->> 'site_id')::bigint
                             FROM audit.audit_log a
                             WHERE a.table_name = 'core_observation' AND a.row_pk = p_observation_id::text
                             ORDER BY a.id DESC LIMIT 1))
    ), entries AS (
        SELECT a.id, a.occurred_at, a.user_id, a.db_role, a.action, a.old_row AS o, a.new_row AS n, NULL::bigint AS flag
        FROM audit.audit_log a
        WHERE a.table_name = 'core_observation' AND a.row_pk = p_observation_id::text
        UNION ALL
        SELECT a.id, a.occurred_at, a.user_id, a.db_role,
               CASE a.action WHEN 'INSERT' THEN 'FLAG_ADDED' WHEN 'DELETE' THEN 'FLAG_REMOVED' ELSE 'FLAG_CHANGED' END,
               NULL, NULL, (coalesce(a.new_row, a.old_row) ->> 'qualifier_id')::bigint
        FROM audit.audit_log a
        WHERE a.table_name = 'core_observationqualifier'
          AND (coalesce(a.new_row, a.old_row) ->> 'observation_id') = p_observation_id::text
    )
    SELECT e.occurred_at,
           CASE WHEN e.user_id IS NOT NULL THEN coalesce(c.full_name, 'User #' || e.user_id) END,
           e.db_role, e.action,
           (e.o ->> 'value')::numeric, (e.n ->> 'value')::numeric, e.o ->> 'status', e.n ->> 'status',
           (e.o ->> 'observed_at')::timestamptz, (e.n ->> 'observed_at')::timestamptz,
           -- A row keeps its last reasons, so each is given only with the change it explains. Every correction has a
           -- new reason (0032), so a changed reason is a correction, even two in one transaction.
           CASE WHEN e.n ->> 'status' = 'rejected' AND e.o ->> 'status' IS DISTINCT FROM 'rejected'
                THEN e.n ->> 'reject_reason' END,
           CASE WHEN e.o ->> 'correction_reason' IS DISTINCT FROM e.n ->> 'correction_reason'
                THEN nullif(e.n ->> 'correction_reason', '') END,
           e.flag, (e.n ->> 'import_run_id')::bigint
    FROM entries e
    CROSS JOIN allowed
    LEFT JOIN public.core_account c ON c.user_id = e.user_id
    ORDER BY e.id
$$;

-- The staff site only. Done before the ownership change, as in 0006 and 0025.
REVOKE EXECUTE ON FUNCTION public.observation_history(bigint) FROM PUBLIC;
GRANT  EXECUTE ON FUNCTION public.observation_history(bigint) TO envdb_web;

GRANT CREATE ON SCHEMA public TO envdb_definer;
ALTER FUNCTION public.observation_history(bigint) OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
