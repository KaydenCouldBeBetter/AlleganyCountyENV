# Session 7 plan: site pages (P-04, P-05, P-06)

**Branch:** `feature/site-pages`, stacked on `data-followups` (PR #7; merge it first) · **Written:** Nov 24, 2026 · **Status:** built and merged into `main` (PR #8, Nov 27, 2026); results in `docs/session-7-progress.md`.

Goal (US-03, US-10, US-07 in part, US-09 in part, A2, P1): every site in the county has a page at `/sites/<id>/`, linked from the town page, the map and Spotlight search. That covers water-quality sites, stream gages, groundwater wells, and the pressure sites (oil and gas wells, cleanup sites, spills).
- **Monitoring sites** show a chart per measure, with the standard line and its citation, or the gage's typical range. They also show the water class with its citation, the source and its retrieval date, and a table alternative.
- **Pressure sites** show their DEC facts and the nearest monitoring sites.

This completes the public browsing path of UC-1: home → town → site chart. Answers from Kayden, Nov 24: all three screens; Chart.js core only; the Analyst provisional toggle is built now.

## 0. Where things stand (`main` + PR #7)
- **Pages:** home map (P-01), towns (P-02), town summary (P-03), Methods (G-11), Spotlight search. There is no `/sites/` route.
- **Links that lead nowhere yet:**
  - the town page's status table names each site but does not link it;
  - Spotlight's site results go to the site's town (`web/search.py`);
  - map popups name sites without links.
- **Analysis views ready to use** (`docs/analysis.md`):

  | Object | Use |
  |---|---|
  | `obs_vs_standard` | Readings with verdict and `censored` (0023) |
  | `flow_baseline` | p10/p50/p90 per day of year |
  | `flow_condition` | Daily flow class |
  | `monthly_summary` | Monthly figures |
  | `pressures_near(site, km, types)` | Pressures around a site |
  | `nearest_monitoring_sites(site, n)` | Nearest monitoring sites |
  | `town_latest_status` | Latest status, filterable by `site_id` |
  | `public.series_last_reported` | Live badge (D62) |

- **Data on the Mac's `envdb`:**

  | Kind | Sites | Readings |
  |---|---|---|
  | Water-quality sites | 38 | Median 12 per site, across 11 measures |
  | WQP groundwater wells | 12 | Samples |
  | USGS groundwater wells | 2 | Daily depth to water |
  | Stream gages | 2 | Daily; the longest series is 3,980 days of streamflow |
  | Oil and gas wells | 2,690 | — |
  | Cleanup sites | 18 | — |
  | Spills | 1,616 | All known only to their town (D67) |

- **Design:**
  - mockups: `allegany-env-ui/screens/public-account/P04-desktop.html`, `P04-analyst.html`, `P04-empty.html`, `P04-phone.html`, `P05-*`, `P06-*`;
  - notes: `allegany-env-ui/docs/annotations.md` (P-04 to P-06);
  - routes and templates: `allegany-env-ui/docs/screen-index.md` (`/sites/<id>/`, `sites/detail.html`, `sites/pressure_detail.html`).
- **Facts checked while planning:**
  - **Retrieval date:** Public cannot read `core_importrun`; only Stewards and Admins can (0009). The "retrieved" date of US-03 needs a narrow definer function, as D62 did for the Live badge.
  - **No well operator:** DEC well operators are not stored (`dec_wells_loader.DETAIL_FIELDS`), so P-06's "Operator" line is left out (section 6).
  - **Chart.js:** current release 4.6.2 (MIT), checked on npm Nov 24. **Changed Nov 25:** 4.6.2 turned out to be one day old then (published Nov 23), so Kayden chose the five-week-old **4.6.1** (Oct 22); see `static/vendor/chartjs/README.md`.

## 1. Pages

### Monitoring site (`sites/detail.html`): water-quality site (P-04), stream gage (P-05), groundwater well (variant)
- **Header:**
  - the site type and its source code (e.g. "Stream gage · USGS 04221000"), and the tidied site name (`site_display_name`);
  - the town (linked);
  - the water class with its citation, linked to `methods#standards` ("What is a water class?"), or "No water class" when the site has none;
  - "Source: <name> · retrieved <date>" (section 3), and the disclaimer with the Methods link (US-04).
- **Latest results** (Kayden, Nov 25), first on every monitoring site: one row per measure with its latest usable reading, its date, the standard (or typical range) and the verdict badge. These are the town page's status rows filtered to this site (`town_status(locality, site)`), so both pages word a reading the same way. Why: on Fedora's `envdb` (Nov 25), 37 of the 50 sampled sites were visited once, and the median site has **1** reading per measure (90th percentile 2), so a chart per measure would mostly be a single dot. This table answers "what was found here?" on every page.
- **Controls** form a `GET` form, so the page works without JavaScript and the state lives in the URL (P-04 notes):
  - **Measure:** the site's measures, by name with unit. The default is the measure with the most recent exceedance, else the one with the most readings.
  - **Period:** "Last 12 months", "Last 5 years", or "Since 2016".
  - **Include provisional data:** shown only to signed-in Analysts and above; off on every visit; only `?provisional=1` keeps it (D46).
    - **Built Nov 25 (step 6):** `web.views.include_provisional` runs before any reading is queried, so Latest results, the measure list, counts, the default measure, table and chart all agree. It **always** sets `app.include_provisional` (`'on'` or empty), like the middleware's `app.user_id`: setting it only when on let a test's second request inherit the first one's value (both share one test transaction), and never relying on "unset" removes that dependence. Who may ask: an active user in the Analyst, Steward or Admin group (`core.context_processors.ROLE_ORDER`); an inactive user counts as Public, as `app_role()` does.
    - The switch is a real checkbox (`role="switch"`) in the GET form wearing the design system's `.ae-toggle` look, so it works without JavaScript; `:checked` drives the track and On/Off (rendered with the site CSS in headless Chrome: off, on, on with focus ring). Switched on: the P04-analyst warning banner ("Includes N provisional readings…"), hollow points with a legend entry, and the caption "Showing validated and provisional readings."
    - Reachable only in tests until accounts exist (G-02/G-03).
- **Chart** (Chart.js, progressive enhancement over the table):
  - **Only with 3 or more readings** of the measure in the period (Kayden, Nov 25). With 1 or 2, a sentence takes its place ("Only one dissolved-oxygen reading here (2024-07-11).") and the table below still lists them.
  - **Readings:** points (water quality: a few samples a year) or a line (daily series).
  - **Standard:** each applicable standard is a horizontal dataset labelled "Standard: max 250 mg/L · 6 NYCRR 703.5 Table 1 (…)". A two-sided standard (pH) gets two lines. A standard that changed within the period is drawn as a step.
  - **Readings outside the standard** are drawn in the design system's danger colour, with "Above the standard" or "Below the standard" in the legend. Colour is never the only cue: the table says so in words.
  - **Non-detects** (`<`, D76) are drawn at their detection limit with a down-pointing triangle; the legend reads "Below detection limit (shown at the limit)". A `>` value uses an up-pointing triangle.
  - **Provisional readings** (Analyst toggle only) are hollow points, with the notice from `P04-analyst.html`.
  - **Gage (P-05):** a p10–p90 band for the time of year from `flow_baseline` (validated data only, the same for everyone; D51), drawn as two datasets with the fill between. Above the chart, "Latest daily flow" with its class ("Normal for late October", D33-style) and "No regulatory standard applies to stream flow".
  - **Groundwater level and stage:** no standard and no band yet. The chart says "No standard applies; shown as measured".
- **Table** (Chart/Table toggle; the table is always in the page, A2):
  - columns: date, value (with `<` or `>`), status badge (validated or provisional, with icon and word), and the verdict against the standard ("Meets", "Exceeds", "Can't compare", "No standard", or "Not compared", D83);
  - **built Nov 25 (step 3e):** newest first; date and time for sampled readings, date only for daily series; a Notes column gives each flag in words from `core_qualifier` ("Estimated value", "Affected by ice"), leaving out `<`/`>` (in the value) and USGS `A`/`P` (the Status column says it); pages of 400 with "Newer"/"Older" (the design system's Pager, `?page=`); caption "Source: …, retrieved …. Showing validated readings only.";
  - for a gage, the class ("Lower than usual"…) instead of the verdict.
- **About this site:** site id; type; town; water class; location (4 decimals); measures; "N readings since 2016"; and "Live" when the series still reports (D62).
- **Pressures within 2 km:** counts per pressure type from `pressures_near(site, 2, NULL)`, with "See them on the map" linking to the home map focused on the town. Spills known only to their town are not counted (D67); a note says so when the town has any.
- **Empty state** (`P04-empty.html`): "No <measure> readings from <start> to <end>", with "Show 2016–2026" and "Reset to last 12 months".

### Pressure site (`sites/pressure_detail.html`, P-06): oil and gas well, cleanup site, spill

**Built Nov 25 (step 7)**, as planned below, with these details:
- `web.sites.pressure_facts` labels codes with DEC's own dictionaries; a code DEC's dictionary lacks reads "Code CO (not in DEC's dictionary)", never a guess (11 Allegany wells have `CO`). Wells: type, status, drilling started (spud date), depth; the mockup's permit, completed and plugged dates and the operator are not stored, so they are left out (D82). Cleanup sites: program, and the class as "04: Properly closed; requires continued site management". Spills: dates, "Not closed by DEC" when open, materials, "1 gallon" / "Not reported in gallons" (D68). A pressure site without its detail row (e.g. added by hand) says "Details: Not on record" instead of failing.
- Nearest monitoring sites: `nearest_monitoring_sites(site, 3)` plus a one-phrase status per site from `town_status` ("1 measure exceeds", "Normal flow", "Meets standards", "No standard"), each linked to its page.
- The map is `county-map.js` focused on the town, fed only this site and its nearest monitoring sites (`map_sites(county, ids=…)`). The well's own marker is drawn here although wells stay off the full maps (D65 is about ~2,700 markers). A spill known only to its town gets no marker, no distances and no nearest-sites table (D67), and says why.
- Checked in headless Chrome on real data (Nov 25): well "E G & F (Carpenter) 2087" (Alma), Sinclair Refinery (Wellsville), spill 1606851 (Cuba); desktop and phone; no script errors. Each page renders in under 100 ms.
- **Header:** the pressure type, the name, the town, and the source with its retrieval date.
- **Facts per type:**
  - **Oil and gas well:** API number; type and status as DEC labels them (`dec_wells.WELL_TYPES`, `WELL_STATUSES`, with unknown codes shown as written); spud date; depth.
  - **Cleanup site:** DEC site number; program and site class with DEC's labels (`dec_remediation.PROGRAM_TYPES`, `SITE_CLASSES`). The class is shown prominently so a closed case is never mistaken for an open one (D66).
  - **Spill:** spill number; date; closed date or "Open"; materials; gallons ("not reported" when absent, D68).
  - Every type: the caution from the mockup ("a well on this list is a potential pressure, not evidence of a problem"), worded per type.
- **Map:** the site and its town (Leaflet, as P-03). A spill known only to its town shows the town outline with "Location known only to the town", and no point (D67).
- **Nearest monitoring sites:** `nearest_monitoring_sites(site, 3)` with distance and latest status (from `town_latest_status` by site). Not shown for a spill known only to its town: there is no point to measure from (D67).

### Links into the pages
- **Town page:** each status row's site name links to the site page.
- **Map popups:** site markers link to their page.
- **Spotlight:** site results go to the site page (`web/search.py`; its tests change).
- **Monitoring site page:** "Pressures within 2 km" links to the map.
- **Built Nov 26 (step 8):**
  - **Town page:** the shared status table (`includes/status_table.html`) links each site's name, and so does the no-site sentence ("The nearest is …"). They use the design system's rich-table link style (`.ae-cell-main a`): ink, blue and underlined on hover or focus, like town names on the Towns list.
  - **Map popups:** `map_sites` gives each site a `url`. It calls `reverse()` once per call, not once per site: 6,000 calls took 77 ms, and the county has about 4,400 sites. The site popup shows "View site" (primary, and the first button, so keyboard focus lands on it) and then "View town summary". On a site's own page, that site's popup leaves out "View site" (P-06 draws its site).
  - **Spotlight:** site results open the site page and keep `fips`, so the home map still outlines the highlighted site's town.
  - **Checks:** headless Chrome clicked markers on the home map, a town map and two pressure pages, with no script errors. Deliberate breaks, each caught: status-table links to the town, Spotlight back to the town, a popup URL without its trailing slash.

## 2. Data and queries (`web/queries.py`, new `web/sites.py` if it grows)
- **`site_header(site)`:** type, town, class and citation, source, retrieval date, Live.
- **Latest results:** `web.queries.town_status(site.locality_id, site.pk)` plus `web.display.status_display`, unchanged (it already filters by site for P-03's no-site state). Its markup moves from `towns/detail.html` into a shared include used by both pages.
- **`site_measures(site)`:** the parameters this site has usable readings for, with unit and count, read under the caller's RLS so Public counts validated only.
- **`site_readings(site, measure, start, end)`** (built Nov 25 as `site_series` was planned): readings from `analysis.usable_observation` joined with `analysis.censored_observation` and the reading's flags.
  - Rows: local time and date, value, status, censored, flags, and a verdict. **Changed while building:** the verdict uses the same rule as `town_latest_status` (0023): every per-reading standard *and* the daily-mean standard for the reading's day; a certain exceedance wins, then "can't compare", else "meets". The planned "daily-mean verdict only when it is the only one" would let one reading say "Exceeds" in Latest results and "Meets" in the table (e.g. DO 5.5 mg/L in C(T): meets the per-reading 5.0, below the daily 6.0). Annual means are left out.
  - Verdicts and flags are gathered once for the period and joined, not per reading: the Wellsville gage's 3,926 days take about 30 ms on Fedora (Nov 25).
  - The provisional setting is applied the way the analysis layer expects (`set_config('app.include_provisional', …)`, D52), and only for Analysts and above. RLS still decides: Public never gets provisional or rejected readings, whatever the URL says.
- **`site_standards(site, measure, start, end)`** (built Nov 25): the standards in force for the site's class within the period (min/max, statistic, citation, effective dates), for the chart lines and the legend; an all-classes standard only where the class has none with the same comparator and averaging period (D49).
- **Gage:** `flow_condition` rows for the period, plus `flow_baseline` for the band (one query per page).
  - **Built Nov 25 (step 4):** `web.sites.latest_flow` builds the "Latest daily flow" box from the Latest results row that has a flow class (no extra query): value, "Normal for late September" (days 1–10 early, 11–20 mid, 21 on late), and "Typical range **then**: p10–p90 (years)". "Then", not the mockup's "now": the latest validated day is weeks old (USGS approves later), and a caption says newer provisional flows aren't shown. `flow_classes` (one `flow_condition` query) puts each day's class in the table's verdict column, headed "Compared with the typical range", with "No regulatory standard applies to stream flow…" and a link to Methods `#typical-ranges`. The band itself is left to step 5 (the chart), which can take p10/p90 from the same `flow_condition` rows. Gage height (Bolivar) and groundwater depth get no box: no band exists for them.
- **Pressure site:** detail row, `nearest_monitoring_sites`, `pressures_near` counts.
- **Chart payload:** built in Python and embedded with Django's `json_script` (no extra endpoint, no escaping risk). The payload is limited to what the table shows.
- **Long daily series** ("Since 2016", about 3,980 points): sent as daily values and thinned in the browser by Chart.js's built-in decimation, so the table and the chart use the same data. The table is paginated (the design system's Pager) above 400 rows.
- **Period defaults:** water-quality sites and WQP wells default to "Since 2016" (median 12 readings, mostly 2016–2025, so "Last 12 months" would open most pages empty). Daily series default to "Last 12 months". Recorded as a decision (D79).

## 3. Database (migration 0025): the retrieval date
`public.source_last_retrieved(p_source_ids bigint[]) RETURNS TABLE (data_source_id bigint, last_retrieved date)`:
- **What it returns:** the local date of each source's latest **succeeded** import run, and nothing else: no counts, no errors, no user.
- **Security:** `SECURITY DEFINER`, owned by `envdb_definer` with a narrow read policy on `core_importrun`, `SET search_path`, and EXECUTE for `envdb_web` and `envdb_readonly` only. The same pattern as `series_last_reported` (0015, D62).
- **Reverse file** included.
- **Tests:**
  - Public gets the date, but still cannot read `core_importrun`;
  - failed and running runs are ignored;
  - the catalog checks for definer functions pass;
  - `docs/security.md` gets a matrix note.

## 4. Front end
- **Vendor Chart.js 4.6.1** (done Nov 25; 4.6.2 was too new, see section 0) under `static/vendor/chartjs/`: `chart.umd.min.js` and `LICENSE.md`, plus a README with version, source tarball, npm integrity and per-file SHA-256, like `static/vendor/leaflet/README.md`. No plugins (Kayden, Nov 24). The standard lines and the band are datasets; the time axis is a linear axis over day numbers with date labels; decimation is built in.
- **`static/js/site-chart.js`:**
  - reads the `json_script` payload and draws the chart;
  - wires the Chart/Table toggle (`aria-pressed`, focus kept);
  - respects `prefers-reduced-motion` (no animation);
  - colours come from the design-system tokens (`--chart-*`, checked for contrast in the design system), read with `getComputedStyle`.
- **Built Nov 25 (step 5b):**
  - The payload (`web.sites.chart_data`, built inside `readings_table` so nothing is queried twice): x is days since 1970 (a fraction of a day for sampled readings), points `[x, value, sign, beyond, provisional]`, standard lines clipped to their effective dates, the gage band from the same `flow_condition` query (now returning p10/p90 too).
  - The **legend is server-rendered HTML** with the design system's swatches, listing only what the chart holds; Chart.js's own legend is off. The figure starts `hidden` and the script shows it after drawing, so without JavaScript (or if Chart.js fails) the table is the page. `[hidden]` is restated in `site.css` because `.ae-chart` is `display: grid`.
  - One readings dataset with per-point shape (triangle for `<`/`>`), colour (danger when beyond the standard) and fill (hollow when provisional). Ticks on the first of a month or year. Decimation (min-max) for daily series. Animation off for `prefers-reduced-motion`. The Chart/Table toggle switches the plot and `#site-table` (table and pager) with `aria-pressed`.
  - The gage box's flow-class key became one caption line: the main column is narrower than the mockup's and the key wrapped badly.
  - **Checked in headless Chrome (Nov 25, Fedora, real data):** Wellsville gage (12 months and since 2016), Wellsville water-quality site pH (the Oct 2021 6.05 drawn red below 6.5), McHenry Valley Creek DO; desktop 1440 and phone 390; toggle both ways; no script errors. Vandermark Creek (1 reading) gets no chart.
  - **Size (follow-up):** the gage page is 286 KB for 12 months and 538 KB since 2016 (52 KB gzipped), mostly the table's repeated badge SVGs and 3,926 chart points; render time 0.25 s (P1 < 2 s). Caddy's `encode` (Phase 7) compresses it; sharing the badge icons through `<use>` would shrink the HTML further.
- **Accessibility (A1, A2):**
  - the chart canvas has `role="img"` and an `aria-label` summary ("Chloride, 12 readings 2021–2025, 1 above the standard");
  - the table is the full alternative, and the toggle is reachable by keyboard;
  - hollow and triangle points carry legend words, never colour alone;
  - phone layout from `P04-phone.html`.
- **No new third-party requests:** Chart.js is served from `static/`, as Leaflet is.

## 5. Decisions to record (D79–D82)
| # | Decision |
|---|---|
| D79 | Site page periods: "Last 12 months", "Last 5 years", "Since 2016". The default is "Since 2016" for sampled sites (water quality, WQP wells) and "Last 12 months" for daily series. Measure and period live in the URL. Every monitoring site opens with a "Latest results" table (each measure's latest reading, standard and verdict, as on the town page), and a measure is charted only with 3 or more readings in the period, else a sentence names the reading (Kayden, Nov 25: 37 of 50 sampled sites were visited once). |
| D80 | Charts use Chart.js core only (4.6.1, vendored; not the then two-day-old 4.6.2, Kayden Nov 25): standard lines and the p10–p90 band are datasets, and the time axis is linear (Kayden, Nov 24). The table is the complete alternative and holds the same rows. |
| D81 | The retrieval date of a source is the date of its latest succeeded import run, shown through a definer function that reveals only that date (0025), because Public cannot read import runs. |
| D83 | At a site with no water class (D73), a measure that has a standard in some class reads "Not compared · This site has no water class yet" (neutral badge), on the site page and the town page; "No standard" is kept for measures with no standard in any class (D77) (Kayden, Nov 25: Spring Mills Creek showed "No standard" for arsenic and pH) |
| D82 | Pressure pages: DEC facts with DEC's own labels and a "potential pressure, not evidence" caution. Spills known only to their town show the town and no point or distances (D67). The well operator is not shown: it is not stored. |

## 6. Out of scope (later sessions)
- "Follow this site" (Watch, US-25) and "Analyze this site": need accounts.
- The well operator (needs a `WellDetail.operator` column and an importer change).
- The wells map layer (D65).
- A typical-range band for groundwater depth (`flow_baseline` covers streamflow only).
- CSV export from the site page (A-pages, logged).

## 7. Build steps (one piece at a time; each explained, reviewed by Kayden, then tested)
| Step | Piece | Files | Tests |
|---|---|---|---|
| 0 | Branch; commit this plan | this file | — |
| 1 | Migration 0025 `source_last_retrieved` (section 3) | `core/sql/0025_*.sql` + reverse, `core/migrations/0025_*.py`, `docs/security.md` | `tests/security/test_source_last_retrieved.py`; catalog; reverse identical |
| 2 | Route, view, header and "About" for monitoring sites; 404 for unknown ids and for sites Public may not see | `web/urls.py`, `web/views.py`, `web/queries.py`, `templates/sites/detail.html` | `tests/pages/test_site.py`: header, class and citation, retrieved date, measures |
| 3 | Latest results table (shared include with P-03); series, standards and table: periods, empty state, fewer than 3 readings, verdicts, `<`/`>`, status badges, pager | queries, template, `templates/includes/status_table.html`, `web/display.py` | table rows match hand SQL; Public never sees provisional or rejected (also with `?provisional=1`); verdict words; empty state |
| 4 | Gage variant: latest flow and class, band, class column | queries, template | against `flow_condition`/`flow_baseline` rows; "no standard" wording |
| 5 | Vendor Chart.js; `site-chart.js`; Chart/Table toggle | `static/vendor/chartjs/`, `static/js/site-chart.js`, `static/css/site.css` | payload equals the table; the toggle works without JS (table visible); README hashes checked |
| 6 | Analyst provisional toggle (D46): hidden for Public, off by default, `?provisional=1`, hollow points, notice | view, template, JS | Analyst with and without the toggle; Public with `?provisional=1` gets validated only; the toggle is not saved |
| 7 | Pressure page (P-06): facts per type, map, nearest monitoring sites, spill-by-town state | `templates/sites/pressure_detail.html`, queries | per type; spill without point or distances; DEC labels; unknown codes shown as written |
| 8 | Links: town page rows, map popups, Spotlight results | `templates/towns/detail.html`, `static/js/county-map.js`, `web/search.py` | link targets; Spotlight tests updated |
| 9 | Deliberate breaks (RLS bypass via the toggle, wrong standard class, censored drawn as plain, a spill given distances); timing on real data (P1: pages < 2 s) | — | — |
| 10 | Docs: D79–D83 in the project record, `docs/analysis.md` (the queries), Methods links, README status, `docs/session-7-progress.md` (done Nov 26; Methods gained a "Distances" paragraph on the site pages and D67, and its anchor test now covers `#pressures`) | docs | `tests/pages/test_methods.py` |

**Step 9 as run (Nov 26).** Each break was made by hand, run against `tests.pages`, and reverted.

| Break | Caught by |
|---|---|
| The view lets anyone switch provisional on | the Public and inactive-user switch tests |
| RLS leaks provisional rows (a test-only `USING (true)` policy, with the view's check also broken) | new `test_the_switch_never_gets_past_rls`: the provisional 9 reaches the chart. With the policy in place as built, the page shows only the 3 validated readings even when the switch is wrongly on. |
| Any water class's standard applies | the standards, D49 and chart payload tests |
| A non-detect drawn as a plain reading (chart) / written without its `<` (table) | the chart payload and legend tests / the table and `reading_display` tests |
| Distances for a spill known only to its town (D67) | the town-only spill test |

**Timing on real data (Fedora, `runserver`, the second of two requests).** Every page is well under P1's 2 s:

| Page | Server |
|---|---|
| Home map / table / Towns list | about 0.3 s each |
| Bolivar (687 sites) / Genesee town pages | 0.32 s each |
| Genesee River gage (USGS 04221000), since 2016: 3,926 days, 537 KB | 0.21 s |
| Groundwater wells, since 2016 (about 3,900 days each) | 0.10 s |
| Busiest water-quality site (205 samples) | 0.06 s |
| Pressure pages | 0.03 to 0.13 s |
| Spotlight | 0.03 s |

Headless Chrome, from navigation start until the chart is drawn:

| Page | Desktop | Phone width, CPU 4× slower |
|---|---|---|
| Gage since 2016 | 0.46–0.82 s | 1.2–1.7 s |
| Well since 2016 | about 0.25 s | about 0.9 s |
| Gage, default period | 0.25 s | 0.5 s |

The gage since 2016 is the closest to the limit. These times leave out the download over a real connection, so the page-size follow-up (Caddy's `encode` in Phase 7; badge SVGs shared through `<use>`) matters most there. Not timed: an Analyst with provisional data switched on. Logging in would write a session row to `envdb`.

## 8. Checks Kayden runs at the end
```bash
.venv/bin/python manage.py test tests core
.venv/bin/python manage.py migrate --database=migrator        # 0025
.venv/bin/python manage.py runserver                          # then open a town, follow a site link
```
Pages to look at:
- a water-quality site with an exceedance (Vandermark Creek, `04-VANM-8.2`, dissolved oxygen 2024);
- a site with non-detects (the Burns sites);
- the Wellsville gage (USGS 04221000) with its band;
- an oil well, a cleanup site, and a spill (town only).

## 9. Risks
- **Chart.js is the first chart library in the project.** Keeping to core only, vendoring it, and having the table hold every value keeps it replaceable.
- **Definer functions widen what Public can learn.** 0025 returns one date per source, no more; the tests pin that.
- **Sparse water-quality data look thin on a chart.** That is why the default period is "Since 2016" and readings are drawn as points.
- **Accounts do not exist yet.** The provisional toggle is reachable only in tests until the accounts session (Analyst sign-in, G-02/G-03).
