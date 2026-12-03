-- Read-only release gate; run on each rehearsal database as well as a fresh one.
DO $$
BEGIN
    IF current_setting('server_version_num')::int < 180007 THEN
        RAISE EXCEPTION 'H2: PostgreSQL 18.7 or newer is required';
    END IF;
    IF postgis_lib_version() <> split_part(postgis_scripts_installed(), ' ', 1) THEN
        RAISE EXCEPTION 'PostGIS extension SQL must match the installed library';
    END IF;
END $$;
SELECT version(), postgis_full_version();
