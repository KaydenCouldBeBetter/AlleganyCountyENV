-- Sign-in lockout (NFR S4, A-3; docs/session-8-accounts-plan.md step 5): grants on django-axes's tables, which its
-- own migrations create (owned by envdb_owner, like everything a migration makes).
--
-- Outside row-level security, like django_session: failures are recorded during sign-in, before the database knows
-- who is asking. envdb_web gets exactly what the AXES_* settings make axes use (config/settings.py):
--  * axes_accessattempt: read, add, change, delete. Failures are counted per email, IP and browser, and deleted on
--    a good sign-in (AXES_RESET_ON_SUCCESS) or once their 15 minutes have passed.
--  * axes_accessattemptexpiration: read and delete only. Nothing writes it (AXES_USE_ATTEMPT_EXPIRATION is off),
--    but deleting an attempt makes Django look for its expiration row and delete it (axes has delete signals, so
--    Django cannot skip that step).
--  * axes_accesslog, axes_accessfailurelog: nothing. Both logs are off (AXES_DISABLE_ACCESS_LOG; the failure log is
--    off by default). Without grants, a settings slip that turned one on would fail loudly instead of quietly
--    keeping a history of IP addresses.
-- envdb_import and envdb_readonly get nothing ("nothing about people", D50); envdb_backup reads them through the
-- default privileges. Not audited: short-lived security counters, like django_session.
GRANT SELECT, INSERT, UPDATE, DELETE ON axes_accessattempt TO envdb_web;
GRANT SELECT, DELETE ON axes_accessattemptexpiration TO envdb_web;
