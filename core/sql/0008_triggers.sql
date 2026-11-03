-- Data-integrity triggers (design.md B). Messages start with "envdb:" so the UI can translate them;
-- the SQLSTATE says what kind of refusal it is (23514 bad data, 23001 protected record).

-- site.locality_id is a deliberate denormalisation (fast RLS). The database, not the client, decides it:
-- the deepest town whose boundary covers the point. ST_Covers (not ST_Contains) so a point exactly on a
-- boundary still counts. A point outside every town is refused. Runs on every write so a plain
-- UPDATE cannot set locality_id by hand, and before the RLS WITH CHECK looks at the row.
CREATE FUNCTION site_set_locality() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE loc bigint;
BEGIN
    SELECT l.id INTO loc FROM core_locality l
    WHERE l.level = 'town' AND ST_Covers(l.boundary, NEW.location)
    ORDER BY l.id LIMIT 1;
    IF loc IS NULL THEN
        RAISE EXCEPTION 'envdb: the site location is outside every town in the database'
            USING ERRCODE = 'check_violation';
    END IF;
    NEW.locality_id := loc;
    RETURN NEW;
END $$;
CREATE TRIGGER site_set_locality BEFORE INSERT OR UPDATE ON core_site
    FOR EACH ROW EXECUTE FUNCTION site_set_locality();

-- A reading must fall inside its parameter's plausible range (US-14).
CREATE FUNCTION observation_check_range() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p core_parameter%ROWTYPE;
BEGIN
    SELECT * INTO p FROM core_parameter WHERE id = NEW.parameter_id;
    IF NOT FOUND OR NEW.value < p.plausible_min OR NEW.value > p.plausible_max THEN
        RAISE EXCEPTION 'envdb: value % is outside the plausible range % to % for %',
            NEW.value, p.plausible_min, p.plausible_max, p.name USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER observation_check_range BEFORE INSERT OR UPDATE OF value, parameter_id ON core_observation
    FOR EACH ROW EXECUTE FUNCTION observation_check_range();

-- Who reviewed and when is stamped by the database from the acting user, never taken from the client.
CREATE FUNCTION observation_stamp_review() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status = 'provisional' THEN
            NEW.reviewed_by_id := NULL; NEW.reviewed_at := NULL;
        ELSE
            NEW.reviewed_by_id := app_user_id(); NEW.reviewed_at := now();
        END IF;
    ELSIF NEW.status IS DISTINCT FROM OLD.status THEN
        NEW.reviewed_by_id := app_user_id(); NEW.reviewed_at := now();
    ELSE
        NEW.reviewed_by_id := OLD.reviewed_by_id; NEW.reviewed_at := OLD.reviewed_at;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER observation_stamp_review BEFORE INSERT OR UPDATE ON core_observation
    FOR EACH ROW EXECUTE FUNCTION observation_stamp_review();

-- D30: validated data is rejected, never deleted. A trigger, not a privilege, so it also stops
-- roles that hold DELETE (import, migrator, a superuser).
CREATE FUNCTION observation_block_validated_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'validated' THEN
        RAISE EXCEPTION 'envdb: a validated observation cannot be deleted; reject it instead'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN OLD;
END $$;
CREATE TRIGGER observation_block_validated_delete BEFORE DELETE ON core_observation
    FOR EACH ROW EXECUTE FUNCTION observation_block_validated_delete();

-- US-19: the system must always keep one active Admin. SECURITY DEFINER so the count is not limited by
-- the acting user's own RLS view. Covers removing the membership, moving it, deactivating or deleting the user.
CREATE FUNCTION protect_last_admin() RETURNS trigger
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
CREATE TRIGGER protect_last_admin BEFORE DELETE OR UPDATE OF user_id, group_id ON auth_user_groups
    FOR EACH ROW EXECUTE FUNCTION protect_last_admin();
CREATE TRIGGER protect_last_admin_active BEFORE UPDATE OF is_active ON auth_user
    FOR EACH ROW EXECUTE FUNCTION protect_last_admin();
CREATE TRIGGER protect_last_admin_delete BEFORE DELETE ON auth_user
    FOR EACH ROW EXECUTE FUNCTION protect_last_admin();

REVOKE EXECUTE ON FUNCTION protect_last_admin() FROM PUBLIC;
GRANT CREATE ON SCHEMA public TO envdb_definer;
ALTER FUNCTION protect_last_admin() OWNER TO envdb_definer;
REVOKE CREATE ON SCHEMA public FROM envdb_definer;
