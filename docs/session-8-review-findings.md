# Session 8 review findings (independent read, Nov 27, 2026)

**What became of each (Nov 28):** 1 `1114188` (`/staff/login/` only redirects; 403 for non-staff) · 2 `ceae905` (the link changes email and username after re-checking both) · 3 `adf97c9` (every branch hashes) · 4 `adf97c9`, `f486fe2`, `dfb4666` (register, reset, My account and `create_admin` pass the full name) · 5 `ceae905` (current passwords go through `authenticate()`) · 6 `adf97c9`, `dfb4666` (150-character cap, also in `create_admin`) · 7 D86 and `docs/security.md` section 10 · 8 `dfb4666` · 9 and 10 `e0a508f` · 11 `docs/security.md` section 5 · 12 `dfb4666` · the "Haven't confirmed?" link `e0a508f`.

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

---

# Step 6 review (`adf97c9`: register, confirm email; read Nov 27, 2026, 11:15 PM)

**Verdict:** no defect in what it does. Findings 3, 4 and 6 above are done: every branch hashes the typed password (and a test asserts it), the rules check the typed name, and the email is capped at 150. Other things that are right and worth keeping: one advisory lock per address, so two registrations cannot race; mail is sent only after the transaction commits (and a test shows nothing is sent if the request then fails); the token is a 32-byte random value and only its SHA-256 is stored; the link is used on `GET` and then redirects, so the token leaves the address bar; a submitted role is ignored and the database refuses a Steward membership (42501, tested); the "already registered" email is limited to one a minute per address; the pages say the same thing for every branch. Five gaps follow, most important first. None blocks step 7.

**8. An Admin cannot durably deactivate an account that never confirmed its email.**
`confirm()` switches on any user holding a valid link, and `_waiting()` treats "inactive, never verified" as waiting for a link, which is also what an Admin-deactivated unconfirmed account looks like. So (a) clicking the emailed link within 24 hours reactivates it, and (b) registering again with that address issues a fresh link and reactivates it too. A-1's "never verified versus deactivated by an Admin" only works once an account has been verified. This matters with the first spam or abusive registration that staff deactivate through `/staff/`.
*Suggest:* count an account as waiting only while its link row exists, and have the deactivation delete that row (the web role may delete tokens). Record the rule for the users screen (S-12), and add a test that a deactivated unconfirmed account stays inactive after its link and after registering again.

**9. No limit on how many addresses one visitor can register or resend to (Phase 7, but decide now).**
Each address gets at most one email a minute, but nothing limits the number of addresses. A script can send many "confirm" or "you already have an account" emails from our sending domain, using up the SMTP provider's quota or getting the domain blacklisted, and create as many inactive accounts as it likes. Axes covers sign-in only. *Suggest:* a per-IP cap on register plus resend (for example 10 an hour), which needs the real client IP behind Caddy (Phase 7), and put it on the Phase 7 list.

**10. Unconfirmed accounts and expired links are never removed.**
A link that expires stays in `core_accounttoken` until it is replaced or the account is deleted, and a never-confirmed account stays forever. The comment in `0026_accounts.sql` ("lives a day at most") is therefore not true, and with #9 this table grows without bound. *Suggest:* `manage.py purge_unconfirmed --days 7`, run as the migrator (the web role cannot delete `auth_user`) from a daily job in Phase 7, and correct that comment.

**11. "Whoever registers last decides the password" lets a stranger pick the password of an unconfirmed address.**
It is deliberate and documented (an inactive account cannot use password reset, so a mistyped first password needs this), and the effect is small: Analyst only, and the real owner can still reset the password after confirming. But if the owner clicks a link that a stranger triggered, the stranger knows the password. Say so under Limitations in `docs/security.md` (section 2 of `docs/session-8-docs-drafts.md` has the list). Not worth changing.

**12. With a real SMTP server, a failed send fails the request after the account exists (Phase 7).**
`send_after_commit` runs when `ATOMIC_REQUESTS` commits, so an SMTP error raises after the commit: the visitor sees a 500 page, the account and link exist, and the response differs from the branches that send nothing. The console backend hides this. *Suggest:* catch and log send errors and show the normal "check your email" page (the resend button covers a lost mail), and measure response times of the three branches against the real SMTP server before relying on the timing defence.

**Small:** a person who registered but has not confirmed can only see "The email or password is wrong." when they try to sign in. The page can safely add "Haven't confirmed your email? Send the link again" for everyone, which reveals nothing (a form posting to `verify_resend`). Also, mail scanners that open links will use the link before the person does; the "doesn't work" page already says "Sign in if you already confirmed", which covers it.
