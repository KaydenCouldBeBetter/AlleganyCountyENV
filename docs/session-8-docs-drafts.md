# Session 8 docs: drafts for plan step 12

**Applied Nov 28, 2026 (step 12, overnight):** sections 1 and 2 went into the project record (D84–D93, corrected to what was built) and `docs/security.md` (new sections 9–12, plus sections 3, 5 and 6); section 3 became `docs/session-8-progress.md`. This file is kept as the record of the drafts.

**Written:** Nov 27, 2026, by Sonnet, while Opus builds steps 5 to 10. **Purpose:** the text of step 12 (`docs/security.md`, decisions in the project record, `docs/session-8-progress.md`), written ahead so step 12 is copy, check, adjust. **Nothing here is applied:** this file is a draft; none of the three target documents was touched.

**How to read the markers.** Text with no marker describes code that is committed and I checked against it. **[STEP n]** marks text that describes a plan step not yet built: it states what the plan says and must be checked against the code (and the review findings in `docs/session-8-review-findings.md`) before it goes in. Facts I could not know yet are left as **TBD**.

**Numbering.** The project record ends at D83 here. The plan says to check `origin` before numbering, because other checkouts number decisions independently; the rows below are written as D84 to D92 and may need renumbering.

---

## 1. Decisions for `allegany-env-ui/docs/project-record.md`
Rows in the same form as D79 to D83 (answers are Kayden's, Nov 27, 2026, to the questions in the accounts plan).

| D84 | Registering needs a confirmed email (A-1): a new account is created inactive and switched on by the emailed link, which lasts 24 hours; only the newest link works and a resend waits 60 seconds. Django refuses an inactive sign-in and the database already treats an inactive user as Public, so nothing new needs enforcing; `core_account.email_verified_at` tells "never confirmed" from "deactivated by an Admin" (Kayden, Nov 27) |
|---|---|
| D85 | Full name, organization and the verification time live in a new table `core_account`, one row per user (`first_name` and `last_name` stay blank); one-time links live in `core_accounttoken` (only the SHA-256 is stored; one row per user and purpose, so a new link replaces the old). Both sit outside row-level security like `auth_user`, because registration and the link run signed out (0026). `core_account` is audited; the token table is not (a day-long secret, like `django_session`). The web role may not delete an account (deactivate instead) but may delete a used link (A-2, Kayden, Nov 27) |
| D86 | Sign-in lockout is django-axes 9.0.0 (A-3, Kayden, Nov 27): 5 failures lock an email for 15 minutes, counted by email (lower-cased) and never by IP, so a shared network cannot lock everyone out. The lock is a fixed 15 minutes (failures during it are not counted). Failures whose gaps stay under 15 minutes keep adding up, so five spread over an hour also lock: stricter than NFR S4's "5 in 15 minutes", chosen on purpose. The locked page and "tries left" are the same for an unknown email, so they reveal nothing about accounts. The access log is off; a failure row (with IP and browser) lasts only until its 15 minutes pass. Accepted: someone can lock a known email for 15 minutes, and one guess each at many emails from one address is not stopped. Axes tables sit outside RLS with exact grants (0027) |
| D87 | **[STEP 9]** Admins sign in in two steps (A-4, Kayden, Nov 27): django-otp 1.7.5 (TOTP and single-use recovery codes) with the QR drawn by segno 1.6.6, but **our own flow**: the password step keeps only a pending user id in the session and `login()` runs only after a correct code, so the database sees an Admin only after both steps (django-otp's own flow signs in first, which would show the database an Admin after the password alone). Setup is forced at an Admin's first sign-in; a lost device is cleared by a recovery code, another Admin, or `manage.py reset_2fa`. Stewards use a password only. Recorded limitation: django-otp stores TOTP secrets in plain text, so backups contain them |
| D88 | **[STEP 8]** `/staff/` is open to an active user whose groups include Steward or Admin (Admins also past two-step), decided by a custom `AdminSite.has_permission`; `is_staff` is not used, because groups sit under row-level security and `is_staff` does not (A-5, Kayden, Nov 27; D42). What each role may do inside the staff site comes with the staff screens |
| D89 | **[STEP 8]** Analysts stay signed in for 2 weeks (`SESSION_COOKIE_AGE`, stated on purpose); Stewards and Admins are signed out after 30 idle minutes (NFR S3) by a middleware that stores the time of their last request, and are sent to sign in with `?expired=1` and the page they came from (A-6, Kayden, Nov 27) |
| D90 | **[STEP 10]** Email can be changed on My account with the current password; the address changes only when the link sent to the new address is used, and a notice goes to the old address (A-7, Kayden, Nov 27). **Check against the code:** the sign-in name is the email, so the username must change with it |
| D91 | `manage.py create_admin` makes the first Admin: interactive, password typed twice with `getpass` (never on screen or in shell history), written through the migrator in one transaction under a lock, as an active Admin with a verified email, and **only while no active Admin exists**; later Admins are promoted in the staff site, where the change is audited (A-8, Kayden, Nov 27; D12, D38) |
| D92 | Packages are pinned to exact versions with every sha256 PyPI publishes, including dependencies (`requirements.txt`): argon2-cffi 25.1.0, django-axes 9.0.0, django-otp 1.7.5, segno 1.6.6, each vetted for publisher, license, changelog and Django 6.1 support first (`docs/session-8-package-vetting.md`). Passwords use Argon2 and at least 12 characters (NFR S1); cookies are HttpOnly and SameSite=Lax, with Secure and HSTS switched on by `DJANGO_HTTPS=1` in Phase 7 (A-9, Kayden, Nov 27) |

(The first row's header cells above are only to make the table render in this file; in the record, use plain `| D84 | … |` rows.)

**Project record status line (the "5 Implementation" row).** **[when step 12 lands]** Replace "Not started: climate data, accounts (…)" with what exists then, and add accounts to the done list, with the test count (**TBD**) and "migrations through 0027" (or whichever number is last).

---

## 2. Additions for `docs/security.md`
Keep the file's existing style (numbered sections, "trap" numbers). Suggested places in brackets.

### New section: Account tables and sign-in  *(after "4. Trap resolutions")*
Sign-in, registration and the emailed links run before the database knows who is asking, so the tables they use cannot be under row-level security (the same reason as `auth_user` and `django_session`, trap 4). These are the tables outside RLS, who may touch them, and what protects them:

| Table | Holds | `envdb_web` | Audited | Notes |
|---|---|---|---|---|
| `auth_user`, `auth_user_groups` | the account; role by membership | see section 2 | yes | unchanged |
| `core_account` (0026) | full name, organization, `email_verified_at` | SELECT, INSERT, UPDATE | yes | never DELETE: deactivate instead |
| `core_accounttoken` (0026) | SHA-256 of an emailed link; purpose; pending new address | SELECT, INSERT, UPDATE, DELETE | no | a day at most; only the hash is stored |
| `axes_accessattempt` (0027) | failed sign-ins per email, IP and browser | SELECT, INSERT, UPDATE, DELETE | no | rows end on a good sign-in or after 15 minutes |
| `axes_accessattemptexpiration` (0027) | axes bookkeeping | SELECT, DELETE | no | nothing writes it (attempt expiration is off) |
| `axes_accesslog`, `axes_accessfailurelog` (0027) | not used | **none** | no | both logs are off; with no grant, switching one on by mistake fails loudly instead of quietly keeping a history of IP addresses |

`envdb_import` and `envdb_readonly` get nothing from any of these ("nothing about people", D50); `envdb_backup` reads them through the default privileges. All are listed in `tests/security/tables.py` as unprotected on purpose, with the reason. What protects them is what protects `auth_user`: the grants above, the web role being the app's only login, and parameterized queries (D42). Passwords are never copied into the audit log.

Registration cannot make anyone more than an Analyst: the `join_analyst_or_admin` policy lets a signed-out visitor add an Analyst membership and nothing else, and a test proves the database refuses a Steward or Admin membership (42501) even if the form were bypassed. **[STEP 6: confirm that test exists]**

### New section: Passwords, sessions and cookies  *(after the new section above)*
- **Passwords (NFR S1):** Argon2 first in `PASSWORD_HASHERS`; the older PBKDF2 hashers stay listed so an existing password still verifies, and Django re-hashes it at that user's next sign-in. At least 12 characters, plus Django's common-password, similarity and all-numeric validators.
- **Lockout (NFR S4, D86):** as in D86. Include the counting rule in plain words, the accepted risks, and that a locked page looks the same for an unknown email.
- **Sessions:** Analysts 2 weeks. **[STEP 8]** Stewards and Admins 30 idle minutes (D89).
- **Cookies (NFR S2):** session and CSRF cookies are HttpOnly and SameSite=Lax. Secure and HSTS are off until `DJANGO_HTTPS=1` (Phase 7): over plain HTTP a Secure cookie is never sent back and nobody could sign in.
- **Sign-out:** POST only, with the CSRF token.

### New section: Two-step sign-in for Admins  *(after the Passwords section)*  **[STEP 9: rewrite from the code]**
The point to keep: **the database must see an Admin identity only after both steps.** `DatabaseIdentityMiddleware` sends `app.user_id` for any signed-in session, and `app_role()` answers `admin` for an Admin's id. So the password step of an Admin's sign-in stores only a pending id in the session, and `login()` is called after a correct code. Between the two steps the visitor is Public to the database. Cover: setup forced at first sign-in; recovery codes shown once and usable once; `reset_2fa`; django-otp's unconfirmed-device rule (a device set up but never confirmed is ignored); and **the staff login page**: say how `/staff/login/` is closed (see review finding 1), because the stock admin login would call `login()` after the password alone.

### Additions to "5. Limitations"
- Lockout by email lets someone lock a known account for 15 minutes; accepted (the alternative, locking by IP, fails on shared networks). One guess each at many emails from one address is not stopped.
- TOTP secrets are stored in plain text by django-otp, so database backups contain them. **[STEP 9]**
- Failed-sign-in rows keep an IP address and browser for up to 15 minutes.
- Email delivery is development-only until Phase 7: links print to the runserver console.
- **[if still true at step 12]** The 30-minute limit is enforced by a middleware, not the database, so a bypass of the middleware would not be caught by RLS.

### Additions to "6. SQLSTATEs and messages the UI should translate"
**[STEP 6]** Add the 42501 a Steward or Admin membership submitted at registration would raise, and say that the form ignores a submitted role, so the user never sees it.

---

## 3. Skeleton for `docs/session-8-progress.md`
Same shape as `docs/session-7-progress.md`.

```markdown
# Session 8 progress: accounts (Fedora)

**Status (<date>):** <merged into main as PR #n | on feature/accounts>; `manage.py test tests core` passes (TBD tests, run in `envdb_test`). Anyone can register (always as an Analyst), sign in and out, and reset a password; Admins use two-step sign-in; Stewards and Admins are signed out after 30 idle minutes and can reach /staff/. <one sentence on what it unlocks: the Analyst switch on site pages, A-01 to A-10, the watchlist, "Follow this site".>

## Steps
One step per commit, each explained, reviewed by Kayden, then tested and broken on purpose.

| Commit | Step | What |
|---|---|---|
| `794d1ba` | 0 | The plan |
| `80f99dc` | 1 | Argon2, 12-character minimum, sign-in URLs, cookie flags |
| `3787230` | 2 | `core_account` and `core_accounttoken` (migration 0026): grants, audit, outside RLS |
| `e1dea9f` | — | Compose project name pinned so worktrees share the database |
| `a3168eb` | 3 | `create_admin` |
| `f8d74c5` | — | Package vetting, hash pins and the five account emails (Sonnet, alongside) |
| `9bde02c` | 4 | Sign in and sign out (G-02), the signed-in header (G-01) |
| `ce420dc` | — | The account page templates, G-03 to G-08 (Sonnet, alongside) |
| `8f84b6f` | 5 | Lockout: django-axes, tries left and the locked state; migration 0027 |
| TBD | 6 | Register and confirm email (G-03 to G-05) |
| TBD | 7 | Password reset (G-06) |
| TBD | 8 | Staff access from groups; idle sign-out (G-09) |
| TBD | 9 | Two-step sign-in for Admins (G-07) |
| TBD | 10 | My account (G-08) |
| TBD | 11 | End to end: the Analyst switch appears when signed in |
| TBD | 12 | Docs: this file, `docs/security.md`, decisions D84 to D92 |

### Decisions (D84–D92, in the project record)
<one line each, from section 1 above>

### Research worth keeping
- django-axes 9.0.0 defaults differ from S4 (limit 3, lock by IP); the settings the project uses and why are in `config/settings.py` and D86.
- Axes' `AccessAttempt` always stores IP and browser, even locking by email only; "no history of IP addresses" is true only after the 15 minutes.
- django-otp 1.7.5 ignores unconfirmed devices (its changelog, PR #195): create the TOTP device unconfirmed and confirm it after the first correct code.
- <anything learned at steps 6 to 10>

### Verified
<what was checked against a real run: Kayden's section 7 checklist of the plan, headless Chrome at desktop and phone width on port 8765; fill in when done>

### Worth knowing
- The email is the sign-in name (`username = email`, lower case), and a user's username is limited to 150 characters.
- The account pages' content for each state is listed in `docs/session-8-page-templates.md`; the emails in `docs/session-8-email-templates.md`.
- <review findings that became code or tests: see docs/session-8-review-findings.md>

## Next
<Analyst screens A-01 to A-10; the staff screens (S-12 users list); SMTP and HTTPS in Phase 7>
```

---

## 4. Things that will not stay true unless checked at step 12
- Counts: tests and migration numbers; the "5 Implementation" status line.
- D87 to D90 describe the plan, not code: step 8 to 10 may change them (for example if `/staff/login/` is redirected, or if the email change updates the username).
- Section 2's grants table must be compared with the final `tests/security/tables.py` and the 0026 and 0027 SQL.
- The review file (`docs/session-8-review-findings.md`) is a working note: fold what was acted on into the progress file and delete or archive the rest.
