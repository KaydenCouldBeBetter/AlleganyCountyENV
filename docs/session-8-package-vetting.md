# Session 8 package vetting (A-9)

**Checked:** Nov 27, 2026, from PyPI's JSON API, each project's changelog and source on GitHub. Nothing was installed into the project.
**Paste-ready pins:** `docs/session-8-requirements-additions.txt` (append to `requirements.txt`; argon2-cffi is already pinned there).

## Verdict
All three packages are fine to pin at the versions in the plan. Four things in the plan need a change before step 5 (lockout) and step 9 (two-step sign-in); they are in "Findings that change the plan" below.

| Package | Pin | Released | Age | License | Python | Django 6.1 | Dependencies beyond what's pinned |
|---|---|---|---|---|---|---|---|
| django-axes | 9.0.0 | Oct 30, 2026 | 28 days | MIT | ≥ 3.11 | Classifier + changelog ("Add Django 6.1 support") | none (`django`, `asgiref` already pinned) |
| django-otp | 1.7.5 | Oct 16, 2026 | 42 days | Unlicense | ≥ 3.8 | In its CI matrix (`pyproject.toml`: 5.2, 6.0, 6.1); no PyPI classifier | none (its `segno` and `qrcode` are optional extras) |
| segno | 1.6.6 | Mar 12, 2025 | 20 months | BSD (classifier; the `license` field is empty) | ≥ 3.5 | Not a Django package | none on Python ≥ 3.10 (`importlib-metadata` only below 3.10) |

- **Newer releases exist only for axes:** 9.1.0 came out Nov 22 (5 days old), so 9.0.0 stays. 9.1.0 only adds Python 3.15 and PyPy support plus small fixes. Revisit it in a few weeks. django-otp 1.7.5 and segno 1.6.6 are the latest releases.
- **Publisher:** django-axes 9.0.0 was published from `django-commons/django-axes` by its `release.yml` GitHub workflow (PyPI attestation present). The project moved from Jazzband to Django Commons in 9.0. django-otp and segno have no PyPI attestations; that is normal, so I recorded it rather than treating it as a problem. django-otp's repository is `django-otp/django-otp`; segno's is `heuer/segno`.
- **Hashes:** both the wheel and the source archive hash for each, copied from PyPI's JSON by script. The combined `requirements.txt` plus the additions passed `pip download --require-hashes --only-binary=:all:` on Linux x86_64, Python 3.14.10, so the dependency closure is complete there. I did not test macOS or Python 3.12.

## Findings that change the plan

1. **axes defaults do not match S4. Set these explicitly (A-3):**
   - `AXES_FAILURE_LIMIT = 5` (default is 3).
   - `AXES_LOCKOUT_PARAMETERS = ["username"]`. The default locks by IP, which is the shared-network problem the plan wants to avoid. The older `AXES_ONLY_USER_FAILURES` is deprecated, so don't use it.
   - `AXES_COOLOFF_TIME = timedelta(minutes=15)` **and `AXES_USE_ATTEMPT_EXPIRATION = True`.** Without the second setting, the cool-off is an inactivity timer, not "5 failures in 15 minutes": a slow trickle of failures would never expire.
   - `AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT` defaults to `True`: every failed attempt during a lockout pushes the unlock time out again. Combined with lock-by-email, someone who keeps guessing at a known address keeps it locked. Decide on purpose; setting it to `False` keeps the lock to a fixed 15 minutes, which matches the plan's "accepted risk" wording better.
   - `AXES_RESET_ON_SUCCESS = True` (default `False`), so a good sign-in clears earlier failures.
   - Lockout responds with HTTP 429 by default; the G-02 "locked out" state needs `AXES_LOCKOUT_TEMPLATE` or a lockout callable if we want our own page.
2. **Email case.** Axes tracks the username string as typed. `Kayden@x.com` and `kayden@x.com` would count as two accounts, so an attacker could dodge the limit by varying case. Set `AXES_USERNAME_CALLABLE` to lower-case the email (the database already treats emails case-insensitively through the `lower(email)` index). Add a test: 3 failures as `A@x.com` plus 2 as `a@x.com` lock the account.
3. **IP addresses are still stored.** The plan says "access log off, so no history of IP addresses is kept". `AXES_DISABLE_ACCESS_LOG` turns off the successful sign-in log only. The `AccessAttempt` table (needed for lockout itself) always stores `ip_address` and `user_agent`, and its unique key is (username, ip_address, user_agent). Those rows go when the cool-off clears them, so the true statement is "no long-term history". Worth rewording in the plan and `docs/security.md`. Also leave `AXES_ENABLE_ACCESS_FAILURE_LOG` at its default (`False`), since that would keep every failure permanently. `AXES_SENSITIVE_PARAMETERS` defaults to masking username and IP in what gets logged.
4. **django-otp 1.7.5 changes how unconfirmed devices behave (A-4).** Its middleware now ends OTP verification on the next request if a device is unconfirmed (PR #195). Our flow should create the TOTP device with `confirmed=False` at setup and set it confirmed only after the Admin enters the first correct code; django-otp then ignores a half-finished setup by design. Our own two-step flow still has to avoid calling `login()` before the code, as the plan says; this change doesn't alter that.

## Minor notes
- axes 9.0 is a major version: Python ≥ 3.11 and Django ≥ 5.2 are fine here. Run `migrate` after upgrading (the plan's migration 0027 grants already depend on axes' migrations). Usernames longer than the field are now truncated before lookups; irrelevant for emails of normal length.
- django-otp stores TOTP secrets in plain text (already listed under Risks in the plan). Not changed in 1.7.5.
- segno draws the QR as SVG or PNG without Pillow; django-otp can use it through its `segno` extra, but we pin segno ourselves, so nothing else is needed.
- Not checked: macOS or Python 3.12 wheel availability (all three are pure-Python `py3-none-any`, so expect no problem), and the packages' own code beyond the pieces cited above.
