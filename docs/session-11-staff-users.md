# S-12 Users: plan (US-19)

**Branch:** `feature/staff-users` · **Session:** Opus · **Status:** built Dec 1, 2026; in review.

Admins find a person, set their role, assign a Steward's towns, and deactivate accounts. Every change is audited, and one active Admin must always remain. Today nobody can become a Steward in the app.

## What is there now
- Roles are groups. `auth_user_groups` is under row-level security: an Admin may insert and delete memberships, and nobody has UPDATE. `core_stewardassignment` is Admin-write. Both are audited.
- `auth_user` and `core_account` are **outside** row-level security, and the web role may update them. For Active, the staff site's role check is the only check on who is asking; the database only protects the last Admin.
- `/staff/auth/user/` is Django's own `UserAdmin`, with password and permission forms. Nobody has the Django permissions it asks for, so it is closed.

## Risks a plain users form would miss
1. **No Admins left (reproduced Nov 30).** `protect_last_admin` counts the other Admins without a lock. In a throwaway database, two Admins demoted each other at the same moment: both saves went through and 0 active Admins were left.
2. **A stale save undoes a password reset.** Django's save writes the whole user row, password and email included. This screen writes only `is_active`.
3. **Unconfirmed accounts.** Until the email is confirmed, whoever registered the address last chose the password (`docs/security.md`, section 5). That was accepted because it is only an Analyst account, so an unconfirmed account can't be switched on, promoted or given towns.
4. **A deactivated account comes back.** Review 8: deactivating an unconfirmed account must delete its link. `registration.confirm()` must also lock the user and read the link again, as D103 does, or a link being opened at that moment switches the account back on.
5. **Two Admins, one account.** A form opened before someone else's change would put the old role back. The form carries the role, active status and towns it was opened with, and a save is refused if they have changed.

## Design
**Migration 0031, `protect_last_admin`:** take a transaction-level advisory lock before counting. Each statement in the function sees what had been committed when that statement started, so after waiting it counts correctly. Same owner, `search_path`, privileges and triggers. Reversible.

**`core/admin_users.py`:** replaces Django's `UserAdmin`, and is **not** a subclass of it, so there is no password form, permission picker or delete. It is a `RoleModelAdmin`: Admins view and change; nobody adds or deletes. Django's `GroupAdmin` is unregistered, because the three groups are fixed. The module is imported on one line at the end of `core/admin.py`.

- **List:** email, name, role, assigned localities, status, last sign-in (Eastern). Search by email or name; filter by role and status. Memberships and assignments are prefetched, so more users don't mean more queries.
- **Status:** Active · Waiting for email confirmation · Inactive.
- **Form:** email, name, organization, two-step status and last sign-in are read-only. Role is three radio buttons with the mockup's wording. Then Active, and the towns or county, as an inline using Django's autocomplete over Localities (name, FIPS).
- **Saving,** in the request's transaction: lock the user; refuse a stale form; write Active with `update_fields`; change the role by deleting the other memberships and inserting the new one; then the assignments. Nothing is written if nothing changed.
- **Towns:** only a Steward can be given towns; someone who was a Steward keeps theirs, with no effect (U3). A Steward with none is allowed, with a warning that they can't change any data yet.
- **Deactivate** (from the list or the form, after a confirmation page): switches accounts off and deletes their waiting email links. It is all or nothing. An unconfirmed account that is deactivated can't be switched back on here, and the confirmation page says so.
- **Last Admin:** nobody can change their own account, so this can only happen when two Admins act at once. The trigger decides, and `refusal_message` puts its answer on the form. Your own page says another Admin has to make the change (this replaces the S12-blocked mockup).
- **Sessions:** these already work, and get a test each. A demoted or deactivated user loses access at their next request, and someone made an Admin while signed in is signed out, then must set up two-step sign-in (`AdminSecondStepMiddleware`).

## Answers (Kayden, Nov 30)
- **U1:** Admins change other people's role, active status and towns, never their own. Names and emails are read-only.
- **U2:** another Admin may reset two-step sign-in here (A-4 stands), never for their own account. 0031 adds `core_account.two_step_reset_at`, an audited table, so the log shows who and when but never a secret. `reset_2fa` sets it too.
- **U3:** someone who stops being a Steward **keeps** their towns. They have no effect until the person is a Steward again, and then all of them apply at once. So this can't go unnoticed, the form lists kept towns as having no effect (they can be removed, not added to), and making the person a Steward again names every town they regain.

## Tests
- **Access:** each role, signed out, and an inactive Admin, for the list, form, actions and autocomplete. Django's password, add and delete URLs can't be used. `is_staff` gives nothing.
- **Roles:** each change leaves exactly one membership, audited under the acting Admin; saving without changes writes nothing.
- **Last Admin:** by role, by Active, from the list action, and with an inactive second Admin. The trigger is also tested with the form's check removed. 0031 is run with two real connections in a throwaway database.
- **Risks 2 to 5,** each with its own test, including a password reset or an opened link that overlaps the save.
- **Towns:** added, removed, a county covering its towns (`app_localities()`), a duplicate, and someone who isn't a Steward. Kept towns give nothing while the person isn't a Steward, apply again when they are, and are named in the message.
- **Your own account (U1):** your role, Active, towns and two-step sign-in can't be changed here, even with a forged form or the list action.
- **Two-step reset (U2):** the device, recovery codes and session end; the audit log names the Admin and holds no secret.
- **Pages:** 1440 and 390 px, keyboard only, and no sideways scroll on the form. The query count stays the same with more users.
- Then break each rule on purpose and check that a test fails.

## Steps (one commit each)
1. 0031: the last-Admin lock and U2's column, with tests and the two-connection check.
2. Lock and re-read in `registration.confirm()`.
3. The list; Django's user and group admin removed.
4. The form: role, Active, towns, and the stale-form check.
5. Deactivate, and the two-step reset.
6. Page checks, deliberate breaks, docs (D106 onward), PR.

## Decisions (D106–D119)
| # | Decision |
|---|---|
| D106 | `protect_last_admin` takes a transaction-level lock before it counts the other Admins (0031). Without it, two Admins demoting each other at once left none |
| D107 | Admins change other people's role, active status and localities, never their own. Names and emails are read-only (U1). The page replaces Django's `UserAdmin` and `GroupAdmin`, and refuses filtering by a field in the URL, which would give away password hashes a character at a time |
| D108 | An account that never confirmed its email can't be switched on, promoted or given localities. Deactivating any account deletes its emailed links. Using a link, registering again and "Send the link again" lock the account and check it again, so none of them can undo a deactivation that has just happened (review 8) |
| D109 | A save locks the account first and writes only what the form changed, so it can't put back an old password or email. A form opened before someone else's change is refused |
| D110 | Someone who stops being a Steward keeps their localities, with no effect until they are a Steward again; the page then names each one they regain (U3). Localities are added or removed, never edited, so each is its own audit entry |
| D111 | Another Admin can reset two-step sign-in (A-4, U2), never for their own account. `core_account.two_step_reset_at` (0031) records when, and the audit log who; `reset_2fa` sets it too. The staff site refuses a reset it couldn't record (an account with no `core_account` row); the command can still do that one |

## Found while building
- **Registering again and "Send the link again"** had the same gap as the link itself: each checked the account, then sent a link. All three are fixed.
- **The staff theme** (`static/css/admin-theme.css`) broke forms and inline tables on every staff page: `bundle.css` styles `.form-row` as the mockups use it, and Django uses it differently. Fields were squeezed into 200 px, inline rows fell apart, and Django's hidden template row showed. PR #15 fixes the headings, wide lists and phone search in the same file, so this branch leaves those alone.

## Checked (Dec 1)
- **Tests:** the full suite passes. Merged with PR #15 in a throwaway copy, all 1,145 tests passed.
- **Broken on purpose:** 48 breaks across steps 2 to 5 (3, 10, 18 and 17), all caught. Two needed better tests first: "Send the link again" stopped at the browser's own 60-second wait, and nothing checked that the request can still use the database after a refused deactivation.
- **Two real connections** (throwaway database): before 0031 both demotions were saved and 0 Admins were left. With it, one is refused and 1 is left. 0031 was also undone and applied again: the function, owner, privileges and triggers came back the same.
- **Headless Chrome on a live server,** with made-up people in a throwaway database and PR #15 merged in, at 1440 and 390 px: the users list, five kinds of user page, the reset and deactivate confirmation pages, and the older staff lists and forms. No sideways page scroll and no script errors (a missing `favicon.ico` aside). By keyboard: choosing a role, then finding and picking a town; the saves were clicked by script. Wide lists scroll inside their own box.
- **Not checked:** a real reset followed by setting two-step sign-in up again in an authenticator app; the overlapping cases other than the last Admin with two real connections (tests imitate them on one); this branch's pages in a browser without PR #15; Firefox, Edge, Safari; a screen reader; the pages without JavaScript (Django's "Add another" and its search need it).

## When this is merged
- Merge PR #15 first. `core/admin.py` then conflicts on its last lines: keep both imports (`admin_users`, `admin_sites`).
- Update `docs/security.md`: section 2 (who changes users), section 3 (`protect_last_admin`), section 9 (`core_account`'s new column), section 11 (another Admin's reset) and section 12 (users and their rules). Add D106–D111 to the project record, and update the README.
- Back up `envdb`, then apply 0031.
