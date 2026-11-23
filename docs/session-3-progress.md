# Session 3 progress: security

**Status:** layers 1–5 implemented and tested (99 tests pass: `manage.py test tests core`); `docs/security.md` written. The fresh-volume run (`docker compose down -v` → up → migrate → test) was not possible in that session (no Docker access); **done Nov 4, 2026** on the Fedora machine (see `docs/session-4-progress.md`), and re-confirmed on a macOS (Apple Silicon) machine.

## Decisions made (all approved at the checkpoint unless noted)
- `envdb_definer` NOLOGIN, NOBYPASSRLS owns DEFINER functions; narrow policies.
- Root `docs/` created for the new docs (existing UI docs stay in `allegany-env-ui/docs/`).
- Test-only DB alias `superuser` (`.env` Postgres superuser) lets tests `SET LOCAL ROLE envdb_web`.
- Stricter choices noted: import may only insert/update provisional observations; no DELETE grant on site or auth_user; Analyst membership removal is Admin-only; `export_log.role` must equal the caller's role.
- Test adjustments made after first run (not to the access table): several negative tests hit a missing grant (42501) before reaching the trigger or policy they were meant to show; they now assert the grant refusal and test the trigger via a role that can reach it.

## For later sessions
- Admin audit-log page (US-22, S-16) is built: `/staff/core/auditlog/`, `AuditLogAdmin` in `core/admin.py`, display helpers in `core/audit_display.py`, tests in `tests/security/test_audit_page.py`. The docs said `/staff/audit/auditlog/`; it is `/staff/core/auditlog/` because the model lives in `core` (docs updated). The S-06 history override is not built; reuse `changed_fields()` from `core/audit_display.py` (struck-through old / bold new).
- Staff site: the admin is mounted at `/staff/` and restyled by `templates/admin/base.html` + `base_site.html` and `static/css/` (copies of the design-system `tokens.css` / `bundle.css`; re-copy when they change). `admin-theme.css` deliberately skips the README's `--accent` mapping, which would turn links yellow.
- **Open: `is_staff`.** Django's admin only admits users with `is_staff=True`, but roles come from groups and nothing sets `is_staff` for Stewards/Admins yet. Decide: set it from group membership, or use a custom `AdminSite.has_permission`. Until then a promoted user gets a 403 at `/staff/`.
- Audit page limits: no grouping of import batches (the mockup's "412 rows (import #215)"); Django's page count runs `COUNT(*)` on the filtered log, so use an estimated count if the log gets large.
- UI error translation: see the SQLSTATE table in `docs/security.md` section 6 (heuristic 9).
- New tables need: RLS ENABLE+FORCE, policies, an entry in `tests/security/tables.py`, and a `migrator_all` policy; the catalog tests fail otherwise.
- Data migrations must `SET LOCAL ROLE NONE` (migrator) before touching RLS tables.
- `notify_exceedance` must insert notifications as a definer-owned function; web has no INSERT on `core_notification`.
- ~~`envdb_readonly` has no table grants yet~~ Done in session 5: Public-level access through its own policies (D50, `docs/analysis.md`).
- Registration: self-registration inserts `auth_user` and an Analyst `auth_user_groups` row as an anonymous request (allowed by design); `user.groups.add` uses ON CONFLICT DO NOTHING, which works under RLS.

## Local setup notes
- Apple Silicon: `postgis/postgis` has no arm64 image. Set `POSTGIS_IMAGE=imresamu/postgis:18-3.6` in `.env` (community multi-arch rebuild; `docker-compose.yml` falls back to the official image).
- macOS/Homebrew: `brew install gdal`, then set `GDAL_LIBRARY_PATH` / `GEOS_LIBRARY_PATH` in `.env` (see `.env.example`). Linux needs neither.
