# Session 11: G-12 Data sources (`feature/data-sources`)

**Screen:** G-12, `/sources/`, `templates/pages/sources.html`, for everyone · **Stories:** US-20 (sources with terms and attribution), NFR-U2 · **Mockups:** `allegany-env-ui/screens/public-account/G12-*.html`

## What it does
One table, a row per source from `web.queries.sources_shown()`, so Manual entry appears only once the viewer can see something it supplied (D104).

| Column | From |
|---|---|
| Source | `name`, linked to `home_url` when there is one |
| What we use | Text in the code (below) |
| Terms | `terms`, with a "Full terms" link when there is a `terms_url` |
| Attribution shown with its data | `attribution`, exactly as stored |
| Last retrieved | `public.source_last_retrieved` (0025, D81); "Not recorded" without a successful run |

- **"What we use"** has no database column and this session has no migrations. The text is a dictionary keyed by source name, in `web/sources.py`. A source without an entry (one an Admin adds on S-14, or renames) shows "Not described". Importers already find their source by name, so a rename is already a breaking change.
- **Dates** come only from import runs. Census boundaries are loaded by `add_locality`, which records no run, and Manual entry is never imported, so both show "Not recorded". On Fedora's `envdb` the other five sources have dates (Nov 23 to 25, 2026).
- **The intro** is reworded. The mockup says every page that shows data also says when it was retrieved, but the home and town pages name sources without a date. Site pages and CSV exports do give it.
- **Kept from the mockup:** breadcrumb, "Sources don’t endorse this site", the note that sources are filtered by county code or map location and never by name (checked against the four importers), and the link to Methods.
- **Phone:** the table scrolls inside `ae-table-wrap`, as the other tables do, and the page doesn't scroll sideways. The wrapper can take keyboard focus and has a name, so it can be scrolled without a mouse.
- **Footer:** "All sources, terms and attribution" under the source names, and "Data sources" under Help.

## Files
| File | Change |
|---|---|
| `web/urls.py` | `sources/` → `web:sources` |
| `web/views.py` | `sources` view |
| `web/sources.py` (new) | the "What we use" text and the rows |
| `templates/pages/sources.html` (new) | the page |
| `templates/includes/footer.html` | the two links |
| `static/css/site.css` | column widths, only if needed |
| `tests/pages/test_sources.py` (new) | below |

`web.analyze.sources_retrieved(ids)` already returns the dates and is reused.

## Access rules
No new ones. The page is read as `envdb_web` under row-level security. Public gets a date only from `source_last_retrieved`, never an import run, its counts or its errors. Source text is edited by Admins, and template escaping stays on. No migration and no change to an Opus file.

## Tests
- Public, Analyst, Steward and Admin each get the page.
- Every shown source has a row with its terms and exact attribution; markup in a source's text is escaped.
- Manual entry is absent while unused, and present once used (for Public only after a reading is validated).
- Date: the latest successful run, in Eastern time; a later failed run doesn't change it; no run gives "Not recorded".
- A source with no entry shows "Not described"; every seeded source has an entry.
- No empty links for a source without `home_url` or `terms_url`.
- The footer links to `/sources/`.

## Checks before the PR
All tests; break the Manual entry rule, the date rule and the escaping on purpose; 1440 and 390 px, keyboard, no JavaScript.

## Also on this branch
The Trends caption (A-04), as its own commit, from the brief: the flow-class table says how many days it leaves out because they have no typical range, and only when there are some. A validated day always counts towards its own range, so these are only ever provisional days, seen with the provisional switch on.

## Kayden's answers (Nov 30)
1. Standards and OpenStreetMap go in a short "Also used" list under the table: fixed text, no date.
2. The Status column stays, with one fixed Planned row for the NOAA climate data. No other Planned rows.

## Decisions (D120–D139)
| # | Decision |
|---|---|
| D120 | G-12's table is the `data_source` rows (`sources_shown`), each "In use". Water standards and OpenStreetMap, which have no row, are in an "Also used" list under it. 40 CFR Part 50 is left out with the air data (D78) |
| D121 | One fixed "Planned" row, for NOAA GHCN-Daily (R9). It disappears once a source with "NOAA" in its name exists. It states no terms or attribution, which haven't been checked |
| D122 | "What we use" is text in `web/sources.py`, keyed by source name; a source without it shows "Not described" |

"In use" means registered and credited. On a new installation it also shows for a source whose first import hasn't run; its date then reads "Not recorded".

## Checked (Nov 30)
- All 1,058 tests pass on `envdb_sonnet_test`.
- Broken on purpose, each caught by a test: listing every source (Manual entry shown unused), inventing a date, unescaped attribution, the Planned row never going; removing the caption sentence, counting unclassed days in the shares.
- `/sources/` as Public in headless Chrome, 1440 and 390 px, and at 390 px without JavaScript: no sideways page scroll (the table scrolls in its own box), no script errors, tab order with a visible outline. The first 390 px check found the page 45 px too wide from the hidden "of <source>" link text; fixed.
- Not checked: `/sources/` signed in, in a browser (tests cover every role); the Trends caption in a browser (it needs a signed-in Analyst); Firefox, Edge, Safari; a screen reader.
