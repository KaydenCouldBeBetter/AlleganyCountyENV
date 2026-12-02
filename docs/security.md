# Database security (Phase 5, step 5; accounts added in session 8)

Enforcement lives in PostgreSQL; Django hides and filters for convenience only. Accounts, sign-in, two-step sign-in and
the staff site are sections 9 to 12. Source rules:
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
| observation | R validated | R validated + provisional | R as Analyst + rejected in own localities; I/U in own localities | R/I/U all | R all; I provisional or validated (with its run); U rows still its own (provisional, or validated by the importer), never one a person corrected (0032); never rejected ★ (0014) | R validated, without the correction columns (0032) |
| observation, for Stewards and Admins (0032) | U only `value`, `status`, `reject_reason` and `correction_reason` (column grants). I only a provisional reading, entered by the person signed in, with no import run or source record id |
| observation DELETE | nobody has the grant; trigger refuses validated rows for every role |
| observation_qualifier ★ | follows observation | same | I/U for own localities | all | R; I/D on observations the importer may still update (0014, 0032) | R (follows observation) |
| site, well/spill/remediation detail | R | R | R; I/U in own localities (checked after `site_set_locality`) | R/I/U | R/I/U | R |
| locality, data_source, unit, parameter, water_class, standard, site_type, qualifier | R | R | R | R/I/U/D | R | R |
| saved_comparison, saved_comparison_locality, watch | — | own | own | **own only** | — | — |
| notification | — | R/U(read_at)/D own | same | same | — | — |
| export_log | — | I own (role must match), R own | same | I own, R all | — | — |
| steward_assignment | — | — | R own | R/I/U/D | — | — |
| auth_user_groups | I Analyst membership only | R own | R own | R/I/D all | — | — |
| import_run ★ | — (date of the latest succeeded run per source only, via `source_last_retrieved`, 0025) | same | R own or own localities | R all | R/I/U | — (same function) |
| import_run, web role (0034, D119) | read only, for every role: 0009's insert and update policies and grants are gone. No page used them, and the public "last retrieved" dates come from this table |
| import_request (0034, D118) | — | — | R own or own localities; I if assigned the county itself | R/I all | R; U only `status`, `started_at`, `finished_at`, `import_run_id` and `error_message` | — |
| import_request, adding one | The web role may insert only `importer`, `locality_id` and `requested_by_id` (column grants), for a county and as the person signed in. Being assigned every town isn't enough. The import role can't add a request, or change who asked or what for. Only one request per importer and county can be waiting or running (unique index). Neither role can delete one. Not audited: like the export log, the table is the record |
| backup_log ★ | — | — | — | R/I/U | — | — |
| audit.audit_log | — | — | — | R | — | — |

**Importer's own rows (0014, 0032, D54–D56, D112):** unless a person has corrected it, an observation belongs to the importer while it is provisional, or validated with `import_run_id` set and `reviewed_by_id` NULL (USGS approval). `observation_stamp_review` sets `reviewed_by` to the acting web user on any status change, so once a Steward or Admin validates or rejects a row, re-runs can no longer change it or its flags. This replaced the session-3 rule "import may only write provisional observations". Limitation: a status change made directly in SQL by the migrator or a superuser also leaves `reviewed_by` NULL, so only the web UI and the importer should change status.

**Water classes set by the WQP importer (0022, D73):** `envdb_import` may update `core_site` (matrix row above), which includes `water_class` and `water_class_citation`. The WQP loader sets them only on a site that has none, so a Steward's classification (US-16) survives re-runs. That rule is in the loader (`core/importers/wqp_loader.py`, covered by `core/tests/test_import_wqp.py`), **not** in a database policy: the database would let the import role change a class. This is accepted because web requests never use the import role (section 14) and the audit log records every class change with `db_role = envdb_import`. Since S-09, staff can ask for this import, but a request passes the importer only its source and county. The download client is fixed in the code, and the classes come from `core/importers/water_classes.py`, so a request can't choose a class or a site. The database still enforces that a class always comes with a citation (`site_water_class_needs_citation`).

**Censored readings (0023, D76):** `analysis.censored_observation` reads `core_observationqualifier` under the caller's row-level security. A reading's flags are visible to exactly those who may see the reading (`read_follows_observation`, `readonly_read`), so Public, Analysts, Stewards and `envdb_readonly` get the same verdict for the same reading (tested in `tests/analysis/test_standards.py`).

`envdb_owner`: no policy on any table (D41), so it sees nothing. `envdb_migrator`: one permissive policy per table (data migrations only). `envdb_backup`: BYPASSRLS, SELECT only. `envdb_readonly`: exactly what Public sees (D50, `core/sql/0011_analysis.sql`): `readonly_read` on places, sites and reference data, `readonly_validated` on observations (by named column since 0032, without the correction columns); no access to people or logs. Its policies do not call `app_role()`, so setting `app.user_id` changes nothing for it. `envdb_definer`: narrow read policies on `auth_user_groups`, `steward_assignment`, `core_locality`, insert-only on the audit log.
Django infrastructure tables (`django_session`, `auth_user`, `auth_group`, …) are deliberately outside RLS. So for `auth_user` and `core_account`, the staff site's role check is the only check on who is asking; the database only protects the last Admin (section 12).

## 3. Functions and triggers
| Object | What it does and why |
|---|---|
| `app_user_id()`, `app_role()`, `app_localities()` | SECURITY DEFINER, owner `envdb_definer`, `search_path = pg_catalog, public, pg_temp`, EXECUTE only for roles that evaluate policies. Called as `(SELECT …)` so PostgreSQL evaluates them once per query (D40). |
| `series_last_reported(site_ids)` | SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for `envdb_web` and `envdb_readonly` only. Returns (site, parameter, last date) for the P-03 "Live" badge (D62): the only thing Public learns about provisional readings is that one exists on a date. The definer reads observations through its own policy `definer_last_reported` (status <> 'rejected'), and needs nothing on `core_site` because the caller passes the site ids. Migration 0015; tested in `tests/security/test_series_last_reported.py`. |
| `source_last_retrieved(source_ids)` | SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for `envdb_web` and `envdb_readonly` only. Returns (data source, local date of its latest **succeeded** import run) for "retrieved <date>" on the site pages (D81, 0025); import runs themselves stay staff-only. The definer reads import runs through its own policy `definer_last_retrieved` (succeeded only) and a **column** grant on `data_source_id`, `status` and `finished_at` alone, so not even a mistake in the function could expose an error message, a row count or who ran an import (tested in `tests/security/test_source_last_retrieved.py`). |
| `import_run_dates(run_ids)` | SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for `envdb_web` only (0029, D98). Returns (import run, local date it finished) for **succeeded** runs only, for the `retrieved` column of an Analyst's CSV export (A-07). It reuses 0025's policy `definer_last_retrieved` and adds a column grant on `id` alone; run ids are already on each reading. Tested in `tests/security/test_import_run_dates.py`. |
| `app_user_is_admin(user_id)` | SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for `envdb_web` only (0028). After an Admin's password the visitor is still Public and cannot read memberships, so the sign-in page asks this one yes/no (active and in the Admin group) to know a second step is due (section 11). |
| `site_set_locality` | BEFORE INSERT/UPDATE on site: sets `locality_id` from `ST_Covers` on the town polygons; refuses a point outside every town (23514). The Steward's RLS check then sees the trigger's value. |
| `observation_check_range` | Refuses a value outside the parameter's plausible range (23514). |
| `observation_stamp_review` | Stamps `reviewed_by` / `reviewed_at` from `app_user_id()` when status changes; the client cannot forge them. |
| `observation_stamp_correction` (0032) | When a person (`app_user_id()`) changes a value, requires a reason of at least 10 characters that differs from the last one (23514), and sets `corrected_by` and `corrected_at`. Otherwise those columns keep their values, so nobody can forge or clear them. An import has no person: its own updates need no reason and set no stamp. |
| `observation_history(id)` (0033) | SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for `envdb_web` only. One reading's audit entries, for an Admin, or for a Steward while its site is in their towns (S-06, D114). It gives names from `core_account`, never emails. For it, the definer may read the audit log's rows for the two readings tables, `core_site (id, locality_id)` and `core_account (user_id, full_name)`. It finds the site in the audit log, **not** in `core_observation`: the Live badge (`series_last_reported`) relies on the definer's one policy there to leave out rejected readings, and a wider one would make them count. |
| `observation_block_validated_delete` | Refuses deleting a validated observation for every role (23001, D30). |
| `protect_last_admin` | Refuses removing, moving, deactivating or deleting the last active Admin (23001, US-19). Since 0031 it takes a transaction-level advisory lock before counting the other Admins (D106). Before that, two Admins demoting each other at once each still counted the other, and nobody was left (reproduced with two connections; with the lock, one is refused). |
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
10. **Non-web writers in audit:** imports and migrations have `user_id` NULL; `db_role` shows the effective role. That includes imports staff ask for: the run's `run_by` and its request say who asked.
11. **Inactive users in owner-only tables:** `app_user_id()` is NULL for them.

## 5. Limitations
- **D42:** RLS guards against application bugs, not full compromise of the web role. The web role can still UPDATE `auth_user` (password, `is_active`, `is_staff`); role comes from groups, so `is_staff` is not privilege, but a hostile web role could reset a password. Parameterized queries remain essential.
- **The owner (or a superuser) can disable triggers, drop the audit table or change grants.** Nothing in-database prevents that; it is controlled by keeping `envdb_owner` NOLOGIN and the migrator credential private.
- The web role has no DELETE on observation, site, auth_user; self-removal of an Analyst membership is Admin-only (deactivate instead).
- Password changes are not logged (the field is never copied).
- **Accounts (section 9):** the sign-in lockout is by email, so someone who knows an address can lock that account for 15 minutes; locking by IP instead would let one shared network lock out everyone behind it, so this is accepted. One guess each at many emails from one address is not stopped by the lockout (the per-network cap covers only the pages that send email).
- **Failed sign-ins keep an IP address and browser for up to 15 minutes** (django-axes' `AccessAttempt` always stores them, even when locking by email only); there is no longer-term history, because both axes logs are off and have no grants.
- **TOTP secrets and recovery codes are stored in plain text** by django-otp, so database backups contain them; whoever can read a backup could sign in as an Admin with that Admin's password. Backups are protected accordingly (Phase 8).
- **Whoever registers an unconfirmed address last picks its password** (review 11). Registering again while an address is still waiting for its link replaces the name, organization and password and sends a new link, so a typo in the first password doesn't lock its owner out (an inactive account can't use password reset). The effect is small: only an Analyst account, and if the owner opens a link a stranger triggered, they can reset the password after confirming. Within 60 seconds of the last link nothing is replaced.
- **The 30-minute idle sign-out and the Admin second-step check are middleware, not database rules** (sections 11 and 12). The database cannot tell how long ago a session was used; a bug that skipped the middleware would leave those sessions working, though still only with their own role's rows.
- **One `.env` holds every database login,** so the web process can read the import password, although web requests never use that login. At deployment, each process gets only its own login (section 14).
- **If someone loses their role after asking for an import,** a request still waiting is still run (section 14). The importers are safe to re-run, and the run records who asked.
- **Email is development-only until Phase 7:** links are printed in the runserver console. A failed send is logged (never the address) and the visitor sees the normal page.

## 6. SQLSTATEs and messages the UI should translate
| SQLSTATE | Meaning | Message starts with |
|---|---|---|
| 42501 | RLS or privilege refusal ("not allowed") | `new row violates row-level security policy` / `permission denied`. Registration never shows one: the form has no role field, and the Steward or Admin membership a forged form could try is refused here (tested) |
| 23514 | bad data | `envdb: value … plausible range`, `envdb: a correction needs a new reason…`, `envdb: the site location is outside every town`, CHECK names (`observation_reject_needs_reason`) |
| 23001 | protected record | `envdb: a validated observation cannot be deleted`, `envdb: the last active Admin…`, `envdb: the audit log is append-only` |
| 23P01 | overlapping standard dates | `standard_no_overlap` |

In the staff site, `core/refusals.py` and `RoleModelAdmin` do this (D105): the form comes back with the reason. "permission denied" (a missing grant) and a plain CHECK failure are never translated, because they are bugs. An UPDATE of a row that row-level security hides gives no SQLSTATE, only 0 rows, so staff saves use `force_update` and report it as a refusal.

## 7. Running the tests
```
# db container up, .env present (it provides the Postgres superuser password the tests use for SET ROLE)
.venv/bin/python manage.py test tests core
```
Tests run in a separate database, `<POSTGRES_DB>_test` (`envdb_test`), never in the working database, so they can assert exact row counts while real data (towns, sites, observations) sits in `envdb`. No role has CREATEDB (NFR S5), so Django cannot create a throwaway database; the standing test database is created by the Postgres superuser instead:
- **Fresh volume:** `db/init/01-roles-schemas.sh` creates it, running `db/init/sql/database.sql` against both databases.
- **Existing volume:** run once, `bash db/bootstrap/test-database.sh` (also run `db/bootstrap/definer-role.sql` first if the volume predates it).

`manage.py test` switches every database alias to the test database (`config/settings.py`), migrates it automatically (`config/test_runner.py`; a no-op when current, so each run also proves the migrations build from nothing), and refuses to start if any alias still points at a non-`_test` database. Every test rolls back, so the test database stays empty between runs apart from migration seed data. Run `manage.py migrate --database=migrator` for the working database as usual; tests do not do that.

**Two checkouts at once:** each needs its own test database. Set `POSTGRES_TEST_DB` (the name must end in `_test`) in the second checkout's `.env` and create it once with `bash db/bootstrap/test-database.sh`. Roles are shared by the whole server, so never change them from one checkout while the other is testing.

**Commands that use the migrator** are tested with `logged_in_as_migrator()` (`tests/security/base.py`). After a plain `RESET ROLE`, their `SET LOCAL ROLE NONE` gives the superuser, which hides a missing grant or policy.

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

## 9. Accounts: the tables outside row-level security (session 8)
Sign-in, registration, the emailed links and both steps of an Admin's sign-in run before the database knows who is asking, so the tables they use cannot be under row-level security: the same reason as `auth_user` and `django_session` (trap 4). What protects them is what protects `auth_user`: these grants, the web role being the app's only login, and parameterized queries (D42).

| Table | Holds | `envdb_web` | Audited | Notes |
|---|---|---|---|---|
| `core_account` (0026, 0031) | full name, organization, `email_verified_at`, `two_step_reset_at` | SELECT, INSERT, UPDATE | yes | never DELETE: an account is deactivated, not deleted |
| `core_accounttoken` (0026) | SHA-256 of an emailed link; purpose (`verify`, `email_change`); the pending new address | SELECT, INSERT, UPDATE, DELETE | no | one row per user and purpose, so a new link replaces the old; removed when used, or by `purge_unconfirmed` once days past its 24 hours |
| `django_cache` (0035) | production's email limits: SHA-256 keys and counts, never an address | SELECT, INSERT, UPDATE, DELETE | no | Django's database cache, shared by the Gunicorn processes (D149); development and tests use the in-memory cache |
| `axes_accessattempt` (0027) | failed sign-ins per email, IP and browser | SELECT, INSERT, UPDATE, DELETE | no | rows end on a good sign-in or 15 minutes after the last failure |
| `axes_accessattemptexpiration` (0027) | axes bookkeeping | SELECT, DELETE | no | nothing writes it (attempt expiration is off) |
| `axes_accesslog`, `axes_accessfailurelog` (0027) | not used | **none** | no | both logs are off; with no grant, switching one on by mistake fails loudly instead of quietly keeping a history of IP addresses |
| `otp_totp_totpdevice`, `otp_static_staticdevice` (0028) | an Admin's authenticator key; their recovery-code set | SELECT, INSERT, UPDATE, DELETE | no | secrets, stored in plain text by django-otp (section 5) |
| `otp_static_statictoken` (0028) | single-use recovery codes | SELECT, INSERT, DELETE | no | a code is deleted when used |

`envdb_import` and `envdb_readonly` get nothing from any of these ("nothing about people", D50); `envdb_backup` reads them through the default privileges. Each is listed in `tests/security/tables.py` as unprotected on purpose, and the grants are tested exactly (`tests/security/test_accounts.py`, `tests/accounts/test_lockout.py`, `tests/accounts/test_two_step.py`).

**Registration makes Analysts only.** `join_analyst_or_admin` (0009) lets a signed-out visitor add an Analyst membership and nothing else; the form has no role field, and a test proves the database refuses a Steward or Admin membership from a signed-out visitor (42501).

**A new account is inactive until its emailed link is used** (A-1): Django refuses an inactive sign-in, and `app_user_id()` already treats an inactive user as Public. An account counts as "waiting" only while its link row exists, so an unconfirmed account that staff switch off (by removing that row) cannot be switched back on by the old link or by registering again (review 8). The users screen removes the row (section 12). Using the link, registering again and "Send the link again" each lock the account and check it again first, so a deactivation that has just finished stands (D108).

**Nothing tells a visitor which emails have accounts** (US-05): register, "Send the link again", password reset and the email change answer with the same page for any address; every registration hashes the typed password even when it is thrown away, so the time taken matches too; the sign-in page's error, "tries left" and locked state are the same for an unknown email. Limits: one email of each kind per address per minute, and 10 email requests per network per hour across register, resend and reset (`accounts/limits.py`, review 9).

## 10. Passwords, sessions and cookies
- **Passwords (NFR S1):** Argon2 first in `PASSWORD_HASHERS`; the older PBKDF2 hashers stay listed so an existing password still verifies, and Django re-hashes it at that user's next sign-in. At least 12 characters, plus Django's common-password, similarity and all-numeric rules. The similarity rule is given the full name (it lives in `core_account`, so Django alone would not see it) on every form that sets a password and in `create_admin`.
- **Lockout (NFR S4, D86):** django-axes 9.0.0, by email (trimmed and lower-cased), never by IP. Five failures lock that email for a fixed 15 minutes; failures during a lock are not counted, and a good sign-in clears the count. Failures keep adding up while each comes within 15 minutes of the one before, so five spread over an hour also lock: stricter than "5 in 15 minutes", on purpose. Wrong **current** passwords on My account go through the same `authenticate()`, so they count too, and the 5th signs that session out (review 5). A password reset clears the lock.
- **Sessions (A-6):** Analysts stay signed in for 2 weeks. Stewards and Admins are signed out after 30 idle minutes (section 12).
- **Password changes:** reset and My account both end every other session (Django's session hash comes from the password); My account keeps the session that made the change. Both also cancel a waiting email change, and an overlapping request can't get around that (D103). Changing the email changes the sign-in name too and keeps the session.
- **Cookies (NFR S2):** session and CSRF cookies are HttpOnly and SameSite=Lax. Secure and HSTS are off until `DJANGO_HTTPS=1` (Phase 7): over plain HTTP a Secure cookie is never sent back and nobody could sign in.
- **Sign-out:** POST only, with the CSRF token.

## 11. Two-step sign-in for Admins (NFR S10, D87)
**The rule: the database sees an Admin identity only after both steps.** `DatabaseIdentityMiddleware` sends `app.user_id` for any signed-in session, and `app_role()` answers `admin` for an Admin's id, so `login()` must not run after the password alone (django-otp's own login views do exactly that, so they are not used; only its device models are).
1. After the password, the sign-in page asks `app_user_is_admin()` (section 3). For an Admin it calls no `login()`: it rotates the session key and keeps a pending record (user id, the password's session hash, start time, wrong tries, where to go next). The visitor is Public to the database meanwhile.
2. The pending record lasts 10 minutes and allows 5 wrong codes; it ends early if the user is deactivated, stops being an Admin, or their password changes. django-otp also throttles each device (1, 2, 4, 8… seconds after each wrong code, stored in the database, so a new pending record doesn't reset it).
3. **First sign-in:** setup is forced. The authenticator is created unconfirmed (django-otp ignores unconfirmed devices); the first correct code confirms it, makes 10 single-use recovery codes, signs in, and shows the codes once.
4. **Later sign-ins:** a 6-digit code (each accepted once) or an unused recovery code (deleted when used).
5. After both steps the session records which device passed. `AdminSecondStepMiddleware` signs out any Admin session without such a record, or whose device no longer exists: a session from before this existed, someone made an Admin while signed in, a device removed by `reset_2fa`. Its role check is the only query that runs under that identity.
6. A lost device: `manage.py reset_2fa --email …` (through the migrator) removes the authenticator and codes; the next sign-in sets up again. Another Admin can do the same on the users screen, never for their own account (A-4, D111). Both set `core_account.two_step_reset_at`. That table is audited and django-otp's tables are not, so the audit log shows when and (from the staff site) who, and never a secret. The staff site refuses a reset it couldn't record; the command doesn't.

Stewards sign in with a password only (A-4).

## 12. The staff site (A-5, D88)
`/staff/` is Django's admin with `accounts.staff.StaffSite` (installed by `config.apps.StaffAdminConfig`):
- **Who gets in:** an active user whose database role (`app_role()`) is Steward or Admin; `is_staff` is ignored (groups sit under row-level security, `is_staff` does not; D42), and a superuser cannot exist (`auth_user_no_superuser`). Admins arrive only after both steps (section 11).
- Signed in without a staff role: 403. Signed out: the one sign-in page, `/accounts/login/?next=…`.
- **`/staff/login/` never signs anyone in** (review finding 1): every request, POST included, is redirected without reading a password, so the stock admin login (which would call `login()` after a password alone) is closed. Tested with an Admin's correct password and `is_staff` set.
- **Idle sign-out (NFR S3):** `StaffIdleTimeoutMiddleware` keeps the time of a Steward's or Admin's last request in the session; after 30 minutes the next request signs them out and goes to `/accounts/login/?expired=1&next=…`, with the email waiting in the new session (never in the URL). Both account middlewares must follow the identity middleware, because they ask `app_role()`; a test pins that order.
- **What each role may do to a model** is named on its admin class (`core/staff_access.py`, `RoleModelAdmin`: `view_roles`, `add_roles`, `change_roles`, `delete_roles`) and answered by `app_role()`, not by Django's permission rows (groups sit under row-level security, permission rows do not). Built so far: the audit log, export log, localities and the reference tables and standards (Admin only; reference data and standards have no delete), import runs (Steward and Admin, read-only; row-level security decides which runs a Steward sees), sites, users and readings (below), and running an import (section 14). See `docs/staff-session-progress.md` and the `docs/session-11-*.md` files.
- **Users (S-12, D107–D111; Admins only):**
  - It replaces Django's user and group pages. It has no password, permission, add or delete form, and a person's own account is view-only.
  - The URL can't filter the list by a field: `?password__startswith=…` would give away password hashes a character at a time.
  - An account that never confirmed its email can't be switched on, promoted or given localities, because whoever registered last chose its password (section 5).
  - A save locks the account, refuses a form opened before someone else's change, and writes only what changed, so it can't put back an old password or email.
  - Deactivating deletes the account's emailed links. Someone who stops being a Steward keeps their localities, with no effect until they are a Steward again; the page then names each one they regain.
- **Sites (S-07, S-08, D123–D126; Stewards and Admins):** a Steward's list shows only their towns for convenience, because everyone may read sites; row-level security and `site_set_locality` decide what may be saved. Only monitoring sites can be added by hand. An imported monitoring site's class and citation can be changed and nothing else; imported pressure sites are view-only. A save writes only what the person changed. That only groundwater wells take class GA is a form rule, not a database one.
- **Readings (S-02 to S-06, D112–D117; Stewards in their towns, Admins everywhere):**
  - The list is limited to a Steward's towns here, because row-level security lets any signed-in role read provisional readings everywhere. A Steward can open another town's reading only if row-level security lets them read it. It opens view-only, and its history is refused.
  - Validate and Reject lock the readings, then save all of them or none, and only if each still has the value, time, status and flags the page showed. They never use the list's filters to decide what to save, because those would drop a reading someone else had just reviewed.
  - A correction checks the same things, then writes only the value and its reason.
  - Adding a reading takes a lock on its site, measure and time, so the same form sent twice at once can't add two. Times are typed in Eastern time and converted explicitly, because `TIME_ZONE` is UTC.
  - The URL can't filter by a field.
- **Home page (S-01, S-11, D136–D137):** every card's query runs under the signed-in person's row-level security. The review count is S-02's own (`review_queue`), which limits a Steward to their towns, because row-level security alone lets them read provisional readings everywhere. The audit card is for Admins only.
- **Names:** pages that show a Steward other people's names use `person_name()`, because a username is an email. The import runs list (S-10) showed usernames until S-09 (D143).

## 13. Analyze and CSV exports (session 9, D94–D98)
- **Who gets in:** `web.analyze_views.analyst_required`: signed out, to the sign-in page with `next` (the filters kept);
  signed in without a role, 403. It uses `web.views.may_analyze`, the same rule as the provisional switch, so the two
  can't drift apart (permission matrix rows 3, 5 and 6). It is convenience: every query still runs under the user's
  row-level security, and rejected readings never appear (`usable_observation`).
- **Exports (US-11, A-07):** a POST with a CSRF token; a GET only shows what the file will hold. The file is built in
  the request, as the user, then the `core_exportlog` row (user, role from `app_role()`, tool, filters, row count, the
  file's SHA-256) is inserted, and only then is the file returned; all in the identity middleware's transaction. The
  policy `own_insert` (0009) accepts only the user's own row with their real role, so a refused row means no file
  (tested by forcing a wrong role). Users read their own log rows; Admins read all (S-17 will show them).
- **CSV injection:** any text cell starting with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading `'`
  (`web.export.cell`). Numbers and dates are written by the app and are left alone, so `-0.4` stays a number.
- **The hub's "Last run"** lives in the session (Q2): gone at sign-out, nothing stored in the database.

## 14. Imports from the staff site (S-09, D118–D119, D140–D143)
- **The web app never runs an import.** It saves a request (section 2). A separate worker, `manage.py run_import_requests`, signed in as `envdb_import`, runs it. Web requests never use the import login.
- **Who may ask:** an Admin, or a Steward assigned the county itself. `staff_insert` (0034) decides. The page also checks, so it can say why not.
- **One worker at a time:** it holds a session-level advisory lock. Every change it makes to a request checks for the lock in the same transaction, because Django can reconnect without it. If the worker loses its connection, it stops.
- **A run and its link to the request are saved in one transaction,** before the import starts. The run decides the result: once its data is saved, it has succeeded, whatever goes wrong afterwards. `mark_failed` changes a run only while it is "running".
- **After a crash:** the import's data is one transaction, so PostgreSQL undoes it when the connection ends. When the worker next starts, it settles any request left running from its run, and never restarts one by itself. It never touches runs started by a command, which have no request.
- **The 10-minute wait** for each importer and county is a form rule, not a database one. The commands don't have it.
- **Error text** from an import has its NUL characters removed, is cut to 4,000 characters, and is escaped on the page.

Tested in `tests/security/test_import_requests.py`, `tests/security/test_import_pages.py`, `core/tests/test_import_worker.py` and `core/tests/test_import_registry.py`. What was checked with real processes, and what wasn't checked: `docs/session-11-staff-imports.md`.

## 15. Production (Phase 7, D145–D152)
- **One login per process** (D146): the web app has only `envdb_web`, the worker and the daily imports only `envdb_import`, and the `tools` service only `envdb_migrator`. Only the database container has every password, because it creates the roles. Tested by starting each process alone (`tests/security/test_production_settings.py`).
- **Secrets** come only from the production env file (mode 600, outside the repository). The committed development key was removed from the code; production refuses to start without its own (D145).
- **Proxy trust** (D147): Django trusts `X-Forwarded-Proto` and `X-Real-IP` only with `DJANGO_HTTPS=1`, which is safe only because Gunicorn is reachable through Caddy alone, and Caddy always replaces `X-Real-IP`. A forged `X-Real-IP` and a made-up left-hand `X-Forwarded-For` were both ignored in the practice run (`tests/security/test_proxy_and_email.py` for Django's side).
- **Network** (D151): the database is on an internal network, with no internet and no published port. Caddy can't reach it. Only Caddy is published, on 127.0.0.1, for the front.
- **Logs:** warnings and errors go to the containers' stderr. There is no access log, so visitors' addresses aren't kept beyond django-axes' failed sign-ins (A-3).
