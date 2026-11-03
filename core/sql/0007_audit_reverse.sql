DO $$
DECLARE t text;
BEGIN
    FOR t IN SELECT c.relname FROM pg_trigger g JOIN pg_class c ON c.oid = g.tgrelid
             WHERE g.tgname = 'audit_row_change' LOOP
        EXECUTE format('DROP TRIGGER audit_row_change ON public.%I', t);
    END LOOP;
END $$;
DROP FUNCTION audit.log_change();
DROP TABLE audit.audit_log;
DROP FUNCTION audit.block_modify();
