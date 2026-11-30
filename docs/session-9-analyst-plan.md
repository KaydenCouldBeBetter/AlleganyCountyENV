# Session 9 plan: Analyst screens (A-01 to A-04, A-07)

**Branch:** `feature/analyst`, from `main` at `7157810` (PR #11 merged) · **Written:** Nov 30, 2026 (Mac) · **Status:** built Nov 30 on `feature/analyst` (steps 0–10, 961 tests); results in `docs/session-9-progress.md`. Changes made while building are marked "Changed while building" below and recorded as D94–D98.

Goal (US-07, US-08, US-09, US-11, UC-2, P1, A2): signed-in Analysts, Stewards and Admins get an **Analyze** section. It holds the three Must analyses (exceedances, proximity, trends), each with a CSV export that is logged. This is the "location-based analysis of environmental impact" part of the assignment, built on the analysis layer from session 5 (`docs/analysis.md`) and the accounts from session 8.

Answers from Kayden, Nov 30:
- **Scope:** A-01 to A-04 and A-07. Compare towns (A-05) and saved comparisons (A-06) wait for a later session.
- **Town picker:** Spotlight with chips, as in the mockup, over a plain checkbox list that works without JavaScript.
- **Trends:** offer only the site and measure pairs with at least 3 years of readings.
- **Commits:** Claude commits each step on `feature/analyst`, with short plain messages and no Co-Authored-By line. Nothing is pushed unless Kayden asks.
- **CSV retrieval date:** per row, from a narrow definer function `public.import_run_dates(run_ids)` (migration 0029; Q1).
- **Hub "Last run":** kept in the session (Q2).
- **Exceedances with no town picked:** the whole county (Q3).

## 0. Where things stand (`main`, Nov 30)
- **Pages:** P-01 to P-06, G-01 to G-11, the staff site at `/staff/` with the audit log (S-16). There is no `/analyze/` route. The header comment says "Analyze (Analyst+)" is not drawn until it exists (`templates/includes/header.html`).
- **Accounts:** anyone can register (always as an Analyst). `web.views.include_provisional` already decides who may switch provisional data on (an active member of Analyst, Steward or Admin), and sets `app.include_provisional` on every request that reads readings.
- **Analysis objects ready to use** (`docs/analysis.md`, section 2):

  | Object | Use here |
  |---|---|
  | `analysis.exceedance`, `analysis.obs_vs_standard` | A-02: rows, "readings checked" |
  | `pressures_near(site, km, types)`, `pressures_near_town(town, km, types)` | A-03 |
  | `analysis.check_radius(km)` | A-03: 0.5 to 25 km, else SQLSTATE 22023 |
  | `monthly_summary`, `annual_summary`, `trend(...)` | A-04 |
  | `flow_condition` | A-04: share of days in each flow class |
  | `public.source_last_retrieved(source_ids)` | A-07: the retrieval date (D81) |

- **The export log already exists** (`core_exportlog`, migration 0009): `user, role, exported_at, tool, filters (JSON), row_count, file_sha256`. `tool` must be `exceedances`, `proximity`, `trends` or `compare`. `envdb_web` may INSERT and SELECT. Row-level security lets you insert only your own row with your real role (`app_role()`), and read only your own rows; Admins read all.
- **Data on the Mac's `envdb`, read as Public (Nov 30):**

  | Fact | Value | What it means for the screens |
  |---|---|---|
  | Exceedances, whole county | **18** (17 single readings, 1 daily mean), at 14 sites in 9 towns | A-02 results are short; the empty state will be common |
  | Measures that exceed | pH 12, iron 4, dissolved oxygen 2 | |
  | Exceedance dates | 2016-01-30 to 2024-07-11 | A period of "last 12 months" would show nothing; the default must be 2016 onward |
  | Readings checked, whole county | 428 | "None of the N readings…" sentence (A02-empty) |
  | Readings by status | 15,457 validated, 159 provisional | The provisional switch changes real results |
  | Series with 24+ months | 4: Wellsville gage streamflow, Root Creek gage height, wells Ag-261 and Ag-262 (groundwater depth) | A-04 |
  | Site and measure pairs with 3+ years | 17 | A-04's picker (Kayden's answer) |

- **Design:**
  - mockups `allegany-env-ui/screens/analyst/A01-*`, `A02-*` (desktop, phone, empty, provisional), `A03-*` (desktop, phone, invalid), `A04-*`, `A07-*`;
  - notes `allegany-env-ui/docs/annotations.md` (A-01 to A-07);
  - routes and templates `allegany-env-ui/docs/screen-index.md`.

## 1. Who may use Analyze
- **Signed out:** every `/analyze/` URL redirects to sign in, with `next` back to the same URL and filters.
- **Signed in without a role** (a deactivated user or one with no group, which registration never creates): 403, using the existing `403.html`.
- **Analyst, Steward, Admin:** allowed (permission matrix rows 5 and 6). One decorator, `analyst_required`, built on the same rule as `_may_include_provisional`, so "who may analyse" and "who may see provisional data" cannot drift apart.
- **The database still decides what each user sees.** Every query runs as `envdb_web` under the user's row-level security, as the site pages do. Rejected readings never appear in Analyze, even for Stewards and Admins: `analysis.usable_observation` keeps validated readings, plus provisional ones only when switched on.
- **Header (G-01):** "Analyze" appears between Towns and Methods for Analyst and above, and is marked as the current page anywhere under `/analyze/`. The notification bell stays out (A-09 is not in this session).

## 2. Pages

All three tools share one layout (`analyze/base.html`): breadcrumb, title and one-line description, tab links (Overview, Exceedances, Proximity, Trends; Compare towns is left out until A-05 exists), and the "Indicative only: … not cause" note with "Read the methods". Every tool is a **GET form**, so the filters live in the URL: a result can be bookmarked or shared, and works without JavaScript. "Include provisional data" is off on every visit and kept only in the URL (D46), through the existing `include_provisional`.

### A-01 Analyze hub (`/analyze/`, `analyze/index.html`)
- Three tool cards: Exceedances, Proximity and Trends, each with its one-line description and an "Open" button. The mockup's fourth card (Compare towns) is left out.
- **"Last run" line** on each card, e.g. "Last run: Wellsville and Scio, 2016–2026 · 31 results", linking back to that result. Kept in the **session**, not the database (Q2): lost at sign-out.
- **"Your recent exports (logged)":** the user's 5 latest `core_exportlog` rows (when, in New York time; tool; the filters in words, from `filters.label`; rows). With none: "You haven't exported anything yet."
  - **Changed while building (step 2):** the query filters on the user. Row-level security limits Analysts and Stewards to their own rows, but lets an Admin read everyone's (0009), so without the filter an Admin's "Your recent exports" would list other people's. The policy itself is already tested in `tests/security/test_owner_only.py`.

### A-02 Exceedances (`/analyze/exceedances/`, `analyze/exceedances.html`)
- **Filters:**
  - **Towns:** up to 5. The Spotlight town picker with chips (section 4); without JavaScript, a checkbox list of the county's 29 towns. **No town picked means the whole county** (Q3); the active filters say "Towns: all of Allegany County".
  - **Measure:** "All measures", or one of the measures that have a standard.
  - **From / To:** dates. Default 2016-01-01 to today, because no exceedance on record is newer than July 2024.
  - **Include provisional data.**
- **Summary tiles:** exceedances, sites, measures, readings checked. "Readings checked" uses the count from `docs/analysis.md` (distinct readings, not reading and standard pairs), so the total matches hand-run SQL (US-08).
- **Results:** the rich table from the mockup, newest first, 50 per page with the design system's pager.
  - Columns: date, site (linked to its page) and town, measure, value with unit, standard ("Max 250 mg/L", "Min 5.0 mg/L", "Range 6.5–8.5") with its citation and the site's water class, "By how much" (`difference`, and `ratio` for maximum limits: "+18 mg/L (1.07×)"), data status badge.
  - **Daily-mean rows** say "Daily mean of N readings" under the value.
  - **Annual means of the current year** say "year to date" (`docs/analysis.md` section 5).
- **Provisional on** (A02-provisional): "Includes N provisional readings. They haven't been checked by a data steward…", the Provisional badges in the table, and "incl. provisional" in the active filters.
- **Empty state** (A02-empty): "No exceedances for these filters", with the readings-checked sentence ("None of the 214 validated readings from Alfred and Almond between 2016 and 2026 were beyond their standards."), and "Clear all filters".
- **Footnote:** "Totals are computed by the database view analysis.exceedance…", with the sources and the standards' citations. "(sample limits)" in the mockup is dropped: these are the real limits.
- **Export CSV** opens A-07.

### A-03 Proximity (`/analyze/proximity/`, `analyze/proximity.html`)
- **Filters:**
  - **Measure from:** "A monitoring site" or "A town (its boundary)", as radio buttons.
  - **Monitoring site** or **Town:** the Spotlight picker in single-choice mode; without JavaScript, a `<select>` grouped by town.
  - **Radius:** 0.5 to 25 km, default 5. The input has `min`/`max`, and the database's `check_radius` is the last check: its 22023 error becomes the A03-invalid message ("40 km is outside the allowed range. Enter a distance from 0.5 to 25 km."), never a 500.
  - **Pressures to include:** oil and gas wells, spills, cleanup sites (checkboxes, all on by default).
- **Summary tiles:** total within the radius, then one per pressure type.
- **Map** (Leaflet, `county-map.js`): the site or town outline, the radius ring (`L.circle` in metres, or the town outline buffered on the server for a town), and the pressures as markers. "Table only" hides the map. **Spills known only to their town** have no point (D67): they are listed in the table at 0 m for their own town, as `pressures_near_town` returns them, with "Location known only to the town", and are left off the map.
- **Table** (always in the page, A2): pressure (well API number, spill number or cleanup-site name, linked to its P-06 page), its type and status in DEC's words ("Oil well · active", "Cleanup site · site management"), town, distance in km to 0.1. Nearest first, 50 per page.
- **Footnote:** "Distances use PostGIS geography (straight-line, metres on the earth's surface), shown to 0.1 km." and the sources.
- **US-09 check:** distances within 1% of PostGIS. They *are* PostGIS's, so the test compares the page's figures with `ST_Distance` on `geography` run directly.

### A-04 Trends (`/analyze/trends/`, `analyze/trends.html`)
- **Filters:**
  - **Monitoring site and measure:** only the pairs with at least 3 years of readings (17 on the Mac today), as one Spotlight-style picker, or a `<select>` grouped by site without JavaScript. Below it: "Only sites with 3 or more years of readings are listed." (Kayden's answer.) The list is read under the caller's row-level security, so it can differ between Public and an Analyst.
  - **Period A** and **Period B** (from–to, years or months). Default: the series' complete years split into two halves (for the Wellsville gage, 2016–2020 and 2021–2025).
  - **Average by:** month or year (default year).
  - **Include provisional data.**
- **Summary tiles:** period A mean, period B mean (with unit), change between periods (%), trend per decade (with unit). From `analysis.trend(...)`.
- **Chart** (Chart.js, as on the site pages): the monthly or annual means from the earlier period's start to the later period's end, and the least-squares trend line drawn from `slope_per_decade`. Chart/Table toggle; the table lists each month or year with its mean and number of readings. Caption: "Trend = regr_slope over annual means × 10. A summary, not a forecast."
- **Gage streamflow only:** "Share of days in each flow class" per period (lower than usual, normal, higher than usual), from `flow_condition`. Gage height and groundwater depth have no flow band and leave this table out.
- **Not enough data in a period** (a period with no readings): "No readings from <from> to <to>; pick another period." instead of tiles that say NULL.
- **Invalid periods** (a period that ends before it starts): the form error from `trend`'s 22023, as on A-03.

### A-07 Export confirmation (one dialog for every tool)
- **The "Export CSV" button opens a `<dialog>`** (focus kept inside, Escape closes). It states:
  - the row count;
  - the filters in words;
  - the columns;
  - the provenance;
  - the attribution;
  - "Exports are logged. Your name, the time, the tool, the filters and the row count are recorded, and Admins can see that log."
- **Without JavaScript,** the button is a link to a confirmation page (`/analyze/<tool>/export/?<filters>`) showing the same text.
- **"Download CSV" is a POST,** with a CSRF token, to `/analyze/<tool>/export/`. In one transaction, under the user's identity:
  1. re-run the query with the same filters;
  2. build the CSV in memory;
  3. insert the `core_exportlog` row (tool, filters, row count, SHA-256 of the file, role from `app_role()`);
  4. return the file as `allegany-<tool>-<date>.csv`.

  If the insert fails, nothing is downloaded. The CSV is built inside the request, so the identity and the provisional setting are the same as on screen.
- **File layout:**
  - **Header lines starting with `#`:** the tool, the filters, "validated data only" or "includes provisional data", the time of export, and each source's required attribution (`core_datasource.attribution`).
  - **Then one header row and the data rows.**
- **Columns:**

  | Tool | Columns |
  |---|---|
  | Exceedances | date, site, source site ID, town, FIPS, measure (code), value, unit, statistic, readings in mean, comparator, limit, citation, difference, ratio, data status, then provenance |
  | Proximity | pressure site, type, status, source ID, town, FIPS, distance km, latitude, longitude, location precision, then provenance |
  | Trends | period (month or year), mean, readings, provisional readings, unit, and the summary (both period means, change %, slope per decade) in the `#` header |

- **Provenance columns:** source, source record ID, import run, retrieval date. The date is the day the reading's own import run finished, from `public.import_run_dates(run_ids)` (Q1). A reading entered by hand has no run, so both are empty. For daily-mean rows, which are built from several readings, the source record ID is empty and "readings in mean" says how many.
- **CSV injection:** any cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return is prefixed with `'`. Negative numbers are left alone (they are numbers, written by the app, not text from a source). Site names come from outside sources, so this matters.

## 3. Data and queries (`web/analyze.py`)
- **Same rules as `web/sites.py`:** plain parameterized SQL through `connection.cursor()`, read as the caller, provisional setting applied first, no row read twice.
- **`exceedance_rows(towns, measure, start, end)`** and **`readings_checked(...)`**: one query each over `analysis.exceedance` and `analysis.obs_vs_standard`, filtered on `locality_id = ANY(%s)` and local dates.
- **`pressures_from_site(site, km, types)`** and **`pressures_from_town(town, km, types)`**: the two functions with `%s::numeric` for the radius (`docs/analysis.md`, Proximity), joined to the site and detail tables for the label and status.
- **`trend_pairs()`**: site and measure pairs with 3+ years in `annual_summary`. **`trend_series(...)`**, **`trend_summary(...)`**, **`flow_class_shares(...)`**.
- **Timing (NFR P1, analyses < 3 s):** each tool is timed on real data and on `db/tests/analysis-timing.sql`'s made-up county. The session 5 numbers are 50 to 90 ms, so a problem here would be in the page code, not the views.

## 4. Spotlight pick mode (`static/js/spotlight.js`, `templates/includes/spotlight.html`)
- **A third mode, `pick`,** next to `search` and `filter`. Typing lists matching towns (or sites, for A-03 and A-04); Enter or a click adds a chip (a hidden input `town=<fips>` plus a button "Remove Wellsville"). Up to 5 chips; the 6th is refused with a message in the live region. Single-choice pickers replace the chip instead of adding one.
- **Without JavaScript,** the include renders the checkbox list (towns) or the `<select>` (sites), so the form still submits the same parameter names.
- **Spotlight stays one per page** (the existing rule): the Analyze pages have no other Spotlight.
- ~~The search endpoint is reused (`/search/?q=`) with `kind` and `trend` filters.~~ **Changed while building (step 3):** nothing is fetched. The server already renders every allowed choice for the no-JS fallback (29 towns, the sites, or the 17 trend pairs), so `static/js/spotlight-pick.js` searches those, ranked like `web.search.match`. `/search/` is unchanged.
- **Built Nov 30 (step 3):** `templates/includes/spotlight_pick.html` and `static/js/spotlight-pick.js` (a separate file, loaded only on pages with a picker, so the map and towns pages' Spotlight is untouched). The checkboxes, or the `<select>` for a single choice, stay the only thing the form submits; picking checks one, a chip's × or Backspace in an empty field unchecks one. Chips follow the form's order (by name). Enter with text typed picks the highlighted option or the best match, and never submits the form; with an empty field it runs the form. Several pickers may share a page; "/" focuses the first visible one.
  - **Checked in headless Chrome** (`puppeteer-core` in the scratchpad, not a project dependency) on the rendered page with `envdb`'s 29 towns: 22 checks, including the 5-town limit and its announcement, `aria-activedescendant`, the same `town=` parameters with JS off, no sideways scroll at 390 px, and no script errors. Deliberate breaks, each caught: no limit; a chip removed but its box left checked; the typed text given a `name`.

## 5. Questions for Kayden (answered Nov 30, all as recommended)
- **Q1. The retrieval date per row in the CSV.** Analysts cannot read `core_importrun` (only Stewards and Admins can, 0009). **Answer:** add `public.import_run_dates(run_ids)` in migration 0029: SECURITY DEFINER, owner `envdb_definer`, EXECUTE for `envdb_web` only, returning each run's id and finish date and nothing else (as D81). Rejected: the source's last retrieval date for every row, which would give an old reading a newer date.
- **Q2. "Last run" on the hub.** **Answer:** kept in the session, so lost at sign-out, with nothing new in the database. Rejected: a table (a migration and a policy for little gain), or leaving it out.
- **Q3. A-02 with no town picked.** **Answer:** the whole county, said in the active filters. Rejected: requiring a town.

## 6. Decisions to record (D94 onward, numbered when written; check `origin` first)
- Who may use Analyze (section 1), and that the hub's "Last run" lives in the session (Q2).
- A-02 defaults: period from 2016, no town means the whole county (Q3), 50 per page.
- A-03: spills known only to their town are listed at 0 m for their own town and left off the map.
- A-04: only pairs with 3+ years are offered; the default periods are the two halves of the complete years.
- A-07: CSV layout, provenance, the retrieval date from `import_run_dates` (Q1, migration 0029), CSV-injection rule, and that the log row and the file are made in one transaction.

## 7. Out of scope
- A-05 Compare towns, A-06 Saved comparisons, A-08 Watchlist, A-09 Notifications, A-10 Submit an observation.
- The notification bell in the header.
- Exports from the site pages (the open item "CSV export from the site page").
- S-17, the Admin's export log screen in `/staff/` (the log is written now; the screen comes with the staff screens).

## 8. Build steps (one per commit; each explained, reviewed by Kayden, then tested and broken on purpose)
0. This plan, on `feature/analyst`.
1. **Access and layout:** `analyst_required`, the `/analyze/` routes, `analyze/base.html` with tabs and the "Indicative only" note, and "Analyze" in the header. Tests: signed out → sign in with `next`; Public 403; each role's header.
2. **A-01 hub:** tool cards, recent exports (empty for now), "Last run" (Q2). Tests: only your own exports listed (two users).
3. **Spotlight pick mode** with the no-JS fallback. Tests: the parameters the form submits, with and without JS (headless Chrome), the 5-town limit. The server-side 5-town check comes with the A-02 form (step 5).
4. **A-02 queries:** `exceedance_rows`, `readings_checked`. Tests: the totals equal hand-run SQL on the site-page fixture, as Public and as an Analyst with provisional on; a non-detect never counts.
5. **A-02 page:** filters, tiles, table, pager, provisional notice, empty state.
6. **A-07 export:** migration 0029 (`import_run_dates`), dialog and no-JS page, POST, CSV builder, log row in the same transaction. Tests:
   - the file's SHA-256 equals the log row's;
   - a failed log insert gives no file;
   - a GET downloads nothing;
   - CSV injection is neutralised;
   - the attribution lines are present;
   - provisional rows are marked;
   - Public cannot POST;
   - `import_run_dates` returns only id and date, and `envdb_readonly` cannot call it (security test, as for 0025).
7. **A-03 proximity:** queries, form with the radius error, map with ring, table, export. Tests: distances equal `ST_Distance` on geography; 40 km gives the form error; a spill known only to its town is listed at 0 m and has no marker.
8. **A-04 trends:** the pair list, periods, tiles, chart and table, flow-class shares, export. Tests: the tiles equal `analysis.trend` run by hand; a period with no readings; a reversed period.
9. **Checks:** deliberate breaks (below), headless Chrome at 1440 and 390 px on real data, timings against P1.
10. **Docs:** `docs/session-9-progress.md`, decisions in `project-record.md`, `docs/analysis.md` (who uses which object), Methods ("How exceedances are found", "How trends are calculated"), README.

**Deliberate breaks to try in step 9**, each to be caught by a test:
- the export-log policy loosened so another user's exports show on the hub;
- a POST export that skips the log row;
- a page counting (reading, standard) pairs as readings checked;
- the radius check removed in the form, relying on the database alone (the form must still say it plainly);
- a trend pair offered with only 2 years;
- provisional data kept on after a visit without `?provisional=1`.

## 9. Checks Kayden runs at the end
`manage.py migrate --database=migrator` (0029) · `manage.py test tests core` · sign in as an Analyst: run each tool, switch provisional on and off, export a CSV from each and open it in a spreadsheet · sign in as Admin and see the export rows in `/staff/` (the default admin list until S-17).

## 10. Risks
- **Real results are few** (18 exceedances, 4 long series). The demo should use a town with results (Almond has 5) and the Wellsville gage for trends, and say plainly that sparse rural monitoring is a known constraint (requirements section 8).
- **Spotlight pick mode is the largest piece of new JavaScript.** The no-JS fallback is built first, so the pages work even if the enhancement slips.
- **An export is a read of potentially every reading in a town.** Exceedances and proximity are small; a trend export of daily means since 2016 is about 3,900 rows, which is fine. No limit is set; one can be added with the Phase 7 load test (P3).
- **`envdb_test` is shared with the qwen checkouts** (session 7 notes). If seed rows disappear, rebuild it: `DROP DATABASE envdb_test`, then `bash db/bootstrap/test-database.sh`.
- **Migration and decision numbers:** both machines number them independently. Check `origin/main` before numbering 0029 or D94.
