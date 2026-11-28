# Session 8 review findings (independent read, Nov 27, 2026)

**Scope:** commits `3787230` to `8f84b6f` (core_account tables, Argon2 and cookie settings, `create_admin`, sign in and out, header, axes lockout, migrations 0026 and 0027), read against `docs/session-8-accounts-plan.md`. Read-only: nothing was run against the database (`envdb_test` is shared), so test results are Opus's own; I read the tests and checked claims in the code and in Django 6.1.2's source.

**Verdict:** no defect in what is committed. Seven things to settle in the steps still to come are below, most important first. Each is something the plan or the code makes easy to get wrong.

## For steps still to build
**1. The staff site keeps Django's own login page (steps 8 and 9, the most important).**
`config/urls.py` mounts `admin.site.urls`, so `/staff/login/` is Django's stock login. Today it is harmless only by accident: its form (`AdminAuthenticationForm.confirm_login_allowed`) refuses anyone with `is_staff = False`, and A-5 deliberately keeps `is_staff` false for everyone. The moment anything sets `is_staff`, or A-5's custom `has_permission` is paired with a custom form, an Admin could sign in at `/staff/login/` with a password alone, which calls `login()` before any two-step code and lets the database see an Admin identity (the exact hole A-4's own flow exists to close). Also, stock `admin_view` sends a signed-in user who lacks permission to the admin login page, not to a 403, so step 8's test "an Analyst gets a 403 at `/staff/`" will not pass without an override.
*Suggest:* override `AdminSite.login` to redirect to `accounts:login?next=...`, make no-permission a 403, and add a test that POSTing correct credentials to `/staff/login/` never creates a session.

**2. Changing the email must change the username too (step 10, A-7).**
Sign-in authenticates `username`, and `create_admin` and the plan set `username = email`. If the confirmation link only updates `email`, the new address cannot sign in and the old one still can, and the lockout (keyed on `username`) keeps counting the old address. Update both in one transaction, lower-cased, and re-check at confirmation time that no other account took the address meanwhile (the `lower(email)` index catches the email, but `username` is only case-sensitively unique).

**3. Registration answers more slowly for a new email than a known one (step 6, US-05).**
A new account runs Argon2 (tens of milliseconds); the "already registered" path does not. The pages are identical but the response time tells an attacker which emails have accounts. Do the same work on both paths (hash the submitted password in both, or run a dummy hash) and send an email on both (the plan already does). Add a test that both paths call the hasher.

**4. "Not too similar to your name" is not actually checked (steps 6, 10, and `create_admin`).**
The G-03 rules list, and the page templates I wrote from it, promise this. Django's `UserAttributeSimilarityValidator` compares `username`, `first_name`, `last_name` and `email` only, and A-2 keeps `first_name` and `last_name` blank, with the name in `Account.full_name`. So a password like "jordanreyes123" passes for Jordan Reyes. When calling `validate_password`, pass a throwaway `User(username=email, email=email, first_name=full_name)`. `create_admin` builds its user without the name, so it needs the same. If you'd rather not, drop that line from the rules list in `password_rules.html`.

**5. The current-password check on My account is not rate-limited (step 10).**
Axes only sees `authenticate()`. G-08's "current password" box (and the email change, which A-7 gates on it) uses `check_password`, so someone holding a stolen session can guess the password there without ever being locked. Count wrong attempts there against the same email (call axes' failure path, or a small counter) and lock after 5, or sign the session out.

**6. Email length versus username length (steps 6 and 10, `create_admin`).**
`auth_user.username` is 150 characters (Django), email fields allow 254, and `username = email`. A 151 to 254 character email passes `validate_email` and then fails at the database with an unhandled `DataError`: a traceback in `create_admin` and a 500 on registration. Cap the email at 150 in `clean_email`, the register form and the change-email form, with a plain message.

**7. Record that lockout counts more strictly than S4's wording (docs, step 12).**
Opus's docstring in `accounts/lockout.py` already says so: with `AXES_USE_ATTEMPT_EXPIRATION` off, each failure refreshes the row, so failures spaced less than 15 minutes apart keep adding up, and five over an hour lock. That is stricter than "5 failures in 15 minutes" (S4) and a user who mistypes now and then can reach a lock. It is a reasonable choice, but S4's text, A-3's decision entry and `docs/security.md` should say what the code does.

## Checked and fine
- **Tokens:** only the SHA-256 is stored (hex-checked by a constraint), one row per user and purpose, a new link replaces the old one. Needs `secrets.token_urlsafe` when written.
- **Grants:** `envdb_web` gets exactly what 0026 and 0027 list; `public` default privileges give only `envdb_backup` a SELECT on new tables, so the "nothing for import and readonly" comments are true. `axes_accesslog` and `axes_accessfailurelog` have no grants, so turning a log on by accident fails loudly (a good idea).
- **Hash pins:** the `django-axes` lines in `requirements.txt` are identical to those I vetted. `django-otp` and `segno` are not pinned yet (step 9).
- **`create_admin`:** advisory lock closes the two-at-once race, the check is repeated inside it, the password goes through `getpass` and is not printed (tested), `is_staff` and `is_superuser` are false, one transaction. The migrator `SET LOCAL ROLE NONE` pattern is documented and tested against the web role.
- **Lockout:** the locked page and the "tries left" count are the same for known and unknown emails; `next` is validated with `url_has_allowed_host_and_scheme` on the locked page too; `AXES_USERNAME_CALLABLE` lower-cases like the sign-in form, and the axes backend runs first, so a locked email is refused before any password check.
- **Templates:** no `|safe` in the sign-in page or views; the only `|safe` in the account pages is the QR code in `2fa_setup.html`, which the view must fill from segno only.
- **Reverse SQL for 0026 and 0027** removes the trigger and the grants before the tables go.

## Small things
- `core_account.full_name` is constrained non-empty, but a whitespace-only name passes the database check; the forms must strip it (`create_admin` does).
- Failure rows keep IP and browser for up to 15 minutes. The settings comment and plan now say so, which is the right wording.

## Not checked
Test results (not run, shared test database); behaviour behind Caddy (IP detection and `SECURE_PROXY_SSL_HEADER`, Phase 7); anything not yet written (register, verify, reset, two-step, idle timeout, My account).
