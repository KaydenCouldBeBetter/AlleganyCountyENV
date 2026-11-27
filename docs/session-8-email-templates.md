# Session 8 account emails: how to use the templates

**Written:** Nov 27, 2026 · **Where:** `templates/accounts/email/` (project-level templates directory, so no app is needed to find them) · **Format:** each email has a subject (`*_subject.txt`), a plain-text body (`*.txt`) and an HTML body (`*.html`), sent as multipart. All five HTML bodies extend `_base.html`.

Wording follows the mockups (24-hour verification link, "newest link wins", "signed out on other devices"). The mockups have no email designs, so the layout is new: the site's green header, one button, a plain-link fallback.

## Contract: variables each email expects
Pass **fully built absolute URLs** (the templates never call `{% url %}`, except for the reset email; see below). Build them with `request.build_absolute_uri(reverse(...))`.

| Email | Sent when | Sent to | Variables | Plan step |
|---|---|---|---|---|
| `verify` | Register (G-03), and "Send the link again" (G-04) | the new address | `verify_url`; optional `full_name`, `valid_hours` | 6 |
| `already_registered` | Register with an address that already has an account | the existing address | `login_url`, `reset_request_url` (the page where you ask for a reset, **not** a token link) | 6 |
| `password_reset` | Django's `PasswordResetView` (G-06) | the account's address | Django supplies `protocol`, `domain`, `uid`, `token`; optional `valid_hours` | 7 |
| `email_change_confirm` | Change email on My account (G-08, A-7) | the **new** address | `confirm_url`; optional `full_name`, `valid_hours` | 10 |
| `email_change_notice` | Same request | the **old** address | `new_email_masked`, `reset_request_url`; optional `full_name`, `valid_hours` | 10 |

`valid_hours` falls back to 24 in every template, so leaving it out is safe. Keep it in step with the real lifetime if the lifetime changes.

## Wiring notes
- **Password reset** needs three attributes on the view: `subject_template_name='accounts/email/password_reset_subject.txt'`, `email_template_name='accounts/email/password_reset.txt'` and `html_email_template_name='accounts/email/password_reset.html'`. The template builds its link with `{% url 'accounts:password_reset_confirm' uidb64=uid token=token %}`, so **that URL name has to exist** (it is not registered yet). If the name is different, change the two `{% url %}` lines in `password_reset.txt` and `password_reset.html`; no `NoReverseMatch` shows until the email is rendered, so the step 7 test should send one.
- **Reset link lifetime is 24 hours (answered Nov 27).** Django's default is 3 days, so settings need `PASSWORD_RESET_TIMEOUT = 86400`. This is not set yet; `config/settings.py` belongs to the accounts session. Without it the email says 24 hours while the link actually lasts 3 days.
- **The other four** are sent with `EmailMultiAlternatives`: render the three templates, collapse the subject to one line (`''.join(subject.splitlines())`), then `attach_alternative(html, 'text/html')`.
- **`new_email_masked`** is for the view to build, for example `p***@example.org` (first character of the local part, then `***`, then the domain). The old address should not be told the full new address.
- **No enumeration (US-05).** `already_registered` goes to an address that already has an account and contains no verification token, only links to sign in or ask for a reset. The "check your email" page is identical either way (G-03/G-04).
- **Text bodies use `{% autoescape off %}`** so a `&` in a link isn't turned into `&amp;`. Keep it when editing. HTML bodies keep autoescape on.
- Development prints each message to the runserver console (console backend, D23), with both the text and HTML parts visible. Real sending comes in Phase 7.

## Tests worth adding (step 6, 7 and 10 tests)
- Each email renders with the contract variables and leaves no `{{` or `{%` behind.
- A link containing `&` appears unescaped in the text body.
- The reset email's link resolves to the reset confirm view (catches a wrong URL name).
- `already_registered` contains no token or verification URL.

## Checked
All five were rendered with sample data through Django 6.1.2 in a throwaway virtual environment, with a stub URL route for the reset link: subjects are one line, `&` stays intact in text, no template syntax is left over, and the reset link appears in both bodies. Not checked: how the HTML looks in real mail clients (Gmail, Outlook, Apple Mail), since nothing is sent until Phase 7.
