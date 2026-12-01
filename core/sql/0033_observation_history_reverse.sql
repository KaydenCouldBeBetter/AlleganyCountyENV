DROP FUNCTION public.observation_history(bigint);
REVOKE SELECT (user_id, full_name) ON core_account FROM envdb_definer;
DROP POLICY definer_read ON core_site;
REVOKE SELECT (id, locality_id) ON core_site FROM envdb_definer;
DROP POLICY audit_history_read ON audit.audit_log;
REVOKE SELECT ON audit.audit_log FROM envdb_definer;
