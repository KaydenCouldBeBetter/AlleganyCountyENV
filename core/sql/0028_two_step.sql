-- Two-step sign-in for Admins (session 8 step 9; A-4, NFR S10; docs/session-8-overnight-plan.md).
--
-- django-otp's device tables stay OUTSIDE row-level security and are not audited, like core_accounttoken (0026): both
-- steps of an Admin's sign-in run before the database knows who is asking, and the rows are secrets (TOTP keys and
-- recovery codes, stored by django-otp in plain text; backups contain them, a recorded limitation). What protects
-- them is these grants, the web role being the app's only login, and parameterized queries (D42).
--  * envdb_web: set up a device (INSERT), confirm it and record throttling and drift (UPDATE), replace an unconfirmed
--    one (DELETE); recovery codes are added at setup and deleted as they are used.
--  * envdb_import, envdb_readonly: nothing. envdb_backup: SELECT, from the default privileges.
GRANT SELECT, INSERT, UPDATE, DELETE ON otp_totp_totpdevice, otp_static_staticdevice TO envdb_web;
GRANT SELECT, INSERT, DELETE ON otp_static_statictoken TO envdb_web;

-- After the password step the visitor is still Public, and Public can't read anyone's memberships (0009), so the
-- sign-in page can't tell whether the person needs a second step. This answers exactly that, for an active user, and
-- nothing else. SECURITY DEFINER, owned by envdb_definer like app_role() (0006), which already reads memberships
-- through its definer_read policy.
CREATE FUNCTION public.app_user_is_admin(p_user_id bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1
    FROM public.auth_user u
    JOIN public.auth_user_groups ug ON ug.user_id = u.id
    JOIN public.auth_group g ON g.id = ug.group_id
    WHERE u.id = p_user_id AND u.is_active AND g.name = 'Admin')
$$;

-- The sign-in page only. Done before the ownership change, as in 0006 and 0025.
REVOKE EXECUTE ON FUNCTION public.app_user_is_admin(bigint) FROM PUBLIC;
GRANT  EXECUTE ON FUNCTION public.app_user_is_admin(bigint) TO envdb_web;

GRANT CREATE ON SCHEMA public TO envdb_definer;
ALTER FUNCTION public.app_user_is_admin(bigint) OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
