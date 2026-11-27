# Database security (Phase 5, step 5)

Enforcement lives in PostgreSQL; Django hides and filters for convenience only. Source rules:
`allegany-env-ui/docs/design.md` D, `requirements.md` section 6, decisions D11–D14, D26, D30, D34–D42.
Hand-written SQL: `core/sql/0006…0009` (each with a `_reverse.sql`), loaded by `core/sqlfiles.py`.

## 1. How identity reaches the database
1. `DatabaseIdentityMiddleware` (`core/middleware.py`, right after `AuthenticationMiddleware`) opens a transaction and runs `set_config('app.user_id', <id or ''>, true)`: transaction-local, always set.
2. `app_user_id()` returns that id only if the user exists and is active, else NULL. `app_role()` derives `admin > steward > analyst > public` from Django groups. `app_localities()` returns a Steward's assignments plus the towns under any county assignment.
3. Missing, blank, non-numeric, unknown or inactive identity = Public. Everything fails closed.

## 2. Policy matrix (table × role × operation)
R read, I insert, U update, D delete. "own" = rows where `user_id` is the signed-in user. ★ = my proposal (not in the design documents).

| Table | Public | Analyst | Steward | Admin | `envdb_import` | `envdb_readonly` |
|---|---|---|---|---|---|---|
| observation | R validated | R validated + provisional | R as Analyst + rejected in own localities; I/U in own localities | R/I/U all | R all; I provisional or validated (with its run); U rows still its own (provisional, or validated by the importer); never rejected ★ (0014) | R validated |
| observation DELETE | nobody has the grant; trigger refuses validated rows for every role |
| observation_qualifier ★ | follows observation | same | I/U for own localities | all | R; I/D on observations the importer may still update (0014) | R (follows observation) |
| site, well/spill/remediation detail | R | R | R; I/U in own localities (checked after `site_set_locality`) | R/I/U | R/I/U | R |
| locality, data_source, unit, parameter, water_class, standard, site_type, qualifier | R | R | R | R/I/U/D | R | R |
| saved_comparison, saved_comparison_locality, watch | — | own | own | **own only** | — | — |
| notification | — | R/U(read_at)/D own | same | same | — | — |
| export_log | — | I own (role must match), R own | same | I own, R all | — | — |
| steward_assignment | — | — | R own | R/I/U/D | — | — |
| auth_user_groups | I Analyst membership only | R own | R own | R/I/D all | — | — |
| import_run ★ | — (date of the latest succeeded run per source only, via `source_last_retrieved`, 0025) | same | R own or own localities; I/U own | all | R/I/U | — (same function) |
| backup_log ★ | — | — | — | R/I/U | — | — |
| audit.audit_log | — | — | — | R | — | — |

**Importer's own rows (0014, D54–D56):** an observation belongs to the importer while it is provisional, or validated with `import_run_id` set and `reviewed_by_id` NULL (USGS approval). `observation_stamp_review` sets `reviewed_by` to the acting web user on any status change, so once a Steward or Admin validates or rejects a row, re-runs can no longer change it or its flags. This replaced the session-3 rule "import may only write provisional observations". Limitation: a status change made directly in SQL by the migrator or a superuser also leaves `reviewed_by` NULL, so only the web UI and the importer should change status.

**Water classes set by the WQP importer (0022, D73):** `envdb_import` may update `core_site` (matrix row above), which includes `water_class` and `water_class_citation`. The WQP loader sets them only on a site that has none, so a Steward's classification (US-16) survives re-runs. That rule is in the loader (`core/importers/wqp_loader.py`, covered by `core/tests/test_import_wqp.py`), **not** in a database policy: the database would let the import role change a class. This is accepted because the import role runs only from the command line (no web user can reach it) and the audit log records every class change with `db_role = envdb_import`. The database still enforces that a class always comes with a citation (`site_water_class_needs_citation`).

**Censored readings (0023, D76):** `analysis.censored_observation` reads `core_observationqualifier` under the caller's row-level security. A reading's flags are visible to exactly those who may see the reading (`read_follows_observation`, `readonly_read`), so Public, Analysts, Stewards and `envdb_readonly` get the same verdict for the same reading (tested in `tests/analysis/test_standards.py`).

`envdb_owner`: no policy on any table (D41), so it sees nothing. `envdb_migrator`: one permissive policy per table (data migrations only). `envdb_backup`: BYPASSRLS, SELECT only. `envdb_readonly`: exactly what Public sees (D50, `core/sql/0011_analysis.sql`): `readonly_read` on places, sites and reference data, `readonly_validated` on observations; no access to people or logs. Its policies do not call `app_role()`, so setting `app.user_id` changes nothing for it. `envdb_definer`: narrow read policies on `auth_user_groups`, `steward_assignment`, `core_locality`, insert-only on the audit log.
Django infrastructure tables (`django_session`, `auth_user`, `auth_group`, …) are deliberately outside RLS.

## 3. Functions and triggers
| Object | What it does and why |
|---|---|
| `app_user_id()`, `app_role()`, `app_localities()` | SECURITY DEFINER, owner `envdb_definer`, `search_path = pg_catalog, public, pg_temp`, EXECUTE only for roles that evaluate policies. Called as `(SELECT …)` so PostgreSQL evaluates them once per query (D40). |
| `series_last_reported(site_ids)` | SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for `envdb_web` and `envdb_readonly` only. Returns (site, parameter, last date) for the P-03 "Live" badge (D62): the only thing Public learns about provisional readings is that one exists on a date. The definer reads observations through its own policy `definer_last_reported` (status <> 'rejected'), and needs nothing on `core_site` because the caller passes the site ids. Migration 0015; tested in `tests/security/test_series_last_reported.py`. |
| `source_last_retrieved(source_ids)` | SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for `envdb_web` and `envdb_readonly` only. Returns (data source, local date of its latest **succeeded** import run) for "retrieved <date>" on the site pages (D81, 0025); import runs themselves stay staff-only. The definer reads import runs through its own policy `definer_last_retrieved` (succeeded only) and a **column** grant on `data_source_id`, `status` and `finished_at` alone, so not even a mistake in the function could expose an error message, a row count or who ran an import (tested in `tests/security/test_source_last_retrieved.py`). |
| `site_set_locality` | BEFORE INSERT/UPDATE on site: sets `locality_id` from `ST_Covers` on the town polygons; refuses a point outside every town (23514). The Steward's RLS check then sees the trigger's value. |
| `observation_check_range` | Refuses a value outside the parameter's plausible range (23514). |
| `observation_stamp_review` | Stamps `reviewed_by` / `reviewed_at` from `app_user_id()` when status changes; the client cannot forge them. |
| `observation_block_validated_delete` | Refuses deleting a validated observation for every role (23001, D30). |
| `protect_last_admin` | Refuses removing, moving, deactivating or deleting the last active Admin (23001, US-19). |
| `audit.log_change()` | AFTER ROW on 18 tables; writes user, effective role, table, pk, old/new JSON. Never copies `password`; skips changes that only touch `last_login`/`password`. |
| `audit.block_modify()` | BEFORE UPDATE/DELETE row trigger and BEFORE TRUNCATE statement trigger on the audit log (23001). |

## 4. Trap resolutions
1. **DEFINER under FORCE RLS:** a dedicated NOLOGIN `envdb_definer` (not BYPASSRLS, so "BYPASSRLS = backup only" still holds) owns the helpers and `log_change()`; narrow policies give it only what it needs. The owner may switch to it to hand over ownership but does not inherit its policies (`INHERIT FALSE`). Created in `db/init/01-roles-schemas.sh` (fresh volume) and `db/bootstrap/definer-role.sql` (existing volume).
2. **Policies follow `current_user`:** migrations run as `envdb_owner` (DDL). Data migrations and seeds must drop to `envdb_migrator` (`SET LOCAL ROLE NONE`) to match its permissive policy. Seed 0005 predates RLS. Tested.
3. **ATOMIC_REQUESTS vs middleware:** the middleware opens its own transaction around everything downstream and materialises streaming bodies inside it; `ATOMIC_REQUESTS=True` is also on.
4. **Django tables before identity:** outside RLS; sign-in and session load tested under `envdb_web`.
5. **Vacuous tests:** tests run as `envdb_web` via `SET LOCAL ROLE`; guard tests assert not superuser, no BYPASSRLS, not owner; a catalog test requires ENABLE + FORCE on every table.
6. **Wrong-reason refusals:** every negative test asserts SQLSTATE and message fragment (`assertDbError`).
7. **TRUNCATE:** statement trigger plus revoked privileges.
8. **Secrets in audit:** stripped; tested.
9. **RETURNING / upserts need SELECT visibility** (found while writing policies); duplicate-key errors can reveal that an invisible row exists (accepted).
10. **Non-web writers in audit:** imports and migrations have `user_id` NULL; `db_role` shows the effective role.
11. **Inactive users in owner-only tables:** `app_user_id()` is NULL for them.

## 5. Limitations
- **D42:** RLS guards against application bugs, not full compromise of the web role. The web role can still UPDATE `auth_user` (password, `is_active`, `is_staff`); role comes from groups, so `is_staff` is not privilege, but a hostile web role could reset a password. Parameterized queries remain essential.
- **The owner (or a superuser) can disable triggers, drop the audit table or change grants.** Nothing in-database prevents that; it is controlled by keeping `envdb_owner` NOLOGIN and the migrator credential private.
- The web role has no DELETE on observation, site, auth_user; self-removal of an Analyst membership is Admin-only (deactivate instead).
- Password changes are not logged (the field is never copied).

## 6. SQLSTATEs and messages the UI should translate
| SQLSTATE | Meaning | Message starts with |
|---|---|---|
| 42501 | RLS or privilege refusal ("not allowed") | `new row violates row-level security policy` / `permission denied` |
| 23514 | bad data | `envdb: value … plausible range`, `envdb: the site location is outside every town`, CHECK names (`observation_reject_needs_reason`) |
| 23001 | protected record | `envdb: a validated observation cannot be deleted`, `envdb: the last active Admin…`, `envdb: the audit log is append-only` |
| 23P01 | overlapping standard dates | `standard_no_overlap` |

## 7. Running the tests
```
# db container up, .env present (it provides the Postgres superuser password the tests use for SET ROLE)
.venv/bin/python manage.py test tests core
```
Tests run in a separate database, `<POSTGRES_DB>_test` (`envdb_test`), never in the working database, so they can assert exact row counts while real data (towns, sites, observations) sits in `envdb`. No role has CREATEDB (NFR S5), so Django cannot create a throwaway database; the standing test database is created by the Postgres superuser instead:
- **Fresh volume:** `db/init/01-roles-schemas.sh` creates it, running `db/init/sql/database.sql` against both databases.
- **Existing volume:** run once, `bash db/bootstrap/test-database.sh` (also run `db/bootstrap/definer-role.sql` first if the volume predates it).

`manage.py test` switches every database alias to the test database (`config/settings.py`), migrates it automatically (`config/test_runner.py`; a no-op when current, so each run also proves the migrations build from nothing), and refuses to start if any alias still points at a non-`_test` database. Every test rolls back, so the test database stays empty between runs apart from migration seed data. Run `manage.py migrate --database=migrator` for the working database as usual; tests do not do that.

## 8. Demo snippets (run as the superuser in psql, inside `BEGIN; … ROLLBACK;`)
```sql
-- Public sees only validated rows
BEGIN; SET LOCAL ROLE envdb_web; SELECT set_config('app.user_id','',true);
SELECT status, count(*) FROM core_observation GROUP BY 1; ROLLBACK;

-- A Steward is refused outside their town (SQLSTATE 42501)
BEGIN; SET LOCAL ROLE envdb_web; SELECT set_config('app.user_id','<steward id>',true);
UPDATE core_observation SET value = value WHERE site_id = <site in another town>;   -- 0 rows
INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, status, reject_reason, entered_by_id)
VALUES (<other-town site>, 1, now(), 1, 1, 'provisional', '', <steward id>); ROLLBACK;  -- RLS refusal

-- The owner sees nothing (D41)
BEGIN; SET LOCAL ROLE envdb_owner; SELECT count(*) FROM core_observation; ROLLBACK;     -- 0

-- Nobody edits the audit log
BEGIN; SET LOCAL ROLE envdb_migrator; DELETE FROM audit.audit_log; ROLLBACK;             -- permission denied
```
