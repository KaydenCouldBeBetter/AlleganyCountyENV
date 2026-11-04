# Session 3 progress: security

**Status:** layers 1–5 implemented and tested (99 tests pass: `manage.py test tests core`); `docs/security.md` written. The fresh-volume run (`docker compose down -v` → up → migrate → test) was not possible in that session (no Docker access); **done Nov 4, 2026** (see `docs/session-4-progress.md`).

## Decisions made (all approved at the checkpoint unless noted)
- `envdb_definer` NOLOGIN, NOBYPASSRLS owns DEFINER functions; narrow policies.
- Root `docs/` created for the new docs (existing UI docs stay in `allegany-env-ui/docs/`).
- Test-only DB alias `superuser` (`.env` Postgres superuser) lets tests `SET LOCAL ROLE envdb_web`.
- Stricter choices noted: import may only insert/update provisional observations; no DELETE grant on site or auth_user; Analyst membership removal is Admin-only; `export_log.role` must equal the caller's role.
- Test adjustments made after first run (not to the access table): several negative tests hit a missing grant (42501) before reaching the trigger or policy they were meant to show; they now assert the grant refusal and test the trigger via a role that can reach it.

## For later sessions
- Admin audit-log page (US-22) and the S-06 history override are not built. Read `AuditLog` (unmanaged model, `core/models.py`); only Admins see rows.
- UI error translation: see the SQLSTATE table in `docs/security.md` section 6 (heuristic 9).
- New tables need: RLS ENABLE+FORCE, policies, an entry in `tests/security/tables.py`, and a `migrator_all` policy; the catalog tests fail otherwise.
- Data migrations must `SET LOCAL ROLE NONE` (migrator) before touching RLS tables.
- `notify_exceedance` must insert notifications as a definer-owned function; web has no INSERT on `core_notification`.
- `envdb_readonly` has no table grants yet; analysis views (`security_invoker`) will need grants and policies for it.
- Registration: self-registration inserts `auth_user` and an Analyst `auth_user_groups` row as an anonymous request (allowed by design); `user.groups.add` uses ON CONFLICT DO NOTHING, which works under RLS.
- Docker group access or a manual fresh-volume run is still needed for the definition-of-done check; the existing dev volume got `db/bootstrap/definer-role.sql` applied manually.
