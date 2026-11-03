DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT schemaname, tablename, policyname FROM pg_policies
             WHERE schemaname = 'public' AND tablename IN (
        'core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
        'core_sitetype', 'core_qualifier', 'core_site', 'core_welldetail', 'core_spilldetail',
        'core_remediationdetail', 'core_importrun', 'core_observation', 'core_observationqualifier',
        'core_stewardassignment', 'core_savedcomparison', 'core_savedcomparisonlocality', 'core_watch',
        'core_notification', 'core_exportlog', 'core_backuplog', 'auth_user_groups') LOOP
        EXECUTE format('DROP POLICY %I ON %I.%I', r.policyname, r.schemaname, r.tablename);
        EXECUTE format('ALTER TABLE %I.%I NO FORCE ROW LEVEL SECURITY', r.schemaname, r.tablename);
        EXECUTE format('ALTER TABLE %I.%I DISABLE ROW LEVEL SECURITY', r.schemaname, r.tablename);
    END LOOP;
END $$;
-- Tables whose only policies were dropped above are now unprotected; tables with none were never changed.
REVOKE ALL ON
    core_locality, core_datasource, core_unit, core_parameter, core_waterclass, core_standard, core_sitetype,
    core_qualifier, core_stewardassignment, core_savedcomparison, core_savedcomparisonlocality, core_watch,
    core_site, core_welldetail, core_spilldetail, core_remediationdetail, core_observation,
    core_observationqualifier, core_importrun, core_backuplog, core_notification, core_exportlog,
    auth_user_groups, auth_user, auth_group, auth_permission, auth_group_permissions,
    auth_user_user_permissions, django_content_type, django_migrations, django_session, django_admin_log
    FROM envdb_web, envdb_import;
