# Session 8 overnight plan (Nov 27–28, 2026)

**Written by:** Opus, working alone overnight at Kayden's request (Nov 27, 11:30 PM). **Branch:** `feature/accounts-overnight`, from `feature/accounts` at `1114188`. Local commits only; nothing pushed.

**Kayden's answers before leaving:** migrate and test in `envdb_test` only (the real `envdb` is untouched; one `migrate --database=migrator` in the morning); install django-otp 1.7.5 and segno 1.6.6 into `.venv` from hash-pinned requirements; work on a new branch; also do review items 9 (per-IP cap), 10 (`purge_unconfirmed`), 11 (Limitations note) and the "Haven't confirmed your email?" link.

**Order:** step 9 (two-step sign-in), step 10 (My account), the review extras, step 11 (end to end), step 12 (docs). Each step is planned here before it is built, then built in pieces, tested twice in full, checked by breaking the code on purpose, and looked at in a browser where it has pages. What happened is in `docs/session-8-overnight-report.md`.

---

## Step 9: two-step sign-in for Admins (G-07; A-4, NFR S10, draft D87)

**The rule to keep:** the database sees an Admin identity only after both steps. `DatabaseIdentityMiddleware` sends `app.user_id` for any signed-in session, and `app_role()` answers `admin` for an Admin's id, so `login()` must not run until the code is right.

**Flow**
1. **Password step** (`SignInView.form_valid`). After the password is accepted, ask the database whether this user is an Admin. The visitor is still Public, and Public can't read anyone's memberships (row-level security), so a new SECURITY DEFINER function `app_user_is_admin(user_id)` answers just that one yes/no (migration 0028; EXECUTE for `envdb_web` only).
   - Not an Admin: `login()` as today.
   - Admin: no `login()`. Rotate the session key (no fixation), and store a *pending* record in the session: user id, auth backend, the user's session-auth hash (so a password change between the steps ends it), start time, the safe `next`, and wrong tries so far. Redirect to setup (no confirmed authenticator yet) or to the code page.
2. **Pending rules:** it lasts 10 minutes; 5 wrong codes end it ("Sign in again"); it ends if the user is deactivated, stops being an Admin, or their password changes. django-otp's own throttle also applies (1, 2, 4, 8… seconds after each wrong code, kept on the device in the database, so starting a new pending doesn't reset it); a throttled try says how long to wait and doesn't count as one of the 5.
3. **Setup** (`/accounts/2fa/setup/`, forced at an Admin's first sign-in): a TOTP device is created **unconfirmed** (django-otp 1.7.5 ignores unconfirmed devices, vetting note 4). The page shows the QR code (segno SVG of our own `otpauth://` URI, the only `|safe` in the templates) and the key in groups of four. The first correct code confirms it, makes 10 single-use recovery codes (django-otp static device; any earlier ones are replaced), signs in, and shows the codes **once** on `/accounts/2fa/recovery-codes/` (taken out of the session as they are shown). Reloading setup within the same pending keeps the same key; a new pending starts a new key and removes the old unconfirmed device.
4. **Code page** (`/accounts/2fa/verify/`, `?recovery=1` for a recovery code): a correct 6-digit code or unused recovery code signs in. A used recovery code is deleted; a message says how many are left.
5. **After both steps:** `login()`, then the session records which device passed (its django-otp persistent id). A new middleware, `AdminSecondStepMiddleware` (after the identity middleware, before the idle sign-out), signs out any Admin session without a valid record: a session started before step 9, someone promoted to Admin while signed in, or a device removed by `reset_2fa`. Its one query under the Admin identity is the role check, as for the idle sign-out.
6. **`manage.py reset_2fa --email`** (migrator, one transaction): removes the user's authenticator and recovery codes; their next sign-in sets up again, and any Admin session they had ends at its next request (step 5). "Another Admin can reset it" in the staff site comes with the users screen (S-12).

**Database (0028, depends on `otp_totp` 0003 and `otp_static` 0003):**
- `envdb_web`: SELECT, INSERT, UPDATE, DELETE on `otp_totp_totpdevice` and `otp_static_staticdevice`; SELECT, INSERT, DELETE on `otp_static_statictoken`. Nothing for import or readonly.
- Not audited and outside row-level security, like `core_accounttoken`: they hold secrets, and the steps run before the database knows who is asking. Listed as unprotected in `tests/security/tables.py`.
- `app_user_is_admin(bigint)`: owned by `envdb_definer`, `SET search_path`, EXECUTE revoked from PUBLIC and granted to `envdb_web` only. It answers for active users only.
- Recorded limitation (already in the plan's risks): TOTP secrets and recovery codes are stored in plain text by django-otp, and backups contain them.

**Settings:** the three django-otp apps; `OTP_TOTP_ISSUER = 'Allegany Env Data'`; `OTP_ADMIN_HIDE_SENSITIVE_DATA = True` (django-otp's own admin pages, which no role has permission to open yet, would otherwise show keys). django-otp's own `OTPMiddleware` and login views are **not** used: they sign in after the password.

**Tests** (`tests/accounts/test_two_step.py`):
- Stewards and Analysts sign in with a password alone.
- After an Admin's password, the session has no user, `/staff/` redirects to sign-in, and the database role for that session is `public`.
- First sign-in goes to setup; the QR is an SVG with no script; a wrong code is refused; the right code confirms the device, shows 10 codes once, and signs in.
- Next sign-in goes to the code page; wrong code, then right code (throttle off for that test); throttled tries say to wait; 5 wrong codes end the pending.
- A recovery code works once and the count goes down.
- Pending ends after 10 minutes, after a password change, after deactivation.
- An unconfirmed device from an abandoned setup is ignored (the next sign-in sets up again).
- An Admin session without the record (force_login) is signed out; `reset_2fa` removes the devices and ends the session.
- Grants: exactly the list above, and nothing for import and readonly; the function is executable by the web role only.
- Existing tests that sign in as the Admin fixture pass the second step through a test helper that gives the fixture a confirmed device.

---

## Step 10: My account (G-08; A-7; review findings 2 and 5)

**Page:** `/accounts/profile/` (name `accounts:profile`, the name the template contract uses; the plan's `/account/` would need a second `accounts` namespace, so the route moved under `/accounts/`). Signed-in users only (others go to sign-in with `next`). The header's account menu and the phone menu get a "My account" link.

**Profile form** (`action=profile`): full name, organization, email, and a **current password box used only when the email changes** (A-7 asks for it, and the notice email says the change was made "using your password"; the template had no box, so one is added under Email, labelled for that purpose).
- Name and organization save at once ("Profile saved. Your changes are live.", the G-08 wording).
- A changed email (lower-cased, compared case-insensitively) needs the current password, then:
  - a one-time link (the `email_change` purpose of `core_accounttoken`, 24 hours, a newer request replaces it) goes to the **new** address (`email_change_confirm`), and a notice to the **old** address (`email_change_notice`, the new address masked like `r***@example.org`, with the reset link);
  - the page shows "Confirm your new email… stays the same until you use it" while the link is waiting;
  - if the new address already belongs to another account, the page and the notice are the same but no link is sent (no way to probe which emails have accounts from here either); at most one confirmation email a minute per address.
- **The link** (`/accounts/email/<token>/`, works signed out, then a result page without the token): under an advisory lock on the address, re-check that no other account uses it as email **or username** (review 2: username is only case-sensitively unique in Django), then change **both** `email` and `username` in one transaction and use up the link. States: changed, expired, doesn't work, and "already in use" (someone took it meanwhile). The session stays signed in (Django's session hash comes from the password, not the username).

**Password form** (`action=password`): current password, new password twice, with the shared rules (name and email). Success keeps this session (`update_session_auth_hash`), signs out every other session, and an Admin keeps their second-step record (it names the device, not the password).

**Review 5, wrong current passwords:** both current-password checks go through `authenticate()`, so django-axes counts a wrong one against this email exactly like a failed sign-in. The 5th wrong one in a row signs the session out and sign-in pauses for 15 minutes ("Too many wrong passwords…"). Someone holding a stolen session can't guess the password here without limit.

**Role panel:** the database role (`app_role()`), its label and the template's list. The "since" date is left out: memberships have no date column (the audit log has it, but reading it is Admin-only); noted for the staff screens.

**Tests** (`tests/accounts/test_profile.py`): sign-in required; name and organization saved, blank name refused; email change needs the right current password; pending banner; link to the new address, masked notice to the old; the address and username change only when the link is used, after which the new email signs in and the old doesn't; a taken address gets the same page and no link; taken in between → "already in use"; expired and replaced links; password change keeps this session and ends others; wrong current passwords count toward the lock and the 5th signs out; the role panel for each role; the header link.

---

## Review extras (Kayden asked for all four on Nov 27)

**Review 9, a per-network cap on account emails.** Every page that sends an email to an address the visitor types (register, "Send the link again", password reset) shares one budget per IP address: 10 an hour (`ACCOUNTS_EMAILS_PER_IP_PER_HOUR`). The 11th gets the same page with "Too many requests from your network in the last hour. Try again later." and status 429, and nothing is sent or created. The cap is per network, not per address, so it reveals nothing about accounts. Counted in the cache like the once-a-minute limits (so the same Phase 7 note applies: a shared cache when there are several workers). The address is `REMOTE_ADDR`; behind Caddy in Phase 7 that is Caddy's own address unless the real client address is passed on, so Phase 7 must set that up (and the same applies to django-axes's records). Sign-in is not capped here; axes covers it per email.

**Review 10, `manage.py purge_unconfirmed --days 7`** (migrator, one transaction, `--dry-run` to only count). Removes accounts that never confirmed and whose verification link was sent more than N days ago (inactive, no `email_verified_at`, holding a link row: so an unconfirmed account that staff switched off, which has no link row (review 8), stays, and its address stays blocked). Also removes email-change links that expired more than N days ago. Prints counts only, never addresses. The "lives a day at most" comment in `core/sql/0026_accounts.sql` becomes true-ish: corrected to say links are removed when used, replaced, or by this command. Scheduling it (a daily job) is Phase 7.

**Review 11, Limitations note:** written into `docs/security.md` in step 12 with the other account notes.

**"Haven't confirmed your email?" on the sign-in page.** Under the form, for everyone (so it reveals nothing): a small disclosure with an email box and "Send the link again", posting to the existing resend view, which answers the same for any address and keeps its minute and the new per-network cap.

**Tests:** the 11th email request from one address is refused on all three pages and a different address still works; nothing is sent past the cap. purge: removes only old waiting accounts and old expired change links, keeps confirmed, switched-off, recent and active ones, `--dry-run` changes nothing, output has no addresses. The sign-in page shows the resend form to everyone and it reaches G-04.

---

## Step 11: end to end

Three journeys through the real pages, each from nothing to the thing the accounts work unlocks, on the site-page fixture (`tests/pages/test_site.py`, whose charted stream has a provisional reading):
1. **Analyst:** Public sees no provisional switch → register → the emailed link → sign in → the switch is there, off by default → switched on, the provisional 9 mg/L appears, flagged → My account says Analyst → sign out → the switch is gone again.
2. **Steward:** sign in → the header's Staff link → `/staff/` → 31 idle minutes → G-09 with the email filled in → sign in again → back where they were.
3. **Admin, first sign-in:** password → forced setup → first code → recovery codes once → `/staff/` → the site page with the switch; a session without the second step would be signed out.

Then a browser check (desktop 1440 and phone 390, headless Chrome) of the signed-in Analyst's site page with the switch on, rendered from the same journey.
