DROP FUNCTION public.app_localities();
DROP FUNCTION public.app_role();
DROP FUNCTION public.app_user_id();
REVOKE SELECT ON auth_user, auth_group, auth_user_groups, core_stewardassignment, core_locality FROM envdb_definer;
-- The groups are left in place: users may already belong to them.
