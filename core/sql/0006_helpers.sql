-- Identity helpers used by every RLS policy (design.md D, D37, D40).
--
-- They are SECURITY DEFINER because they read auth_user_groups and steward_assignment, which are
-- themselves under forced RLS (and the auth_user_groups policies call app_role(): run as the caller
-- this would recurse). They are owned by envdb_definer, a NOLOGIN role WITHOUT BYPASSRLS, so the
-- definer can see only what narrow policies (0009) grant it. They must not be owned by envdb_owner:
-- the owner has no policy at all (D41), so the helpers would see zero rows and everyone would
-- silently become Public.
--
-- Each function pins search_path (no object hijacking through a caller's schema) and is executable
-- only by the roles that evaluate policies.

-- Django groups the role logic keys on.
INSERT INTO auth_group (name) VALUES ('Analyst'), ('Steward'), ('Admin') ON CONFLICT (name) DO NOTHING;

GRANT SELECT ON auth_user, auth_group, auth_user_groups, core_stewardassignment, core_locality TO envdb_definer;

-- The signed-in user, or NULL. Blank, non-numeric, unknown and inactive all mean "nobody" (fail closed).
CREATE FUNCTION public.app_user_id() RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT u.id
  FROM public.auth_user u
  WHERE u.is_active
    AND u.id = CASE WHEN current_setting('app.user_id', true) ~ '^[0-9]{1,18}$'
                    THEN current_setting('app.user_id', true)::bigint END
$$;

-- admin > steward > analyst > public, from the user's Django groups.
CREATE FUNCTION public.app_role() RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT CASE
    WHEN public.app_user_id() IS NULL THEN 'public'
    WHEN g.names && ARRAY['Admin']   THEN 'admin'
    WHEN g.names && ARRAY['Steward'] THEN 'steward'
    WHEN g.names && ARRAY['Analyst'] THEN 'analyst'
    ELSE 'public'
  END
  FROM (SELECT coalesce(array_agg(gr.name::text), '{}') AS names
        FROM public.auth_user_groups ug
        JOIN public.auth_group gr ON gr.id = ug.group_id
        WHERE ug.user_id = public.app_user_id()) g
$$;

-- A Steward's localities; a county assignment includes every town under it. Empty for everyone else.
CREATE FUNCTION public.app_localities() RETURNS bigint[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT coalesce(array_agg(l.id), '{}')
  FROM public.core_locality l
  WHERE public.app_role() = 'steward'
    AND (l.id IN (SELECT sa.locality_id FROM public.core_stewardassignment sa WHERE sa.user_id = public.app_user_id())
         OR l.parent_id IN (SELECT sa.locality_id FROM public.core_stewardassignment sa WHERE sa.user_id = public.app_user_id()))
$$;

-- Roles whose queries evaluate policies or fire the data triggers need EXECUTE; nobody else does. (Done before the ownership
-- change: once the definer owns the functions, the owner can no longer alter their privileges.)
REVOKE EXECUTE ON FUNCTION public.app_user_id(), public.app_role(), public.app_localities() FROM PUBLIC;
GRANT  EXECUTE ON FUNCTION public.app_user_id(), public.app_role(), public.app_localities()
  TO envdb_web, envdb_import, envdb_readonly, envdb_migrator, envdb_definer;

-- Hand ownership to the definer. It needs CREATE on the schema only for the duration of the ALTER.
GRANT CREATE ON SCHEMA public TO envdb_definer;
ALTER FUNCTION public.app_user_id()    OWNER TO envdb_definer;
ALTER FUNCTION public.app_role()       OWNER TO envdb_definer;
ALTER FUNCTION public.app_localities() OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
