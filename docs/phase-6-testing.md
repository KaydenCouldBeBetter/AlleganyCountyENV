# Phase 6: testing the finished pages

**Branch:** `test/phase-6` · **Started:** Dec 1, 2026 · **Source:** `allegany-env-ui/docs/requirements.md` (user stories, role matrix, NFRs).

## Scope
In: the public pages, accounts, the Analyst pages, the staff Users, Sites and reference pages, the audit, export and import-run lists, and the command-line importers.

Out of this pass: S-01 to S-06, S-09, S-11 and S-18 (not built or on hold). Stories that depend only on them are listed as out of scope, not as passed.

## How a result is recorded
| Result | Means |
|---|---|
| **Passed** | A named test asserts the criterion and passed in this pass, or a check made in this pass is described with what was seen |
| **Failed** | The criterion is not met, with how to reproduce it |
| **Not checked** | Nothing proves it either way, with why |

A page existing proves nothing. A criterion with several parts gets a row per part. A test is cited only after reading that it asserts the part, not from its name.

## Work
1. **User stories** US-01 to US-25: each acceptance criterion, against the tests. Write a test where a criterion has none and can have one.
2. **Role matrix** rows 1 to 19: each cell that a role may or may not do.
3. **Non-functional** S1–S10, P1–P3, U1–U2, A1–A2, D1–D4, R1, M1, C1.
4. **Accessibility** (WCAG 2.2 AA) on every page in scope: names and labels, contrast, keyboard use and visible focus, heading and landmark structure, table alternatives for every map and chart, 1440 and 390 px, without JavaScript.
5. **Page times** (P1: pages under 2 s, analyses under 3 s) on real data, read only.
6. **Fix** what fails in this session's files, each on a small branch with a test. Report the rest with steps to reproduce.

## Needs a person
Firefox, Safari, Edge, a screen reader, a real phone, and the demo machine under HTTPS. These stay "Not checked".

## Rules
Tests run only on `envdb_sonnet_test`. `envdb` is read, never written. No load test against port 8000. No migrations.

# Results (Dec 1, 2026)

**Test run:** 1,204 tests passed on `envdb_sonnet_test` on this branch (`main` plus `tests/pages/test_phase6.py`).
Test files are under `tests/` (`pages`, `security`, `accounts`, `analysis`) and `core/tests/`.

## Summary of what is not passed
| # | What | Result | Where |
|---|---|---|---|
| F1 | Staff list page numbers 2 and up are invisible (blue on blue) | **Failed**; being fixed on `feature/staff-readings` | shared staff theme (Opus session) |
| F2 | Staff list filter headings are 20 px targets (needs 24) | **Failed**; being fixed on `feature/staff-readings` | staff theme (Opus session) |
| F3 | The user change page has an unlabelled delete box for a Steward's town, and a broken description reference | **Failed**; being fixed on `feature/staff-readings` | S-12 (Opus session). Two problems, so four in F1 to F3 |
| F4 | Scrolling tables not reachable by keyboard; unnamed maps; 20 px map markers | **Failed** on `main`, fixed in PR #24 | |
| F5 | Cleanup sites have no table or list for Public: only their map markers (NFR A2) | **Failed** | Kayden decides |
| F6 | `SECRET_KEY` is committed (NFR S8) | **Failed** | known to the Opus session; deployment |
| F7 | In-app alerts (US-25, Should) are not built | **Failed** | A-09 |
| F8 | A county added with `add_locality` doesn't appear in the public or Analyst pickers (US-21): they show the home county only | **Failed** as written | Kayden decides |
| N1 | Backups and restore (US-23, NFR R1) | **Not checked**: on hold | Kayden |

F1 to F3 are marked passed only after they have been retested on `main`.

**For Kayden to decide:** (1) F5: add a list of cleanup sites to the town page, or accept the map with keyboard-reachable markers? (2) F8: is one county enough for the submission? (3) The Towns list and Watchlist have no "Indicative only" box of their own (their mockups have none); every page's footer says it and links the Methods. Is that enough for US-04?

## User stories
| Story | Criterion | Result | Evidence |
|---|---|---|---|
| US-01 | Boundaries and site markers by type; no login | Passed | `test_home::map_view_embeds_its_data_and_leaflet`, `test_queries::map_sites_are_this_countys_sites…`; `test_phase6::every_page_by_every_role` |
| | Toggle per pressure layer | Passed | `test_home::layers_parameter`, `a_pressure_type_gets_a_layer…`. The instant toggle by script was not re-checked in a browser |
| | Validated only | Passed | `test_phase6::the_map_pages_give_public_no_unvalidated_value` |
| US-02 | Pressure counts and density | Passed | `test_phase6::a_town_gives_each_pressures_count_and_density` |
| | Latest status against the standard, with citation | Passed | `test_site::latest_results_compare_each_measure…`, `test_standards::latest_status_shows_the_range_and_its_citation`, `test_town::public_sees_the_validated_reading…` |
| | Nearest site and distance when the town has none | Passed | `test_town::town_without_a_site_shows_the_nearest…` |
| US-03 | Time-series chart with threshold line | Passed | `test_site::the_chart_payload_matches_the_readings`, `standard_lines_start_when_the_standard_does` (the data; drawing seen in session 7) |
| | Water class and citation; source and retrieval date | Passed | `test_site::header_names_the_site_its_town_class_and_source` |
| US-04 | Methods linked from every analysis page; disclaimer visible | Passed, with decision 3 | `test_phase6::pages_that_compare_or_locate…`, `every_page_has_the_footers_disclaimer…` |
| US-05 | Unique email; always Analyst; submitted role ignored | Passed | `test_register::a_new_email_makes_an_inactive_analyst…`, `a_role_sent_with_the_form_is_ignored`, `a_confirmed_email_gets_the_same_page…` |
| US-05b | Email verification | Passed | `test_register::the_link_switches_the_account_on_once`, `a_link_works_for_24_hours`; real mail delivery not checked |
| US-06 | 2 to 5 towns side by side, table and chart; raw or per km² | Passed | `test_analyze_compare` |
| US-07 | Monthly and annual means; change between periods; slope per decade | Passed | `test_trends` (analysis), `test_analyze_trends::tiles_match_analysis_trend_run_by_hand`, `the_drawn_line_is_the_slope…` |
| | Streamflow percentile classes | Passed | `test_trends::flow_condition_classes`, `test_analyze_trends::flow_classes_for_streamflow_only` |
| US-08 | Value, standard, magnitude | Passed | `test_analyze_exceedances::each_row_says_what_was_measured_and_by_how_much` |
| | Totals match hand-run SQL | Passed | `test_analyze_exceedances::totals_match_hand_run_sql` |
| US-09 | Sorted list and map | Passed | `test_analyze_proximity::pressures_near_a_site_nearest_first`, `map_markers_and_table_only` |
| | Distances within 1% of PostGIS | Passed | `test_analyze_proximity::distances_are_postgis_geography…` |
| US-10 | Provisional flagged and switchable; never in Public views | Passed | `test_site::the_switch_never_gets_past_rls`, `test_visibility::matrix`, `test_phase6::the_map_pages_give_public_no_unvalidated_value` |
| US-11 | Attribution and provenance columns | Passed | `test_analyze_export::each_row_carries_its_provenance`, `test_phase6::every_tool_logs_its_export…` |
| | Every export logged | Passed | same; `test_analyze_export::no_file_without_its_log_row` |
| US-12 | Save, name, reopen, delete; owner only | Passed | `test_saved` (`only_your_own` includes an Admin); `test_owner_only` |
| US-13 | Re-runs never duplicate; reports added/updated/rejected; records source and date; a failed run changes nothing | Passed for the importers | `test_import_usgs`, `_wqp`, `_dec_wells`, `_dec_remediation`, `_dec_spills`. The staff import screen (S-09) is out of scope |
| US-14, US-15, US-17 | Manual entry, review, corrections | Out of scope (S-02 to S-06) | Their database rules are in `test_writes` |
| US-16 | Location in an assigned town (database); water class needs a citation | Passed | `test_site_page`, `test_writes::steward_refused_in_other_town…` |
| US-18 | Public reads validated; staff read rules; Stewards write only in their towns; forced RLS | Passed | `test_visibility`, `test_writes`, `test_structure::every_protected_table_has_enabled_and_forced_rls`; 22 core tables with forced RLS on `envdb` |
| US-19 | Promote, demote, assign, deactivate; last Admin kept; audited | Passed | `test_users_form`, `test_users_actions`, `test_groups` |
| US-20 | Standards with all fields and no overlap; sources with terms and attribution | Passed | `test_standard_page`, `test_standard_overlap`, `test_reference_pages`, `test_seed_reference_data::sources_carry_terms_and_attribution` |
| US-21 | Command loads towns from TIGER | Passed | `test_add_locality` |
| US-21b | Appears in all pickers | **Failed** (F8) | `web.analyze_views.town_pick` and `web.views` use `HOME_COUNTY_FIPS`; staff pickers list every locality |
| US-22 | Filter by user, action, table, date; append-only | Passed | `test_audit_page`, `test_audit::nobody_updates_deletes_or_truncates_audit_rows` |
| US-23 | Backups | Not checked: on hold | |
| US-24 | Submit an observation (Could) | Not built | |
| US-25 | Watchlist | Passed | `test_watchlist` |
| | In-app alerts on exceedance (Should) | **Failed** (F7) | no trigger creates notifications |
| | RSS (Could) | Not built | |

## Role matrix
Page access for all four roles is asserted by `test_phase6::every_page_by_every_role`.

| # | Capability | Result | Evidence |
|---|---|---|---|
| 1 | Browse validated pages | Passed | `test_phase6`, `test_visibility` |
| 2 | Register, always Analyst | Passed | `test_register`, `test_groups::nobody_can_self_grant_steward_or_admin` |
| 3 | Provisional for signed-in roles | Passed | `test_visibility::matrix` |
| 4 | Rejected: Steward's towns and Admin only | Passed | `test_visibility::matrix`, `test_middleware` |
| 5 | Analysis tools | Passed | `test_phase6`, `test_analyze` |
| 6 | CSV export, logged | Passed | `test_phase6`, `test_analyze_export::public_cannot_export` |
| 7 | Saved comparisons, watchlist: own only | Passed | `test_owner_only`, `test_saved`, `test_watchlist` |
| 7 | Alerts | Not checked: none are created yet | `test_owner_only::notifications_owner_only…` covers reading |
| 8 | Submit an observation | Not built (Could) | |
| 9 | Import | Passed at the database; screen out of scope | `test_writes` (import role), `test_importrun_page` |
| 10 | Enter, validate, reject, correct | Database rules passed; screens out of scope | `test_writes`, `test_audit` |
| 11 | Sites and water classes | Passed | `test_site_page` |
| 12 | Users, roles, assignments | Passed | `test_users_*`, `test_groups` |
| 13 | Reference data | Passed | `test_reference_pages`, `test_writes::only_admin_writes_reference_tables` |
| 14 | Add locality by command only | Passed | `test_add_locality`, `test_locality_page::nothing_can_be_added…` |
| 15 | View audit log: Admin | Passed | `test_audit_page`, `test_audit::only_admins_read_the_log` |
| 16 | Edit or delete audit entries: nobody | Passed | `test_audit` |
| 17 | Delete a validated observation: nobody | Passed | `test_writes::validated_observation_undeletable_by_any_role` |
| 18 | Run backup | Not checked: on hold | |
| 19 | Restore from the server only | Not checked: no restore script yet | |

## Non-functional requirements
| ID | Result | Evidence |
|---|---|---|
| S1 Argon2, 12 characters | Passed | `test_settings` |
| S2 HTTPS, HSTS, secure cookies | Not checked | The switch is tested (`test_settings::https_switch…`); nothing is deployed. HttpOnly and SameSite pass |
| S3 CSRF on all forms; 30-minute staff idle | Passed | `test_phase6::every_form_target_refuses_a_post_without_the_token`; no `csrf_exempt` in the code; `test_staff::staff_idle_for_31_minutes…` |
| S4 Lockout | Passed | `test_lockout` |
| S5 Least-privilege roles, none superuser | Passed | `envdb` read: no `envdb_*` role is superuser; owner and definer can't log in; only backup bypasses RLS |
| S6 RLS | Passed | `test_structure`, `test_owner_only` |
| S7 Parameterized queries | Passed by review | No `raw`/`extra`/`RawSQL`; the only formatted SQL inserts fixed function and table names (`web/analyze.py`) |
| S8 Secrets in the environment | **Failed** (F6) | `config/settings.py` |
| S9 Append-only audit log | Passed | `test_audit` |
| S10 Two-factor for Admins | Passed | `test_two_step` |
| P1 Pages < 2 s, analyses < 3 s | Passed on this machine | Below |
| P2 GiST on geometry; (site, parameter, time) index | Passed | `envdb`: GiST on site location (and its geography) and locality boundary; `observation_spt_idx` |
| P3 25 concurrent users | Not checked | No load test (not run against the shared server) |
| U1 Town status within 3 clicks | Passed | `test_phase6::home_to_a_towns_status_in_two_clicks…` |
| U2 Units shown; methods linked everywhere | Passed for Methods (footer); units not checked page by page | `test_phase6`, unit assertions in the page tests |
| A1 WCAG 2.2 AA | Public and Analyst: **Failed** on `main`, passing the checks below after PR #24. Staff (Should): **Failed** (F1–F3) | Below |
| A2 Table for every map and chart | **Failed** for cleanup sites (F5); other maps and all charts have one | `test_home` table view, `test_analyze_proximity`, `test_site`, `test_analyze_trends`, `test_analyze_compare` |
| D1 Keys, constraints, unique source record | Passed | `test_writes`, `test_standard_overlap`, importer re-run tests |
| D2 UTC stored, Eastern shown | Passed | `USE_TZ`, `TIME_ZONE='UTC'`; Eastern asserted in `test_lockout`, `test_trends`, `test_sources` |
| D3 Geography distances | Passed | `test_proximity`, `test_analyze_proximity` |
| D4 Provenance; reject, never delete | Passed | `test_writes::nobody_deletes_observations_through_the_web`, export provenance tests |
| R1 Nightly backups | Not checked: on hold | |
| M1 Rebuildable with Docker Compose and README | Not checked | Rebuilding is not allowed from a worktree; do it before the demo |
| C1 Chrome, Firefox, Edge, Safari; phone width | Chrome and phone width passed; others not checked | |

## Page times (NFR P1)
Real data on Fedora's `envdb` (4,378 sites, 15,612 readings), read only, best of two. Server time only: it leaves out the network and the browser's drawing.
- **Public** (dev server): home 0.32 s, town table 0.33 s, towns 0.31 s, a town 0.43 s, towns CSV 0.34 s, methods, sources, sign-in and search under 0.05 s.
- **Analyses** (views run as an Admin in a read-only transaction): exceedances 0.04 s, proximity 25 km (2,909 results) 0.19 s, trends 0.09 s, comparison of 5 towns 0.10 s.
- **Site pages:** water quality 0.03 s; gage since 2016 0.06 s (403 KB).
- **Staff:** Sites list 0.08 s; other lists under 0.05 s.

## Accessibility
**Method:** axe-core 4.14.0 (npm integrity checked; a local tool, not in the project), WCAG 2.0–2.2 A and AA rules, on 60 pages at 1440 and 390 px, saved from a rolled-back test with made-up data (error and empty states included). Keyboard walk on each; contrast of 8,941 pieces of text measured against their solid background; reflow at 320 px with and without JavaScript.

| Check | Result |
|---|---|
| Names, labels, roles (axe) | Failed on `main`: F3, F4. Public and Analyst clean after PR #24 |
| Text contrast | Passed except F1. Text over map tiles is not measured |
| Target size | Failed: F2, F4. After PR #24, map markers fail only where two overlap (position is essential, which 2.5.8 allows) |
| Keyboard: every page can be tabbed with visible focus | Passed. Town shapes show focus with a thicker stroke |
| Keyboard: map popups (Enter, Escape, focus return), search, phone menu | Passed on the real home page |
| Keyboard: Save, Delete and Export dialogs | Passed: open by Enter, focus moves inside, Escape returns it (Save and Delete checked with A-06) |
| Reflow at 320 px | Passed: 60 pages, with and without JavaScript |
| Tables for maps and charts | See A2 |
| Zoom 200% (1440 px window) | Passed: 60 pages, no sideways scroll or clipped text |
| Text spacing (1.4.12), at 1440 and 390 px | Passed: 60 pages, no sideways scroll or clipped text |
| Errors identified in text (3.3.1) | Passed on the five error pages tried: sign in, register, exceedances, compare, staff Add site. On the Analyze filters the summary names the field and links to it, but the field itself isn’t marked invalid |
| Heading order (best practice, not a WCAG rule) | Proximity jumps from the page title to a third-level heading; the other pages are in order |
| Screen reader | Not checked: needs a person |

## Needs a person
- Firefox, Safari and Edge on the main journeys.
- A screen reader on: home (map and table view), a site page (chart and table), sign in and register, one analysis with export, a staff form.
- A real phone.
- Real email delivery, and the site under HTTPS once deployed.
- Load with about 25 users (P3), on the deployed machine rather than a shared development server.
- Rebuild from the README on a clean machine.
