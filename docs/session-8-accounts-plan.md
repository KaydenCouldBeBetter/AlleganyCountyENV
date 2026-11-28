# Session 8 plan: accounts (G-01 variants, G-02 to G-09)

**Built (Nov 28):** steps 0–12, the last ones overnight on `feature/accounts-overnight` (`docs/session-8-overnight-plan.md`); what happened in `docs/session-8-progress.md`.

**Branch:** `feature/accounts` off `main` (pull PR #9 first) · **Written:** Nov 27, 2026 · **Status:** questions answered by Kayden Nov 27 (every recommendation in section 2 accepted); ready to build.

Goal (US-05, US-05b, US-19 in part, NFR S1, S3, S4, S10; D11, D12, D23, D38, D39):
- Anyone can register, and always becomes an Analyst.
- Everyone can sign in and out, and reset their password.
- Admins use two-step sign-in.
- Stewards and Admins are signed out after 30 idle minutes, and can reach `/staff/`.

This unlocks the provisional switch on the site pages (built, unreachable today), the Analyst screens (A-01 to A-10), the watchlist and notifications, and "Follow this site".

## 0. Where things stand (`main`, Nov 27)
**Already in the database (sessions 3–4):**
- **Identity:** `DatabaseIdentityMiddleware` sends `app.user_id`. `app_role()` derives the role from Django groups, and an inactive user counts as Public.
- **Memberships:** `auth_user_groups` row-level security lets anyone add an **Analyst** membership. Steward and Admin grants and all removals are Admin-only (D39).
- **Account table rules:** `auth_user` has a unique `lower(email)` index (0004) and the CHECK `is_superuser = false` (D38).
- **Last Admin:** the `protect_last_admin` trigger stops the last active Admin being removed or deactivated.
- **Audit:** `auth_user` and `auth_user_groups` changes are audited. Passwords are never copied.
- **Grants:** `envdb_web` has SELECT/INSERT/UPDATE on `auth_user` and SELECT/INSERT/DELETE on `auth_user_groups`. Django's own tables stay outside row-level security (trap 4).

**Not built:**
- No sign-in, register, reset or account pages. The header has no Sign in link.
- **`create_admin` does not exist**, though D12 and 0004 name it.
- Passwords use Django's default PBKDF2, but S1 asks for **Argon2**. `MinimumLengthValidator` is at Django's default **8**, but S1 asks for **12**.
- No lockout (S4), no two-step sign-in (S10), no staff idle timeout (S3).
- **`is_staff` is still open** (session 3): a promoted Steward or Admin gets a 403 at `/staff/`.
- Email: the console backend (D23) is already set through `MAILERS` in `config/settings.py`.

**Mockup fields:**
- **Sign in:** email, password.
- **Register:** full name, email, organization (optional), password, confirm password.
- **My account:** full name, email, organization, change password (current, new, confirm), role (read-only).

## 1. Pages and routes
| Screen | Route | Template | Notes |
|---|---|---|---|
| G-01 header | all pages | `includes/header.html` | Signed out: Sign in. Signed in: account menu (My account, Sign out). Steward and Admin also get a Staff link. Bell and Analyze stay hidden until notifications and A-01 exist (earlier default). |
| G-02 Sign in | `/accounts/login/` | `accounts/login.html` | Email + password. One error for either field. "Attempts left" and locked-out states. Keeps the typed email. Safe `?next=`. |
| Sign out | `/accounts/logout/` (POST only) | — | Django's `LogoutView`. A form button in the account menu. |
| G-03 Register | `/accounts/register/` | `accounts/register.html` | Any submitted role is ignored. An email already registered gets the same "check your email" page, plus an "already have an account" email. |
| G-04 Check your email | `/accounts/verify/sent/` | `accounts/verify_sent.html` | Resend with a 60 s cooldown; the newest link replaces older ones. |
| G-05 Verified / expired | `/accounts/verify/<token>/` | `accounts/verify_result.html` | Links last 24 h. |
| G-06 Password reset | `/accounts/password-reset/…`, `/accounts/reset/<uidb64>/<token>/` | `registration/password_reset_*.html` | Django's built-in views, styled. Same "sent" page whether or not the email exists. Changing the password signs out other sessions (Django does this through the session hash). |
| G-07 Two-step sign-in | `/accounts/2fa/setup/`, `/accounts/2fa/verify/` | `accounts/2fa_setup.html`, `accounts/2fa_verify.html` | Admins only (A-4). Recovery codes shown once at setup (the optional mockup gap). |
| G-08 My account | `/account/` | `accounts/profile.html` | Name and organization editable, email per A-7, change password, role with what it allows (read-only). |
| G-09 Session expired | `/accounts/login/?expired=1&next=…` | variant of `login.html` | Info banner, email prefilled. |

New Django app **`accounts`** for the views, forms and templates. Models stay in `core`, so every project migration remains in one numbered sequence, as with `web`.

## 2. Questions for Kayden (my recommendation first)
**Answers, Nov 27, 2026:**
- **A-1:** verify the email before signing in.
- **A-2:** a new `core_account` table.
- **A-3:** django-axes 9.0.0, locking by email.
- **A-4:** two-step sign-in for Admins only, using our own flow.
- **A-5:** staff access from groups.
- **A-6:** 2 weeks for Analysts, 30 idle minutes for staff.
- **A-7:** email change with confirmation.
- **A-8:** `create_admin` only when no active Admin exists.
- **A-9:** exact versions plus `--hash` lines.

- **A-1 Must an account verify its email before it can sign in?**
  - *Recommended: yes.* A new account is created with `is_active = false` and switched on by the link. Django then refuses the sign-in, and the database already treats an inactive user as Public, so nothing new needs enforcing. The account row (A-2) records `email_verified_at`, so the staff user list can tell "never verified" from "deactivated by an Admin".
  - *Alternative:* sign-in works at once, and verification is only shown as a flag. US-05b is a Should.
- **A-2 Where do full name, organization and verification state live?**
  - *Recommended:* a new table, `core_account`, one row per user: `full_name`, `organization`, `email_verified_at`, `verify_token_hash`, `verify_sent_at`. It sits **outside row-level security**, like `auth_user`, because the verification link is opened while signed out. It's audited, with the token hash stripped the way passwords are, and listed in `tests/security/tables.py` as unprotected on purpose.
  - Django's `first_name`/`last_name` stay blank: the mockups use one "Full name" field.
- **A-3 Sign-in lockout (S4: 5 failures in 15 min).**
  - *Recommended:* **django-axes 9.0.0**: MIT license, published Oct 30, 2026 (4 weeks old), lists Django 6.1. Use the newest release that is a few weeks old; 9.1.0 is only 5 days old. Read the 9.0 changelog before pinning it, since it's a new major version.
  - Configuration: lock by **email only, not IP**, so a shared campus or library address can't lock people out together. Lock for 15 minutes. **Access log off**, so no history of IP addresses is kept. Its tables sit outside row-level security (sign-in happens before identity is known), with explicit grants.
  - **As built (step 5, Nov 27), two corrections to the line above:**
    - **IP addresses are kept, briefly.** axes stores each failure's IP address and browser in `axes_accessattempt` (its lock key is email, IP and browser). The row goes when its 15 minutes pass or the next good sign-in clears it. So there's no *long-term* IP history: the success log and failure log are off, and the web role has no grants on them.
    - **How it counts:** a failure count lives until 15 minutes pass with no new failure on it, so five failures spread over an hour still lock. That's stricter than "5 in 15 minutes".
  - **The lock is a fixed 15 minutes:** failures during it aren't counted, so guessing on doesn't extend it.
  - **Silenced warning:** axes's system check W006 ("no ip_address") is silenced on purpose. Counting by email alone can't be dodged by rotating browsers (tested). It doesn't stop one guess each at many emails from one address, which A-3 accepted.
  - *Alternative:* a small table of our own (about 40 lines plus tests). No dependency, but it's our own security code to maintain.
- **A-4 Two-step sign-in for Admins (S10).**
  - *Recommended:* **django-otp 1.7.5** (Unlicense, Oct 16, 2026): TOTP plus single-use recovery codes. The QR code is drawn by **segno 1.6.6** (BSD, pure Python, no Pillow).
  - **Important: our own two-step flow, not django-otp's default.** django-otp's default signs the user in first and then marks them verified. In between, `DatabaseIdentityMiddleware` would send the Admin's id, and `app_role()` would answer `admin` for someone who has passed only the password. Instead, the password step for an Admin stores a pending id in the session and calls `login()` only after a correct code. The database never sees an Admin identity before both steps.
  - Setup is forced at an Admin's first sign-in.
  - Lost device: use a recovery code, or another Admin or `manage.py reset_2fa <email>` (CLI) removes the device.
  - Limitation to record: django-otp stores the TOTP secret in plain text, so database backups contain it.
  - *Question:* Admins only (the requirement), or Stewards too?
- **A-5 How do Stewards and Admins get into `/staff/` (the session-3 `is_staff` question)?**
  - *Recommended:* a custom `AdminSite.has_permission`. It admits an active user whose groups include Steward or Admin, with Admins also past two-step sign-in. `is_staff` is never used, because groups sit under row-level security and `is_staff` doesn't (D42).
  - What each role may do inside the admin (Django model permissions per group) comes with the staff screens, not this session.
  - *Alternative:* a trigger that keeps `is_staff` in step with group membership.
- **A-6 How long do sessions last?**
  - *Recommended:* Analysts keep Django's default, 2 weeks (the mockups have no "Keep me signed in").
  - Stewards and Admins are signed out after **30 idle minutes** (S3). A small middleware keeps the time of their last request in the session. When it expires it signs them out and redirects to `?expired=1&next=…`.
- **A-7 Can someone change their email on My account?** The mockup shows it editable.
  - *Recommended:* yes, with the current password and a verification link sent to the new address. The address only changes once the link is used, and a notice goes to the old address.
  - *Alternative:* read-only for now ("ask an Admin").
- **A-8 `create_admin`.**
  - *Recommended:* an interactive command (email, full name, password typed through `getpass`, so it never shows in shell history) that runs on the `migrator` alias. Under the web role, row-level security would refuse the Admin membership.
  - It creates a verified, active Admin, and only when **no active Admin exists**. Later Admins are promoted in the staff site. Two-step setup happens at first sign-in.
- **A-9 Packages.**
  - argon2-cffi 25.1.0 (MIT, Jun 2025), django-axes 9.0.0, django-otp 1.7.5 and segno 1.6.6, pinned in `requirements.txt`.
  - Before pinning, check each one's publisher, changelog and Django 6.1 support.
  - Hashes: a hash-pinned requirements file, if you want the same check we did for Chart.js.

## 3. Settings and database
- **Settings:**
  - Put `Argon2PasswordHasher` first in `PASSWORD_HASHERS`. Existing PBKDF2 hashes upgrade at the next sign-in.
  - Set `MinimumLengthValidator` `min_length` to 12.
  - Add `LOGIN_URL`, `LOGIN_REDIRECT_URL` and `LOGOUT_REDIRECT_URL`.
  - Add the axes middleware and backend, and the otp apps.
  - Cookies: `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` and HSTS are read from the environment and switched on in Phase 7 (HTTPS). `HttpOnly` and `SameSite=Lax` are on now.
- **Migration 0026:** `core_account`, its grants (SELECT, INSERT, UPDATE for `envdb_web`), and an audit trigger that strips `verify_token_hash`.
- **Migration 0027:** grants on the axes and otp tables for `envdb_web`. It must depend on those apps' own migrations.
  - These tables are not audited. Sign-in failures and device secrets don't belong in the audit log.
  - They're added to the unprotected list with a comment saying why.
- **No policy changes are needed for registration.** `join_analyst_or_admin` already lets a signed-out visitor add an Analyst membership and nothing else. A test proves that a Steward or Admin membership submitted during registration is refused by the database (42501), not just ignored by the form.

## 4. Decisions to record (D84 onward, numbered when written; check origin first)
Email verification gate (A-1), `core_account` (A-2), lockout (A-3), the two-step flow keeping Admins Public to the database until both steps pass (A-4), staff access from groups (A-5), session lengths (A-6), email change (A-7), `create_admin` (A-8), package pins (A-9).

## 5. Out of scope
- Sending real email (an SMTP provider, Phase 7). Development prints links in the runserver console.
- Notification bell and count (with `notify_exceedance`).
- Model permissions inside the staff site, and the users list S-12 (staff screens).
- RSS and email alerts.
- Signing in with a username, or social sign-in.

## 6. Build steps (one piece at a time; each explained, reviewed by Kayden, then tested)
0. `git pull origin main`, then `git switch -c feature/accounts`.
1. **Settings:** Argon2, 12-character minimum, sign-in URLs, cookie flags. `argon2-cffi` added to requirements. Tests: the hasher in use, an 11-character password refused.
2. **`core_account`:** model, migration 0026, grants, audit stripping. Security tests: web-role grants, token hash absent from the audit log, the table on the unprotected list.
3. **`create_admin`:** command plus tests. Refuses when an active Admin exists; the Admin membership is written through the migrator; the password never appears in output.
4. **Sign in and sign out (G-02) and the header variants (G-01).** Tests: one error message for either field, safe `next`, POST-only sign-out, each role's header.
5. **Lockout:** axes, "attempts left" and the locked state. Tests: the 5th failure locks, unlocks after 15 min (time moved forward in the test), lock by email not IP.
6. **Register and verify (G-03, G-04, G-05).** Tests:
   - A submitted role is ignored.
   - A Steward membership is refused by the database (42501).
   - A duplicate email gets the same page plus a notice email.
   - The newest link wins; a link expires after 24 h; resend cools down for 60 s.
7. **Password reset (G-06).** Tests: no enumeration (same response either way), the reset signs out other sessions, an expired link shows its own state.
8. **Staff access and idle timeout (G-09).** Tests: an Analyst gets a 403 at `/staff/`; a Steward gets in; after 31 idle minutes the redirect carries `expired` and `next`.
9. **Two-step sign-in for Admins (G-07).** Tests:
   - After the password step, a request runs as Public in the database (`app_role()` = public).
   - A wrong code; a recovery code works once.
   - `reset_2fa` removes the device.
   - Setup is forced at an Admin's first sign-in.
10. **My account (G-08).** Tests: profile save, password change (current password required), the email-change flow (A-7), role read-only.
11. **End to end:** a signed-in Analyst sees the provisional switch on a site page and Public doesn't. Browser check at desktop and phone width (headless Chrome on port 8765).
12. **Docs:** `docs/security.md` (account tables outside row-level security and why; the two-step flow), `docs/session-8-progress.md`, decisions in `project-record.md`.

## 7. Checks Kayden runs at the end
`pip install -r requirements.txt` · `manage.py migrate --database=migrator` · `manage.py test tests core` · `manage.py create_admin` · register an Analyst (link in the console) · sign in as each role · fail 5 sign-ins on purpose · set up two-step sign-in on a phone authenticator app.

## 8. Risks
- **Lockout by email lets someone lock a known account for 15 minutes.** Accepted: this is the usual trade, and the alternative (lock by IP) fails on shared networks.
- **TOTP secrets are stored in plain text**, and backups contain them (A-4).
- **Email delivery is unsolved until Phase 7.** Verification and reset work in development only through the console.
- **Third-party migrations** must run before 0027's grants. Two machines and the qwen checkouts number migrations and decisions independently, so check `origin` before numbering.
- **`envdb_test` is shared with the qwen checkouts.** A careless test there can wipe seed rows and break this branch's tests.
