# Session 11: S-01 and S-11 staff home pages (`feature/staff-home`)

**Screen:** `/staff/`, `templates/admin/index.html` · **Roles:** Steward (S-01), Admin (S-11) · **Stories:** US-15, US-19 to US-22 · **Mockups:** `allegany-env-ui/screens/staff/S01-*.html`, `S11-*.html`

## What it does
Above Django's list of the screens each role may open (which stays), a row of cards:

| Card | Steward | Admin |
|---|---|---|
| Review queue: how many readings wait, the oldest one, a link to S-02 | their towns | every town |
| Your towns | their assignments | — |
| Latest import | the newest run row-level security shows them | — |
| Recent audit entries: the latest 4, and a link to S-16 | — | yes |

Django's "Recent actions" stays beside them. No backup panel (S-18 is on hold).

## How
A template tag in `web/templatetags/staff_home.py` gives the template its data, so no change to the staff site class (`accounts/staff.py`). The count is `core.admin_observations.review_queue(request)`, the same definition S-02 opens on.

## Decisions (D120–D139)
| # | Decision |
|---|---|
| D136 | The home page's review count is `review_queue`, so it leaves out USGS provisional readings, and the card says so. "Oldest" is the reading sampled longest ago: imports record no time a reading began waiting |
| D137 | The cards are the mockups' without "Last backup": nothing makes backups yet |

## Files
`web/templatetags/`, `templates/admin/index.html`, `static/css/staff-home.css`, `tests/security/test_staff_home.py`. No migration; no Opus file.

## Checks
Recorded before the PR.
