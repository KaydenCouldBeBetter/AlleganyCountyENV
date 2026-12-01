-- US-19: always one active Admin, even when two Admins act at the same moment. protect_last_admin (0008) counted the
-- other Admins without a lock, so two Admins who demoted each other at once each still counted the other: both saves
-- went through and nobody was left (reproduced Nov 30, 2026; docs/session-11-staff-users.md). Only the lock is new.
--
-- The function belongs to envdb_definer, so the definer replaces it: its owner, privileges and triggers stay as they
-- are. The definer may create in the schema only while this runs (as in 0008).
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
    -- One removal at a time, until its transaction ends. In READ COMMITTED the count below sees everything committed
    -- before it starts, so after waiting it sees the other removal.
    PERFORM pg_advisory_xact_lock(hashtext('envdb:last_admin'));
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
