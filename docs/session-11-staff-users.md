# S-12 Users: plan (US-19)

**Branch:** `feature/staff-users`, on top of `fix/2fa-qr` (PR #13) · **Session:** Opus · **Status:** planned and answered Nov 30, 2026; being built.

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
- **Last Admin:** the form says so first ("… is the only active Admin, so this role can't be changed. Make another user an Admin first, then change this one."); the trigger has the last word, through `refusal_message`.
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
