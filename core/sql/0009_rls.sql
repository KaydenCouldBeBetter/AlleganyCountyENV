-- Grants and row-level security (design.md D, D14, D26, D37-D41; requirements.md section 6).
--
-- How to read this file:
--  * Grants say which verbs a role may attempt at all; policies say on which rows.
--  * Every policy names its roles. None names PUBLIC or envdb_owner, so the owner, who owns the
--    tables and is still subject to FORCE ROW LEVEL SECURITY, matches nothing and sees zero rows (D41).
--  * Policies call the helpers as (SELECT app_role()) so PostgreSQL evaluates them once per query (D40).
--  * No role has DELETE on observation or site; the validated-delete trigger backs this up for roles that do.
--  * envdb_migrator has one permissive policy per table so data migrations can run (it does RESET ROLE
--    first; migrations that only change structure run as envdb_owner and need no policy).

-- ---------------------------------------------------------------------------------------------
-- 1. Grants
-- ---------------------------------------------------------------------------------------------
GRANT SELECT, INSERT, UPDATE, DELETE ON
    core_locality, core_datasource, core_unit, core_parameter, core_waterclass, core_standard,
    core_sitetype, core_qualifier,                                  -- reference data: Admin writes
    core_stewardassignment,
    core_savedcomparison, core_savedcomparisonlocality, core_watch  -- owner-only
    TO envdb_web;
GRANT SELECT, INSERT, UPDATE ON
    core_site, core_welldetail, core_spilldetail, core_remediationdetail,
    core_observation, core_observationqualifier, core_importrun, core_backuplog
    TO envdb_web;
GRANT SELECT, DELETE ON core_notification TO envdb_web;
GRANT UPDATE (read_at) ON core_notification TO envdb_web;           -- notifications are created by a trigger
GRANT SELECT, INSERT ON core_exportlog TO envdb_web;
GRANT SELECT, INSERT, DELETE ON auth_user_groups TO envdb_web;      -- no UPDATE: change a membership by delete + insert

-- Imports (CLI): read what they need, add and update data, never delete.
GRANT SELECT ON core_locality, core_datasource, core_unit, core_parameter, core_waterclass, core_standard,
    core_sitetype, core_qualifier TO envdb_import;
GRANT SELECT, INSERT, UPDATE ON core_site, core_welldetail, core_spilldetail, core_remediationdetail,
    core_observation, core_importrun TO envdb_import;
GRANT SELECT, INSERT ON core_observationqualifier TO envdb_import;

-- Django's own tables. They stay OUTSIDE row-level security: session lookup and sign-in run before the
-- request knows who the user is. Role comes from groups, not from auth_user.
GRANT SELECT, INSERT, UPDATE ON auth_user TO envdb_web;             -- registration, last_login, deactivation
GRANT SELECT ON auth_group, auth_permission, auth_group_permissions, auth_user_user_permissions,
    django_content_type, django_migrations TO envdb_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON django_session TO envdb_web;
GRANT SELECT, INSERT ON django_admin_log TO envdb_web;

-- ---------------------------------------------------------------------------------------------
-- 2. Reference data: everyone reads, Admins write (matrix rows 1, 13)
-- ---------------------------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['core_locality', 'core_datasource', 'core_unit', 'core_parameter',
                             'core_waterclass', 'core_standard', 'core_sitetype', 'core_qualifier'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY read_all ON %I FOR SELECT TO envdb_web, envdb_import USING (true)', t);
        EXECUTE format($p$CREATE POLICY admin_insert ON %I FOR INSERT TO envdb_web
                          WITH CHECK ((SELECT app_role()) = 'admin')$p$, t);
        EXECUTE format($p$CREATE POLICY admin_update ON %I FOR UPDATE TO envdb_web
                          USING ((SELECT app_role()) = 'admin') WITH CHECK ((SELECT app_role()) = 'admin')$p$, t);
        EXECUTE format($p$CREATE POLICY admin_delete ON %I FOR DELETE TO envdb_web
                          USING ((SELECT app_role()) = 'admin')$p$, t);
    END LOOP;
END $$;
-- app_localities() reads the locality tree as the definer.
CREATE POLICY definer_read ON core_locality FOR SELECT TO envdb_definer USING (true);

-- ---------------------------------------------------------------------------------------------
-- 3. Sites and their detail tables: everyone reads; Admins write; Stewards write inside their localities.
--    WITH CHECK sees the row AFTER site_set_locality has set locality_id, so a Steward cannot plant a
--    site in another town, and cannot move one there.
-- ---------------------------------------------------------------------------------------------
ALTER TABLE core_site ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_site FORCE ROW LEVEL SECURITY;
CREATE POLICY read_all ON core_site FOR SELECT TO envdb_web, envdb_import USING (true);
CREATE POLICY staff_insert ON core_site FOR INSERT TO envdb_web
    WITH CHECK ((SELECT app_role()) = 'admin'
                OR ((SELECT app_role()) = 'steward' AND locality_id = ANY ((SELECT app_localities())::bigint[])));
CREATE POLICY staff_update ON core_site FOR UPDATE TO envdb_web
    USING ((SELECT app_role()) = 'admin'
           OR ((SELECT app_role()) = 'steward' AND locality_id = ANY ((SELECT app_localities())::bigint[])))
    WITH CHECK ((SELECT app_role()) = 'admin'
                OR ((SELECT app_role()) = 'steward' AND locality_id = ANY ((SELECT app_localities())::bigint[])));
CREATE POLICY import_insert ON core_site FOR INSERT TO envdb_import WITH CHECK (true);
CREATE POLICY import_update ON core_site FOR UPDATE TO envdb_import USING (true) WITH CHECK (true);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['core_welldetail', 'core_spilldetail', 'core_remediationdetail'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY read_all ON %I FOR SELECT TO envdb_web, envdb_import USING (true)', t);
        EXECUTE format($p$CREATE POLICY staff_insert ON %I FOR INSERT TO envdb_web WITH CHECK (
            (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND EXISTS (
                SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))))$p$, t);
        EXECUTE format($p$CREATE POLICY staff_update ON %I FOR UPDATE TO envdb_web USING (
            (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND EXISTS (
                SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))))
            WITH CHECK (
            (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND EXISTS (
                SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))))$p$, t);
        EXECUTE format('CREATE POLICY import_insert ON %I FOR INSERT TO envdb_import WITH CHECK (true)', t);
        EXECUTE format('CREATE POLICY import_update ON %I FOR UPDATE TO envdb_import USING (true) WITH CHECK (true)', t);
    END LOOP;
END $$;

-- ---------------------------------------------------------------------------------------------
-- 4. Observations (D14, US-18). No DELETE policy for anyone.
--    Read: validated for everyone; provisional for any signed-in role; rejected only for Admins and for
--    Stewards of the site's locality. Write: Admins, and Stewards inside their localities.
-- ---------------------------------------------------------------------------------------------
ALTER TABLE core_observation ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_observation FORCE ROW LEVEL SECURITY;
CREATE POLICY read_by_status ON core_observation FOR SELECT TO envdb_web USING (
    status = 'validated'
    OR (status = 'provisional' AND (SELECT app_role()) <> 'public')
    OR (SELECT app_role()) = 'admin'
    OR EXISTS (SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[])));
CREATE POLICY staff_insert ON core_observation FOR INSERT TO envdb_web WITH CHECK (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward'
        AND EXISTS (SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))));
CREATE POLICY staff_update ON core_observation FOR UPDATE TO envdb_web USING (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward'
        AND EXISTS (SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))))
  WITH CHECK (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward'
        AND EXISTS (SELECT 1 FROM core_site s WHERE s.id = site_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))));
-- Imports: see every row (so re-runs find what exists), but only add or change PROVISIONAL data.
CREATE POLICY import_read   ON core_observation FOR SELECT TO envdb_import USING (true);
CREATE POLICY import_insert ON core_observation FOR INSERT TO envdb_import WITH CHECK (status = 'provisional');
CREATE POLICY import_update ON core_observation FOR UPDATE TO envdb_import
    USING (status = 'provisional') WITH CHECK (status = 'provisional');

-- Qualifier flags follow their observation: visible when it is visible (the subquery runs under the
-- observation policy), writable by whoever may write the observation.
ALTER TABLE core_observationqualifier ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_observationqualifier FORCE ROW LEVEL SECURITY;
CREATE POLICY read_follows_observation ON core_observationqualifier FOR SELECT TO envdb_web
    USING (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id));
CREATE POLICY staff_insert ON core_observationqualifier FOR INSERT TO envdb_web WITH CHECK (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward' AND EXISTS (
        SELECT 1 FROM core_observation o JOIN core_site s ON s.id = o.site_id
        WHERE o.id = observation_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))));
CREATE POLICY staff_update ON core_observationqualifier FOR UPDATE TO envdb_web USING (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward' AND EXISTS (
        SELECT 1 FROM core_observation o JOIN core_site s ON s.id = o.site_id
        WHERE o.id = observation_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))))
  WITH CHECK (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward' AND EXISTS (
        SELECT 1 FROM core_observation o JOIN core_site s ON s.id = o.site_id
        WHERE o.id = observation_id AND s.locality_id = ANY ((SELECT app_localities())::bigint[]))));
CREATE POLICY import_read   ON core_observationqualifier FOR SELECT TO envdb_import USING (true);
CREATE POLICY import_insert ON core_observationqualifier FOR INSERT TO envdb_import
    WITH CHECK (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id AND o.status = 'provisional'));

-- ---------------------------------------------------------------------------------------------
-- 5. Owner-only data (D26, matrix row 7). Owner means owner: Admins get no extra view.
--    app_user_id() is NULL for Public, unknown and inactive users, so these comparisons are never true for them.
-- ---------------------------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['core_savedcomparison', 'core_watch'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format($p$CREATE POLICY owner_only ON %I FOR ALL TO envdb_web
                          USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()))$p$, t);
    END LOOP;
END $$;

ALTER TABLE core_savedcomparisonlocality ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_savedcomparisonlocality FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON core_savedcomparisonlocality FOR ALL TO envdb_web
    USING (EXISTS (SELECT 1 FROM core_savedcomparison c WHERE c.id = saved_comparison_id AND c.user_id = (SELECT app_user_id())))
    WITH CHECK (EXISTS (SELECT 1 FROM core_savedcomparison c WHERE c.id = saved_comparison_id AND c.user_id = (SELECT app_user_id())));

-- Notifications are created by the notify_exceedance trigger (later session), never by the web role.
ALTER TABLE core_notification ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_notification FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_read   ON core_notification FOR SELECT TO envdb_web USING (user_id = (SELECT app_user_id()));
CREATE POLICY owner_update ON core_notification FOR UPDATE TO envdb_web
    USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY owner_delete ON core_notification FOR DELETE TO envdb_web USING (user_id = (SELECT app_user_id()));

-- Export log: you may add your own row (with your real role); you read yours, Admins read all.
ALTER TABLE core_exportlog ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_exportlog FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_or_admin_read ON core_exportlog FOR SELECT TO envdb_web
    USING (user_id = (SELECT app_user_id()) OR (SELECT app_role()) = 'admin');
CREATE POLICY own_insert ON core_exportlog FOR INSERT TO envdb_web
    WITH CHECK (user_id = (SELECT app_user_id()) AND role = (SELECT app_role()));

-- ---------------------------------------------------------------------------------------------
-- 6. People and operations
-- ---------------------------------------------------------------------------------------------
-- A Steward reads their own assignments; Admins read and write all; the definer reads all for app_localities().
ALTER TABLE core_stewardassignment ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_stewardassignment FORCE ROW LEVEL SECURITY;
CREATE POLICY own_or_admin_read ON core_stewardassignment FOR SELECT TO envdb_web
    USING (user_id = (SELECT app_user_id()) OR (SELECT app_role()) = 'admin');
CREATE POLICY admin_insert ON core_stewardassignment FOR INSERT TO envdb_web WITH CHECK ((SELECT app_role()) = 'admin');
CREATE POLICY admin_update ON core_stewardassignment FOR UPDATE TO envdb_web
    USING ((SELECT app_role()) = 'admin') WITH CHECK ((SELECT app_role()) = 'admin');
CREATE POLICY admin_delete ON core_stewardassignment FOR DELETE TO envdb_web USING ((SELECT app_role()) = 'admin');
CREATE POLICY definer_read ON core_stewardassignment FOR SELECT TO envdb_definer USING (true);

-- D39: anyone may join the Analyst group (self-registration); Steward/Admin grants and all removals are Admin-only.
-- You can see your own memberships (Django loads them to check permissions); Admins see all.
ALTER TABLE auth_user_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth_user_groups FORCE ROW LEVEL SECURITY;
CREATE POLICY own_or_admin_read ON auth_user_groups FOR SELECT TO envdb_web
    USING (user_id = (SELECT app_user_id()) OR (SELECT app_role()) = 'admin');
CREATE POLICY join_analyst_or_admin ON auth_user_groups FOR INSERT TO envdb_web
    WITH CHECK (group_id = (SELECT g.id FROM auth_group g WHERE g.name = 'Analyst') OR (SELECT app_role()) = 'admin');
CREATE POLICY admin_delete ON auth_user_groups FOR DELETE TO envdb_web USING ((SELECT app_role()) = 'admin');
-- app_role() and the last-Admin trigger read memberships as the definer.
CREATE POLICY definer_read ON auth_user_groups FOR SELECT TO envdb_definer USING (true);

-- Import history: Admins see all; a Steward sees runs they started or that cover their localities.
-- (Not specified in the design documents: my proposal.)
ALTER TABLE core_importrun ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_importrun FORCE ROW LEVEL SECURITY;
CREATE POLICY staff_read ON core_importrun FOR SELECT TO envdb_web USING (
    (SELECT app_role()) = 'admin'
    OR ((SELECT app_role()) = 'steward'
        AND (run_by_id = (SELECT app_user_id()) OR locality_id = ANY ((SELECT app_localities())::bigint[]))));
CREATE POLICY staff_insert ON core_importrun FOR INSERT TO envdb_web WITH CHECK (
    (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND run_by_id = (SELECT app_user_id())));
CREATE POLICY staff_update ON core_importrun FOR UPDATE TO envdb_web USING (
    (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND run_by_id = (SELECT app_user_id())))
  WITH CHECK (
    (SELECT app_role()) = 'admin' OR ((SELECT app_role()) = 'steward' AND run_by_id = (SELECT app_user_id())));
CREATE POLICY import_read   ON core_importrun FOR SELECT TO envdb_import USING (true);
CREATE POLICY import_insert ON core_importrun FOR INSERT TO envdb_import WITH CHECK (true);
CREATE POLICY import_update ON core_importrun FOR UPDATE TO envdb_import USING (true) WITH CHECK (true);

-- Backup history: Admins only (my proposal; backups run as envdb_backup, which bypasses RLS).
ALTER TABLE core_backuplog ENABLE ROW LEVEL SECURITY;
ALTER TABLE core_backuplog FORCE ROW LEVEL SECURITY;
CREATE POLICY admin_read   ON core_backuplog FOR SELECT TO envdb_web USING ((SELECT app_role()) = 'admin');
CREATE POLICY admin_insert ON core_backuplog FOR INSERT TO envdb_web WITH CHECK ((SELECT app_role()) = 'admin');
CREATE POLICY admin_update ON core_backuplog FOR UPDATE TO envdb_web
    USING ((SELECT app_role()) = 'admin') WITH CHECK ((SELECT app_role()) = 'admin');

-- ---------------------------------------------------------------------------------------------
-- 7. The migrator (D41): data migrations may RESET ROLE and then see and change everything.
-- ---------------------------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
        'core_sitetype', 'core_qualifier', 'core_site', 'core_welldetail', 'core_spilldetail',
        'core_remediationdetail', 'core_importrun', 'core_observation', 'core_observationqualifier',
        'core_stewardassignment', 'core_savedcomparison', 'core_savedcomparisonlocality', 'core_watch',
        'core_notification', 'core_exportlog', 'core_backuplog', 'auth_user_groups'] LOOP
        EXECUTE format('CREATE POLICY migrator_all ON %I FOR ALL TO envdb_migrator USING (true) WITH CHECK (true)', t);
    END LOOP;
END $$;
