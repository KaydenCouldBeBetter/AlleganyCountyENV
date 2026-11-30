# Session 8 account pages: how to use the templates

**Written:** Nov 27, 2026 · **Built from:** `allegany-env-ui/screens/public-account/` (G-03 to G-08) and `templates/accounts/login.html` (G-02, the pattern) · **Emails:** `docs/session-8-email-templates.md`.

These are the page templates for plan steps 6, 7, 9 and 10, written ahead of their views. Nothing here edits `login.html`, `site.css`, `header.html` or any script. Styles that `site.css` doesn't cover are in a new `static/css/accounts.css`, loaded by the account pages only.

## Files
| Plan step | Screen | Template | Extends |
|---|---|---|---|
| 6 | G-03 Register | `accounts/register.html` | `accounts/auth_base.html` |
| 6 | G-04 Check your email | `accounts/verify_sent.html` | `auth_base` |
| 6 | G-05 Confirmed / expired / invalid | `accounts/verify_result.html` | `auth_base` |
| 7 | G-06 request, sent, set, dead link, done | `registration/password_reset_form.html`, `_done.html`, `_confirm.html` (valid and dead link), `_complete.html` | `auth_base` |
| 9 | G-07 setup, recovery codes, sign-in code | `accounts/2fa_setup.html`, `2fa_recovery_codes.html`, `2fa_verify.html` | `auth_base` |
| 10 | G-08 My account | `accounts/profile.html` | `base.html` (wider, two columns) |

Shared: `accounts/auth_base.html` (the centred panel, loads `accounts.css` and `password.js`) and `accounts/includes/` (`field.html`, `password_field.html`, `password_rules.html`, `error_summary.html`; each documents its arguments at the top). G-09 is `login.html` with `?expired=1`, which stays Opus's.

## URL names the templates use
The templates reverse these names, so they must exist (all under the `accounts` namespace unless noted). A missing one raises `NoReverseMatch` the first time that page renders, so each step's tests should render its page.

| Name | Route (plan) | Used by |
|---|---|---|
| `accounts:login` | `/accounts/login/` | exists |
| `web:home` | `/` | exists |
| `accounts:register` | `/accounts/register/` | register, verify pages |
| `accounts:verify_resend` | POST, for example `/accounts/verify/resend/` | G-04, G-05 |
| `accounts:password_reset` | `/accounts/password-reset/` | G-06 |
| `accounts:password_reset_confirm` | `/accounts/reset/<uidb64>/<token>/` | the reset **email** (`docs/session-8-email-templates.md`) |
| `accounts:2fa_verify` | `/accounts/2fa/verify/` | G-07 |
| `accounts:profile` | `/account/` | not used by a template yet; the header's "My account" link is Opus's |

The verification link itself (`/accounts/verify/<token>/`) is a view, not a template, so it needs no name here. Django's built-in reset views also expect the names `password_reset_done` and `password_reset_complete` for their redirects.

## What each page expects
**G-03 Register.** `form` with `full_name`, `email`, `organization` (optional), `password1`, `password2`. No role field. The reply is always G-04, whether or not the email was in use (US-05).

**G-04 Check your email.** `email`; optional `resent` (true) with `resent_at` (text like `1:41 PM ET`); `cooldown` (seconds left, 0 or absent when free); `valid_hours` (default 24). The countdown is the server's number; there is no live ticking.

**G-05 Result.** `state` is `confirmed`, `expired` or `invalid`; `email` for the first two; `valid_hours`; optional `analyze_url` (the mockup's "Go to Analyze" shows only if you pass it, because the Analyst screens don't exist yet). `invalid` is not in the mockups (a link that was never valid or was replaced by a newer one, where the address can't be named).

**G-06 Reset** (Django's built-in `PasswordReset*` views, with `template_name`s left at their defaults).
- Form: one field, `email`.
- Done: Django doesn't pass the address; pass `email` if you store it, otherwise the page says "that email".
- Confirm: Django passes `validlink` and the form with `new_password1`, `new_password2`. A dead link shows the same message for expired, used or mistyped.
- `valid_hours` default is 24 everywhere (see "Mockups that differ" below).
- A template here overrides the admin's `registration/` pages of the same name, so the staff site's reset pages look like these too.

**G-07 Two-step.**
- Setup: `qr_svg` (SVG string from segno; the **only** `|safe` in these templates, so never pass user-typed text), `secret_key` (grouped, for typing in), `form` with `code`.
- Recovery codes: `recovery_codes` (list), `continue_url`. Show them only on the request that creates them.
- Verify: `form` with `code`; `use_recovery` true swaps the box and link to recovery-code mode (`?recovery=1`).

**G-08 My account.** `profile_form` (`full_name`, `email`, `organization`), `password_form` (`old_password`, `new_password1`, `new_password2`, so Django's `PasswordChangeForm` fits), `pending_email`, `role` (`analyst`, `steward` or `admin`), `role_label`, `role_since`. Both forms POST to the page's own URL; the submit button's `name="action"` is `profile` or `password`. "Profile saved." style messages go through Django's messages, which `base.html` already shows.

## Mockups that differ (for Kayden to review)
1. **Reset link life: the mockups say 1 hour; the pages say 24.** Kayden chose 24 hours on Nov 27, 2026 (for the emails). It needs `PASSWORD_RESET_TIMEOUT = 86400` in settings, or the page and email will say 24 hours while Django allows 3 days.
2. **Recovery-codes screen is new** (the plan's "optional mockup gap"). `2fa_recovery_codes.html` uses the existing panel, warning banner and code style.
3. **G-05 `invalid` state is new**, as above.
4. **G-08 "Your items" panel is left out** (saved comparisons, watchlist, notifications, exports): none of those screens exist, so the links would be dead. Add it with the Analyst screens.
5. **G-08 role text for Steward and Admin** isn't in the mockups. I wrote only what the plan states (everything an Analyst can do, the staff site, two-step for Admins, the 30-minute idle sign-out); wording is for review.
6. **G-08 pending email banner** (A-7) is new: "Confirm your new email... stays the same until you use it."
7. **Not built, needs a small script:** live ticking of the password rules (the list is static; the server names the failing rule in the field error) and the G-07 "Copy key" button (the key is plain text you can select).
8. The G-05 mockup says "Go to Analyze" and the signed-in state after confirming isn't specified; the page shows "Sign in" to a signed-out visitor and "Back to the map" to a signed-in one.

## Also for the sign-in page
`login.html`'s own comment says it will get "Forgot your password?" (step 7) and "Create an Analyst account" (step 6) links once those pages exist. The names above are the ones to link to: `accounts:password_reset` and `accounts:register`.

## Checked
Every page was rendered in every state above (23 renders) with real Django forms, including forms with validation errors, using a stand-in `base.html` and stub routes for the names in the table. Result: no template errors, balanced HTML, no duplicate element ids, typed values escaped, password boxes never refilled. **Not checked:** how the pages look in a browser (no real route exists yet), phone width, or keyboard and screen-reader behaviour. A browser check belongs with each step's view.
