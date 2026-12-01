# Session 11: S-01 and S-11 staff home pages (`feature/staff-home`)

**Screen:** `/staff/`, `templates/admin/index.html` · **Roles:** Steward (S-01), Admin (S-11) · **Stories:** US-15, US-19 to US-22 · **Mockups:** `allegany-env-ui/screens/staff/S01-*.html`, `S11-*.html`

## What it does
Above Django's list of the screens each role may open (which stays), a row of cards:

| Card | Steward | Admin |
|---|---|---|
| Review queue: how many readings wait, the oldest one, a link to S-02 | their towns | every town |
| Your towns | their assignments | — |
| Latest import | the newest run row-level security shows them, saying so; a town Steward sees no county-wide runs | the newest run |
| “Run an import” link in the Latest import card | the county's Steward only | yes |
| Recent audit entries: the latest 4, and a link to S-16 | — | yes |

Django's "Recent actions" stays beside them. No backup panel (S-18 is on hold).

## How
A template tag in `web/templatetags/staff_home.py` gives the template its data, so no change to the staff site class (`accounts/staff.py`). The count is `core.admin_observations.review_queue(request)`, the same definition S-02 opens on.

## Decisions (D120–D139)
| # | Decision |
|---|---|
| D136 | The home page's review count is `review_queue`, so it leaves out USGS provisional readings, and the card says so. "Oldest" is the reading sampled longest ago: imports record no time a reading began waiting |
| D137 | The cards are the mockups' without "Last backup": nothing makes backups yet |
| D138 | The Latest import card is for Admins too, and carries a "Run an import" link for whoever `core.admin_imports.import_counties(request)` says may use that page (an Admin, or the county's Steward), so the card and the page can't disagree. The Admin mockup (S-11) has no import card; Kayden chose to add it (Dec 1) |

## Files
`web/templatetags/`, `templates/admin/index.html`, `static/css/staff-home.css`, `tests/security/test_staff_home.py`. No migration; no Opus file.

## Checked (Dec 1)
- All tests pass on `envdb_sonnet_test`.
- Broken on purpose, each caught: counting every reading, the oldest reading, the audit card's number and order, the Admin getting Steward cards, the USGS note, an unescaped site name. Two breaks first survived: a towns filter that row-level security already applies (removed), and a latest-import test with only one visible run (fixed).
- Headless Chrome on pages from a rolled-back test: Steward, Admin and empty queue at 1440 and 390 px, with and without JavaScript; axe (WCAG 2.0 to 2.2 A and AA) found nothing; no script errors or sideways scroll. Fixed from this: Django's 600 px home column.
- Not checked: the pages against real data; Firefox, Edge, Safari; a screen reader.

## Fixed after review
- A town Steward was told "No import runs yet" when a county run existed: row-level security hides county runs from them, and every importer covers the county. The card now says it lists only what they can see.
- The cards also appeared on `/staff/core/` and `/staff/auth/`, because Django's app pages extend the home template. They are on the home page only, and their queries run only there.

Both have tests that failed before the change; all 1,349 tests pass.

## Noticed, not changed
At 390 px, when the signed-in name is long, the shared header's theme button dropped onto the page title. Fixed in #32 (the button is gone, D144) and retested in Phase 6 (F10).

## Added after S-09 (Dec 1)
The Latest import card now shows for Admins as well (their newest run, or "No imports have run yet."), and has a "Run an import" link for an Admin or the county's Steward, not for a town Steward. Tests in `test_staff_home.py` (`ImportCardTests`); broken on purpose three ways (link for everyone, for Admins only, for Stewards only), each caught. Seen at 390 px as an Admin; the Phase 6 pass (`docs/phase-6-testing.md`) checked the staff home with axe, contrast and what a click reaches. The page's access rule is Opus's (`core/admin_imports.py`, unchanged).
