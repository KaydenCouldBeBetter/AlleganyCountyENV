# Session 8 progress: accounts (Fedora)

**Status (Nov 28, 2026):** on `feature/accounts` (steps 0–8) and `feature/accounts-overnight` (steps 9–12 and the review extras, built overnight while Kayden was away; not yet reviewed or merged). `manage.py test tests core` passes (858 tests, run twice in `envdb_test`). Anyone can register (always as an Analyst) and confirm their email, sign in and out with a lockout, and reset a password; Admins use two-step sign-in; Stewards and Admins reach `/staff/` and are signed out after 30 idle minutes; everyone has My account. This makes the Analyst "Include provisional data" switch on the site pages reachable, and is what the Analyst screens (A-01 to A-10), the watchlist and "Follow this site" build on. Plans: `docs/session-8-accounts-plan.md` (steps 0–8) and `docs/session-8-overnight-plan.md` (steps 9–12).

## Steps
One step per commit, each planned, tested twice in full, broken on purpose, and looked at in headless Chrome at 1440 and 390 px where it has pages. Steps 0–8 were each explained and reviewed by Kayden before they were built; steps 9–12 were built overnight from the agreed plan and are for review.

| Commit | Step | What |
|---|---|---|
| `794d1ba` | 0 | The plan |
| `80f99dc` | 1 | Argon2, 12-character minimum, sign-in URLs, cookie flags |
| `3787230` | 2 | `core_account` and `core_accounttoken` (migration 0026): grants, audit, outside RLS |
| `e1dea9f` | — | Compose project name pinned, so worktrees can't swap the database |
| `a3168eb` | 3 | `create_admin` |
| `f8d74c5` | — | Package vetting, hash pins and the five account emails (Sonnet, alongside) |
| `9bde02c` | 4 | Sign in and sign out (G-02), the signed-in header (G-01) |
| `ce420dc` | — | The account page templates, G-03 to G-08 (Sonnet, alongside) |
| `8f84b6f` | 5 | Lockout: django-axes, tries left and the locked state; migration 0027 |
| `37e2364`, `2f7700c` | — | The independent review of steps 2–6 and the step 12 drafts (Sonnet) |
| `adf97c9` | 6 | Register and confirm email (G-03 to G-05) |
| `f486fe2` | 7 | Password reset (G-06), which also lifts a lock |
| `dfb4666` | — | Review items 4, 6, 8 and 12, and the site-page test fixture that failed between 11 PM and midnight |
| `1114188` | 8 | Staff access by database role; `/staff/login/` closed; 30-minute idle sign-out (G-09) |
| `89ecdbb` | 9 | Two-step sign-in for Admins (G-07); django-otp and segno; migration 0028; `reset_2fa` |
| `ceae905` | 10 | My account (G-08): profile, email change by link, password change |
| `e0a508f` | — | Review items 9 and 10 (per-network email cap, `purge_unconfirmed`) and "Haven't confirmed your email?" |
| `988e2f4` | 11 | End to end: three journeys on the site-page fixture |
| `a8d61be` | 12 | Docs: this file, `docs/security.md` sections 9–12, decisions D84–D93, README |
| — | — | `docs/session-8-overnight-report.md`: what the night did, what to check, how to merge |

### Decisions (D84–D93, in the project record)
D84 email confirmation before sign-in · D85 `core_account` and `core_accounttoken` outside RLS · D86 lockout by email with django-axes · D87 two-step sign-in for Admins, our own flow · D88 staff site by database role, `/staff/login/` closed · D89 2 weeks for Analysts, 30 idle minutes for staff · D90 email change by link, username with it · D91 `create_admin` · D92 hash-pinned packages, Argon2, cookies · D93 per-network email cap and `purge_unconfirmed`.

### Research worth keeping
- django-axes 9.0.0's defaults differ from S4 (limit 3, lock by IP); the settings used and why are in `config/settings.py` and D86. Its `AccessAttempt` always stores IP and browser, even locking by email only. When a failure locks the email, axes' middleware answers with the lockout page itself, after the view has run, so My account's "signed out" path ends on the locked sign-in page.
- django-otp 1.7.5 ignores unconfirmed devices (its PR #195): the authenticator is created unconfirmed and confirmed by the first correct code. Its login views and `OTPMiddleware` sign in after the password, so only its models are used. A TOTP code is accepted once (`last_t`); tests reset it.
- Django's password-reset token includes the last sign-in time, so signing in ends any reset link sent before it.
- Django's `UserAttributeSimilarityValidator` only sees `username`, `first_name`, `last_name` and `email`; the full name lives in `core_account`, so every password form passes it in.
- The database already refuses superusers (`auth_user_no_superuser`) and the last active Admin's deactivation (`protect_last_admin`); tests that need a second Admin add one first.
- Importing a `TestCase` class into another test module makes unittest run its tests again there; `tests/accounts/test_end_to_end.py` imports modules instead.

### Verified
- Tests: 858, twice, after each step; 46 deliberate breaks across steps 5 to 11, each caught by the test meant for it.
- Headless Chrome at 1440 and 390 px: every account page in every state (sign-in, locked, expired, register, check your email, link results, reset, two-step setup, code, recovery codes, My account with errors and pending email, the account menu, the 403 page, an Analyst's site page with provisional data on): no sideways scroll, no duplicate ids, no console errors. Two problems were found this way and fixed: the "My account" link was white on the white menu, and a refused code stayed in the box.
- **Not verified:** scanning the QR code with a real authenticator app (no decoder was available; the code is drawn by segno from django-otp's own `otpauth://` URI, and the tests confirm with codes computed from the same key); anything in the real `envdb` after step 8 (migrations 0028 and the overnight work were applied only to `envdb_test`); real email delivery (Phase 7).

### Worth knowing
- The email is the sign-in name (`username = email`, lower case), at most 150 characters.
- My account is `/accounts/profile/` (the plan said `/account/`, which would have needed a second `accounts` URL namespace).
- Content of each account page and email: `docs/session-8-page-templates.md`, `docs/session-8-email-templates.md`. Review findings and what became of them: `docs/session-8-review-findings.md` (all twelve acted on; 11 is a documented limitation).
- Phase 7 needs: SMTP (and sending in the background), HTTPS (`DJANGO_HTTPS=1`), a shared cache for the email limits, the real client address through Caddy for the email cap and axes, and a daily `purge_unconfirmed`.

## Next
The Analyst screens (A-01 to A-10); the staff screens (S-12 users list, including "reset two-step" and switching off an unconfirmed account); Phase 7 as above.
