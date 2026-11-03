-- Append-only audit log (NFR S9, D30, US-17, US-22): revoked privileges + triggers + forced RLS.

CREATE TABLE audit.audit_log (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    user_id     bigint,                 -- acting app user; NULL for imports, migrations, anonymous. No FK: the log must outlive users.
    db_role     text NOT NULL,          -- effective database role, so non-web writers are identifiable
    table_name  text NOT NULL,
    row_pk      text NOT NULL,
    action      text NOT NULL CHECK (action IN ('INSERT', 'UPDATE', 'DELETE')),
    old_row     jsonb,                  -- values before (UPDATE, DELETE)
    new_row     jsonb                   -- values after (INSERT, UPDATE)
);
CREATE INDEX audit_log_table_row_idx ON audit.audit_log (table_name, row_pk);
CREATE INDEX audit_log_occurred_idx  ON audit.audit_log (occurred_at);

-- Refuse any change to an audit row. Row triggers do not fire on TRUNCATE, so there is a statement trigger too.
CREATE FUNCTION audit.block_modify() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'envdb: the audit log is append-only (% refused)', TG_OP USING ERRCODE = 'restrict_violation';
END $$;
CREATE TRIGGER audit_log_no_row_change BEFORE UPDATE OR DELETE ON audit.audit_log
    FOR EACH ROW EXECUTE FUNCTION audit.block_modify();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit.block_modify();

-- (Triggers are created first: once the owner's own privileges are revoked, it can no longer CREATE TRIGGER.)
-- Nobody keeps UPDATE/DELETE/TRUNCATE, the owner included. Only the definer inserts; web may SELECT
-- (the policy below narrows that to Admins). The default privileges already give backup SELECT.
REVOKE ALL ON audit.audit_log FROM PUBLIC, envdb_owner, envdb_web, envdb_import, envdb_readonly;
GRANT SELECT ON audit.audit_log TO envdb_web;
GRANT INSERT ON audit.audit_log TO envdb_definer;

ALTER TABLE audit.audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit.audit_log FORCE ROW LEVEL SECURITY;
CREATE POLICY audit_admin_read ON audit.audit_log FOR SELECT TO envdb_web
    USING ((SELECT public.app_role()) = 'admin');
-- The trigger function (owned by the definer) is the only writer.
CREATE POLICY audit_trigger_insert ON audit.audit_log FOR INSERT TO envdb_definer WITH CHECK (true);

-- Writes one audit row per change. AFTER ROW, so it records what was actually stored, including
-- values set by BEFORE triggers, and nothing for refused statements.
-- SECURITY DEFINER (owner envdb_definer) so callers need no INSERT right on the log.
-- Secrets: auth_user.password and last_login are never copied; a change touching only those is not logged.
CREATE FUNCTION audit.log_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    skip text[] := ARRAY['password', 'last_login'];
    o jsonb;
    n jsonb;
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN o := to_jsonb(OLD) - skip; END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN n := to_jsonb(NEW) - skip; END IF;
    IF TG_OP = 'UPDATE' AND o = n THEN RETURN NULL; END IF;
    INSERT INTO audit.audit_log (user_id, db_role, table_name, row_pk, action, old_row, new_row)
    VALUES (public.app_user_id(),
            CASE WHEN current_setting('role') = 'none' THEN session_user::text ELSE current_setting('role') END,
            TG_TABLE_NAME, coalesce(n, o) ->> coalesce(TG_ARGV[0], 'id'), TG_OP, o, n);
    RETURN NULL;
END $$;

-- Audited tables. Detail tables are keyed by site_id. Not audited: user-private data (saved comparisons,
-- watches, notifications), export_log and backup_log (they are logs themselves).
DO $$
DECLARE t record;
BEGIN
    FOR t IN SELECT * FROM (VALUES
        ('core_observation', 'id'), ('core_observationqualifier', 'id'), ('core_site', 'id'),
        ('core_welldetail', 'site_id'), ('core_spilldetail', 'site_id'), ('core_remediationdetail', 'site_id'),
        ('core_standard', 'id'), ('core_parameter', 'id'), ('core_unit', 'id'), ('core_waterclass', 'id'),
        ('core_datasource', 'id'), ('core_sitetype', 'id'), ('core_qualifier', 'id'), ('core_locality', 'id'),
        ('core_stewardassignment', 'id'), ('core_importrun', 'id'), ('auth_user', 'id'), ('auth_user_groups', 'id')
    ) AS v(tbl, pk)
    LOOP
        EXECUTE format('CREATE TRIGGER audit_row_change AFTER INSERT OR UPDATE OR DELETE ON public.%I '
                       'FOR EACH ROW EXECUTE FUNCTION audit.log_change(%L)', t.tbl, t.pk);
    END LOOP;
END $$;

-- Ownership moves last: CREATE TRIGGER needs EXECUTE on the function, which the owner loses once it is handed over.
REVOKE EXECUTE ON FUNCTION audit.log_change() FROM PUBLIC;
GRANT CREATE ON SCHEMA audit TO envdb_definer;
ALTER FUNCTION audit.log_change() OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA audit FROM envdb_definer;

