-- Cluster-wide roles (design.md section B). Roles belong to the whole server, not to one database,
-- so this runs exactly once per volume, from db/init/01-roles-schemas.sh. Needs the psql variables
-- migrator_pw, web_pw, import_pw, readonly_pw and backup_pw.
--
-- None is a superuser (NFR S5); only backup bypasses RLS (pg_dump must see every row).
CREATE ROLE envdb_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_migrator LOGIN PASSWORD :'migrator_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS IN ROLE envdb_owner;
CREATE ROLE envdb_web      LOGIN PASSWORD :'web_pw'      NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_import   LOGIN PASSWORD :'import_pw'   NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_readonly LOGIN PASSWORD :'readonly_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE envdb_backup   LOGIN PASSWORD :'backup_pw'   NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS;
-- Owns the SECURITY DEFINER functions (RLS helpers, audit trigger). NOLOGIN, NOBYPASSRLS: it only sees
-- what narrow policies give it. The owner may switch to it (to hand over function ownership) but
-- does not inherit its policies (D41). Same statements as db/bootstrap/definer-role.sql.
CREATE ROLE envdb_definer  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
GRANT envdb_definer TO envdb_owner WITH INHERIT FALSE, SET TRUE;
