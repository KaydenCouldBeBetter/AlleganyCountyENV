# Session 9 progress: Analyze (Mac)

**Status (Nov 30, 2026):** built on `feature/analyst` (from `main` at `7157810`), not yet pushed or merged. `manage.py test tests core` passes (961 tests, in `envdb_test`). Signed-in Analysts, Stewards and Admins have an **Analyze** section at `/analyze/`:
- **A-01 hub:** a card per tool with its last run, and the user's recent exports.
- **A-02 Exceedances:** readings beyond their standards, by town, measure and date.
- **A-03 Proximity:** pressures within a distance of a monitoring site or a town, on a map and in a table.
- **A-04 Trends:** two periods compared at one site, with the change per decade.
- **A-07 CSV export:** every tool exports, and every export is logged.

Plan, with what changed while building: `docs/session-9-analyst-plan.md`. Decisions D94–D98 are in the project record.

## Steps
Each step was one commit: planned, tested in full, broken on purpose (every break caught by a test), and, where it has a page, checked in headless Chrome at 1440 and 390 px.

| Commit | Step | What |
|---|---|---|
| `6b9f9b8` | 0 | The plan, with Kayden's answers (scope, town picker, trend pairs, Q1–Q3) |
| `4fd5b49` | 1 | Access (`analyst_required`, one rule with the provisional switch), routes, tabs, the header link |
| `f116cc1` | 2 | The hub: tool cards, "Last run" from the session, the user's 5 latest exports |
| `e9db62a` | 3 | Spotlight pick mode: chips over a checkbox list (or a `<select>`), searched locally |
| `679d1e6` | 4 | The exceedance queries, with totals checked against hand-written SQL |
| `d5131a8` | 5 | The exceedance report page: filters and their errors, tiles, table, provisional notice, empty state, pager |
| `d720222` | 6 | CSV export: dialog and no-JS page, POST, log row first in the same transaction, migration **0029** `import_run_dates` |
| `35039c5` | 7 | Proximity: site or town, the radius checked twice, DEC labels, the map with the searched area, export |
| `6b35273` | 8 | Trends: the pairs with 3+ years, default periods, tiles, chart and line, flow-class shares, export |
| `263e9b0` | 9 | An Analyst's journey with a real sign-in and CSRF enforced; real-data timing |
| (this commit) | 10 | Docs: this file, D94–D98, `docs/analysis.md`, `docs/security.md` section 13, Methods, README |

## Verified
- **Tests:** 961. The Analyze tests are in `tests/pages/test_analyze*.py`, and 0029's are in `tests/security/test_import_run_dates.py`.
- **Deliberate breaks**, 27 in all, each caught:
  - an Admin seeing everyone's exports on the hub;
  - pairs counted as readings checked;
  - a non-detect counted as an exceedance;
  - a download without its log row, a GET that downloads, the log's hash not the file's;
  - formulas left in CSV cells;
  - the page's radius check removed (the database alone);
  - a town-only spill drawn on the map;
  - no savepoint around the database's radius check;
  - a trend pair offered with 2 years;
  - the trend line fitted to the bucket number;
  - provisional data on without `?provisional=1`;
  - this year's partial data in the default periods;
  - and the 5-town limit, chip removal and the typed text being submitted, in the picker.
- **Headless Chrome** (puppeteer-core in the scratchpad, not a project dependency; Kayden, Nov 30), on `envdb`'s data:
  - the picker: 22 checks;
  - the export dialog: opens, keeps focus, closes with Escape and Cancel, and is a link to the confirmation page without JavaScript;
  - every page at desktop and phone width: no sideways scroll, no script errors.

  This found and fixed:
  - "Daily mean of 1 readings";
  - dates wrapping in the table;
  - a 120-row monthly table under the chart (now behind Chart/Table, as on the site pages);
  - crowded year labels on a phone;
  - a slope shown as −152.007.
- **Speed on real data (NFR P1, < 3 s):**

  | Page | Time |
  |---|---|
  | Exceedances, whole county | 33 ms |
  | Proximity, 25 km around a gage | 32 ms |
  | Proximity, 25 km around the Town of Wellsville (2,909 pressures; too many to draw) | 161 ms |
  | Trends, Wellsville gage by month | 68 ms |

- **Migration 0029** applied to the Mac's `envdb`, reversed to 0028 (function and column grant gone, 0025's grants kept) and applied again.

## On the Mac's `envdb` (Nov 30)
- 18 exceedances in the county, of 428 readings checked: pH 12, iron 4, dissolved oxygen 2; the newest is July 2024.
- 17 site and measure pairs have 3+ years. For the demo: Almond for exceedances (5), the Wellsville gage for trends. Over 2016–2020 vs 2021–2025: 432 → 353 ft³/s (−18.4%), about −152 ft³/s per decade.
- 5 km around the Wellsville gage: 70 pressures (68 wells, 2 cleanup sites). All 1,616 spills are known only to their town, so they appear only when measuring from a town.

## Worth knowing
- **Exports read their filters from the POST body,** so `include_provisional` takes the parameters to look at. A dialog's form posts to the bare export URL with the filters as hidden fields.
- **`.ae-modal`, `.ae-spot` and `.ae-fieldset` set `display`,** which beats `[hidden]` and a closed `<dialog>`. `site.css` restates both.
- **A fixture attribute named `run`** shadows unittest's `TestCase.run` (the error is "'int' object is not callable"). The export tests use `import_run`.
- **Proximity shows only the picker for the chosen "Measure from"** with CSS `:has()`. Without it both pickers show, and the radio decides.
- **An untracked file `the_tragedy_of_the_missing_wifi.txt`** appeared in the working tree during the session. It isn't part of this work and was left out of every commit.

## Next
1. Kayden: review `feature/analyst`, push it, and open the PR into `main`. Then pull on Fedora and run `migrate --database=migrator` for 0029.
2. Try it signed in as an Analyst: each tool, provisional on and off, an export from each, opened in a spreadsheet.
3. Then: A-05 compare towns and A-06 saved comparisons; or the staff screens (S-12 users, the review queue, S-17 export log); or Phase 7.
