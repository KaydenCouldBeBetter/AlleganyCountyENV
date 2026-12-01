-- protect_last_admin as in 0008, without the lock.
GRANT CREATE ON SCHEMA public TO envdb_definer;
SET LOCAL ROLE envdb_definer;
CREATE OR REPLACE FUNCTION public.protect_last_admin() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    admin_gid bigint := (SELECT id FROM public.auth_group WHERE name = 'Admin');
    uid bigint;
    others bigint;
BEGIN
    IF TG_TABLE_NAME = 'auth_user_groups' THEN
        IF OLD.group_id IS DISTINCT FROM admin_gid THEN RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END; END IF;
        IF TG_OP = 'UPDATE' AND NEW.group_id = OLD.group_id AND NEW.user_id = OLD.user_id THEN RETURN NEW; END IF;
        uid := OLD.user_id;
    ELSIF TG_OP = 'DELETE' THEN
        uid := OLD.id;
    ELSE  -- auth_user UPDATE OF is_active
        IF NOT (OLD.is_active AND NOT NEW.is_active) THEN RETURN NEW; END IF;
        uid := OLD.id;
    END IF;
    -- Only an active Admin can be the "last" one.
    IF NOT EXISTS (SELECT 1 FROM public.auth_user u JOIN public.auth_user_groups ug ON ug.user_id = u.id
                   WHERE u.id = uid AND u.is_active AND ug.group_id = admin_gid) THEN
        RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
    END IF;
    SELECT count(*) INTO others FROM public.auth_user u JOIN public.auth_user_groups ug ON ug.user_id = u.id
    WHERE u.is_active AND ug.group_id = admin_gid AND u.id <> uid;
    IF others = 0 THEN
        RAISE EXCEPTION 'envdb: the last active Admin cannot be removed or deactivated'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
SET LOCAL ROLE envdb_owner;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
