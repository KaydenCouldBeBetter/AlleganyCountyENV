-- Accounts (session 8, A-2; docs/session-8-accounts-plan.md): grants and audit for core_account and core_accounttoken.
--
-- Both tables stay OUTSIDE row-level security, like auth_user (docs/security.md, trap 4): registration and the
-- verification link run signed out, before the database knows who is asking. What protects them is what protects
-- auth_user: these grants, the web role being the app's only login, and parameterized queries (D42).
--  * envdb_web: read, add and change both. It may DELETE a one-time link (once used); never an account, which is
--    deactivated instead, like auth_user.
--  * envdb_import, envdb_readonly: nothing ("nothing about people", D50). envdb_backup: SELECT, from the default
--    privileges in db/init/sql/database.sql.
GRANT SELECT, INSERT, UPDATE ON core_account TO envdb_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON core_accounttoken TO envdb_web;

-- Audit core_account like auth_user. Not the token table: each row is the key to an account (stored only as a hash,
-- but still), and it is short-lived: removed when its link is used or replaced, or by manage.py purge_unconfirmed once
-- it is days past its 24 hours (review 10; corrected Nov 28, the comment used to say "a day at most").
--
-- audit.log_change() belongs to envdb_definer, and since 0007 the owner has no EXECUTE on it, which CREATE TRIGGER
-- needs. The owner may switch to the definer (GRANT envdb_definer TO envdb_owner WITH INHERIT FALSE, SET TRUE), so
-- it grants itself EXECUTE for this one statement and takes it back. SET LOCAL: the role switch ends with this
-- transaction even if a statement fails.
SET LOCAL ROLE envdb_definer;
GRANT EXECUTE ON FUNCTION audit.log_change() TO envdb_owner;
SET LOCAL ROLE envdb_owner;
CREATE TRIGGER audit_row_change AFTER INSERT OR UPDATE OR DELETE ON public.core_account
    FOR EACH ROW EXECUTE FUNCTION audit.log_change('id');
SET LOCAL ROLE envdb_definer;
REVOKE EXECUTE ON FUNCTION audit.log_change() FROM envdb_owner;
SET LOCAL ROLE envdb_owner;
