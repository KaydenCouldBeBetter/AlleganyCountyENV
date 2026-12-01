# Phase 6: testing the finished pages

**Branch:** `test/phase-6` · **Started:** Dec 1, 2026 · **Source:** `allegany-env-ui/docs/requirements.md` (user stories, role matrix, NFRs).

## Scope
In: the public pages, accounts, the Analyst pages, the staff Users, Sites and reference pages, the audit, export and import-run lists, and the command-line importers.

S-02 to S-06 were added in a second pass on Dec 1, after #27 merged. S-01, S-09 and S-11 were added in a third pass, after #32 merged (main `d547fc3`). Still out: S-18 (on hold). Stories that depend only on it are listed as out of scope, not as passed.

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

**Test run:** 1,458 tests passed on `envdb_sonnet_test` on `main` (`d547fc3`, #28 to #32 merged) plus this pass's changes. Earlier passes: 1,339 with #27 merged.

**What counts as evidence:** only this pass. Each named test was read for what it asserts; where a result is about something drawn or clicked, it was seen in headless Chrome in this pass.
Test files are under `tests/` (`pages`, `security`, `accounts`, `analysis`) and `core/tests/`.

## Summary of what is not passed
| # | What | Result | Where |
|---|---|---|---|
| F1 | Staff list page numbers 2 and up were invisible | **Passed** after retest on `main` (#27): contrast 10.75 (current), 6.44, and 7.77 on hover and Tab focus | |
| F2 | Staff list filter headings were 20 px targets | **Passed** after retest: 28 px at 1440 and 390; no axe finding | |
| F3 | Unlabelled delete box and broken description reference on the user page | **Passed** after retest: no axe finding; `test_staff_labels::every_field_has_a_name…`, `a_delete_box_names_its_town` | |
| F4 | Scrolling tables not reachable by keyboard; unnamed maps; 20 px map markers | **Passed** after retest on `main` (#24 merged) | |
| F5 | Cleanup sites have no table or list for Public (NFR A2) | **Passed** after retest on `main` (#30), third pass: each town page lists its cleanup sites. Real data, signed out: Friendship 5, Bolivar 2, Wellsville 2, Amity 2, Cuba 1, New Hudson 1, each the names of that town’s markers on the map and the count in `envdb`; all 18 sites are in a town (11 towns), so each is on one list. The other five towns’ lists were not opened | Kayden approved a list on Dec 1 |
| F6 | `SECRET_KEY` is committed (NFR S8) | **Failed** | known to the Opus session; deployment |
| F7 | In-app alerts (US-25, Should) are not built | **Failed** | A-09 |
| F8 | A county added with `add_locality` doesn’t appear in the public or Analyst pickers (US-21b, Should) | **Accepted limitation** (Kayden, Dec 1): one county is enough for this submission | |
| N1 | Backups and restore (US-23, NFR R1) | **Not checked**: on hold | Kayden |
| F9 | At 320 px a reading’s change page is 17 px wider than the screen, from the “History” button, with and without JavaScript (WCAG 1.4.10) | **Passed** after retest on `main` (#32): no sideways scroll at 320, 390 and 1440 px, as a Steward and an Admin, with JavaScript on and off; the history page too at 320 and 390 | |
| F10 | At 390 px, with a long signed-in name, the staff header’s theme button covers the page title | **Passed** after retest: the button is gone (D144). With a 56-character name the page title starts 16 px below the header at 320, 390, 768 and 1440 px | |
| F11 | On phones the staff header stayed 56 px tall, so the page title covered Log out and a tap there reached the title (found by the Opus session; on `main` before #32) | **Passed** after retest on `main` (#32). `elementFromPoint` at the middle of Log out, View site and every other link, button and field reaches that element: 320, 390, 768 and 1440 px on the staff home (an Admin with the long name, and a Steward), and every page in the third pass below. Log out is 60 × 20 px; axe’s target-size rule accepts it | |

The browser cache was turned off for these retests (`Network.setCacheDisabled`).

**Kayden’s decisions (Dec 1):** F5: add a list of cleanup sites. F8: one county is enough. US-04: the footer’s disclaimer and Methods link are enough on the Towns list and Watchlist.

## User stories
| Story | Criterion | Result | Evidence |
|---|---|---|---|
| US-01 | Boundaries and site markers by type; no login | Passed | Seen on the real home page: 29 town outlines and 72 markers in four types, signed out. `test_home::map_view_embeds_its_data_and_leaflet`, `test_queries::map_sites_are_this_countys_sites…`, `test_phase6::every_page_by_every_role` |
| | Toggle per pressure layer | Passed | Seen: unticking cleanup sites removed 18 markers (72 to 54) and added `?layers=` to the address; ticking restored them. `test_home::layers_parameter`, `a_pressure_type_gets_a_layer…`. Cleanup sites are the only pressure layer with markers here; spills and wells are not drawn (D65, D67) |
| | Validated only | Passed | `test_phase6::the_map_pages_give_public_no_unvalidated_value` |
| US-02 | Pressure counts and density | Passed | `test_phase6::a_town_gives_each_pressures_count_and_density` |
| | Latest status against the standard, with citation | Passed | `test_site::latest_results_compare_each_measure…`, `test_standards::latest_status_shows_the_range_and_its_citation`, `test_town::public_sees_the_validated_reading…` |
| | Nearest site and distance when the town has none | Passed | `test_town::town_without_a_site_shows_the_nearest…` |
| US-03 | Time-series chart with threshold line | Passed | Seen on a real site (pH): the chart drawn with 4 samples and two dashed standard lines (6.5 and 8.5, cited in the legend). `test_site::the_chart_payload_matches_the_readings`, `standard_lines_start_when_the_standard_does` |
| | Water class and citation; source and retrieval date | Passed | `test_site::header_names_the_site_its_town_class_and_source` |
| US-04 | Methods linked from every analysis page; disclaimer visible | Passed | `test_phase6::pages_that_compare_or_locate…`, `every_page_has_the_footers_disclaimer…`; Kayden accepts the footer on the Towns list and Watchlist |
| US-05 | Unique email; always Analyst; submitted role ignored | Passed | `test_register::a_new_email_makes_an_inactive_analyst…`, `a_role_sent_with_the_form_is_ignored`, `a_confirmed_email_gets_the_same_page…` |
| US-05b | Verification link: switches the account on once, works for 24 hours | Passed | `test_register::the_link_switches_the_account_on_once`, `a_link_works_for_24_hours` |
| | The email arrives | Not checked | No real mail delivery |
| US-06 | 2 to 5 towns side by side, table and chart; raw or per km² | Passed | `test_analyze_compare::fewer_than_two…`, `the_table_in_the_order_picked…`, `the_chart_follows_the_measure_the_basis…`; bar chart seen drawn (made-up data) |
| US-07 | Monthly and annual means; change between periods; slope per decade | Passed | `test_trends::monthly_summary_uses_local_months`, `trend_by_year` (period means from annual means, change, slope), `test_analyze_trends::tiles_match_analysis_trend_run_by_hand`, `the_drawn_line_is_the_slope…`; trend chart seen drawn with its line (made-up data) |
| | Streamflow percentile classes | Passed | `test_trends::flow_condition_classes`, `test_analyze_trends::flow_classes_for_streamflow_only` |
| US-08 | Value, standard, magnitude | Passed | `test_analyze_exceedances::each_row_says_what_was_measured_and_by_how_much` |
| | Totals match hand-run SQL | Passed | `test_analyze_exceedances::totals_match_hand_run_sql` |
| US-09 | Sorted list and map | Passed | `test_analyze_proximity::pressures_near_a_site_nearest_first`, `map_markers_and_table_only`; map seen drawn with the searched ring and markers (made-up data) |
| | Distances within 1% of PostGIS | Passed | `test_analyze_proximity::distances_are_postgis_geography…` |
| US-10 | Provisional flagged and switchable; never in Public views | Passed | `test_site::the_switch_never_gets_past_rls`, `test_visibility::matrix`, `test_phase6::the_map_pages_give_public_no_unvalidated_value` |
| US-11 | Attribution and provenance columns | Passed | `test_analyze_export::each_row_carries_its_provenance`, `test_phase6::every_tool_logs_its_export…` |
| | Every export logged | Passed | same; `test_analyze_export::no_file_without_its_log_row` |
| US-12 | Save, name, reopen, delete; owner only | Passed | `test_saved::saving_from_the_page…`, `rows_say_what_was_saved_and_open…`, `rename`, `delete_asks_first`, `only_your_own`; `test_owner_only::admin_does_not_see_other_users_rows` |
| US-13 | Re-runs never duplicate; reports counts; a failed run changes nothing | Passed for the five importers | `same_data_again_changes_nothing`, `imports_and_reports…` and `a_failure…changes_nothing` in each of `test_import_usgs`, `_wqp`, `_dec_wells`, `_dec_remediation`, `_dec_spills`. The staff screen is the next row |
| | Records the source and the retrieval date | Passed | `test_import_usgs::run_record_has_counts…` and `a_failure_part_way…` assert the finish time; the DEC run-record tests assert the source only, and no test asserts either for WQP. On `envdb`, all 8 succeeded runs of the five sources have a finish date |
| | Staff screen: asks for an import; a second request for the same source is refused; a failed import says nothing was changed | Passed | `test_import_pages::it_saves_a_waiting_request_and_shows_it`, `one_already_waiting_or_running`, `ten_minutes_after_the_last_one_even_if_it_failed`, `failed`. In a browser, throwaway database: the form submitted by keyboard saved one waiting request and a second try was refused with a link to it |
| US-14 | Unit and plausible-range check | Passed | `test_observation_add::each_measure_shows_its_unit_and_range`, `the_plausible_range` |
| | Saved provisional with manual provenance | Passed | `test_observation_add::it_is_provisional_entered_by_you…`, `it_says_it_needs_review_and_is_in_the_queue` |
| US-15 | Validate or reject, reason required; audited | Passed | `test_observation_review::validating_stamps_the_reviewer…`, `rejecting_saves_the_reason_and_hides_it`, `a_reason_is_a_choice_and_at_least_10_characters`, `a_rejected_reading_can_be_validated_again…` |
| | Rejected excluded from analyses | Passed | `test_standards::rejected_readings_are_never_used_even_by_admins`, `test_observation_review::rejecting_saves_the_reason_and_hides_it` |
| US-17 | Old and new value, who and when | Passed | `test_audit::correction_records_old_and_new_value`, `test_observation_history::the_whole_story_oldest_first` (who, old and new), `test_observation_change::the_whole_story_oldest_first` (when, as shown) |
| | Validated data can’t be deleted, only rejected | Passed | `test_writes::validated_observation_undeletable_by_any_role`, `test_observation_queue::nobody_deletes` |
| US-16 | Location in an assigned town (database); water class needs a citation | Passed | `test_writes::steward_refused_in_other_town…`, `steward_creates_site_in_own_town`, `test_site_page::another_town_is_refused…`, `bad_input` (the missing citation) |
| US-18 | Public reads validated; staff read rules; Stewards write only in their towns; forced RLS | Passed | `test_visibility::matrix`, `test_writes::steward_inserts_in_own_town_only`, `steward_updates_in_own_town_only`, `test_structure::every_protected_table_has_enabled_and_forced_rls`; 22 core tables with forced RLS on `envdb` |
| US-19 | Promote, demote, assign, deactivate; last Admin kept; audited | Passed | `test_users_form::each_change_leaves_exactly_one_role_and_is_audited`, `a_steward_gets_towns_and_loses_them`, `deactivating_ends_access…`, `test_groups::last_active_admin_cannot_be_removed`, `last_active_admin_cannot_be_deactivated` |
| US-20 | Standards with all fields and no overlap | Passed | `test_standard_page::admin_adds_a_standard_for_other_dates…`, `overlapping_dates_are_refused…`, `test_standard_overlap::same_class_overlap_is_refused` |
| | Sources with terms and attribution | Passed | On `envdb`, none of the 7 sources lacks terms or attribution; `test_reference_pages::admin_adds_a_row_and_it_is_audited`. `test_seed_reference_data::sources_carry_terms_and_attribution` covers two sources only |
| US-21 | Command saves a county and its towns, and a re-run updates them | Passed | `test_add_locality::creates_county_and_towns`, `rerun_updates_in_place…` |
| | Reading them from a TIGER file | Not checked | The tests pass in towns already read; the only file tests are for a missing or unreadable one |
| US-21b | Appears in all pickers (Should) | **Accepted limitation** (F8), not passed | `web.analyze_views.town_pick` and `web.views` use `HOME_COUNTY_FIPS`; staff pickers list every locality |
| US-22 | Filter by user, action, table, date; append-only | Passed | `test_audit_page::filter_by_user`, `filter_by_action_and_table`, `filter_by_date`, `test_audit::nobody_updates_deletes_or_truncates_audit_rows` |
| US-23 | Backups | Not checked: on hold | |
| US-24 | Submit an observation (Could) | Not built | |
| US-25 | Watchlist | Passed | `test_watchlist::follow_a_town_and_a_site_once_each`, `unfollow_is_your_own_only`, `rows_give_the_latest_status…` |
| | In-app alerts on exceedance (Should) | **Failed** (F7) | no trigger creates notifications |
| | RSS (Could) | Not built | |

## Role matrix
Page access for all four roles is asserted by `test_phase6::every_page_by_every_role`.

| # | Capability | Result | Evidence |
|---|---|---|---|
| 1 | Browse validated pages | Passed | `test_phase6::every_page_by_every_role`, `test_visibility::matrix` |
| 2 | Register, always Analyst | Passed | `test_register::a_role_sent_with_the_form_is_ignored`, `test_groups::nobody_can_self_grant_steward_or_admin` |
| 3 | Provisional for signed-in roles | Passed | `test_visibility::matrix` |
| 4 | Rejected: Steward’s towns and Admin only | Passed | `test_visibility::matrix`, `test_middleware::steward_sees_rejected_rows…`, `test_phase6::another_towns_reading_for_a_steward`, `test_observation_history::admins_and_stewards_of_the_town_and_nobody_else` |
| 5 | Analysis tools | Passed | `test_phase6::every_page_by_every_role`, `test_analyze::every_page_redirects_public`, `a_user_without_a_role_gets_403` |
| 6 | CSV export, logged | Passed | `test_phase6::every_tool_logs_its_export…`, `test_analyze_export::public_cannot_export` |
| 7 | Saved comparisons, watchlist: own only | Passed | `test_owner_only::each_user_sees_only_their_own`, `cannot_update_or_delete_someone_elses`, `test_saved::only_your_own`, `test_watchlist::unfollow_is_your_own_only` |
| 7 | Alerts | Not checked: none are created yet | `test_owner_only::notifications_owner_only…` covers reading |
| 8 | Submit an observation | Not built (Could) | |
| 9 | Import | Passed, database and screen | `test_writes::import_inserts_provisional_observations`, `import_cannot_touch_validated_rows`, `test_importrun_page::a_steward_sees_own_runs…`. The screen: `test_phase6::the_form_by_every_role` (Public 302; Analyst and a town Steward 403; the county’s Steward and an Admin 200), `test_import_pages::every_town_is_not_the_county`, `a_town_steward_is_refused_and_told_why` (the reason is on the page) |
| 10 | Enter, validate, reject, correct: Stewards in their towns, Admins | Passed | `test_phase6::the_reading_pages_by_every_role`, `test_observation_add::any_other_site_is_refused`, `the_database_has_the_last_word_on_the_town`, `test_observation_review::only_staff_and_only_in_their_towns`, `test_observation_change::another_town_is_view_only_and_says_why` |
| 11 | Sites and water classes | Passed | `test_site_page::only_stewards_and_admins_get_the_screens`, `another_town_is_refused…`, `bad_input` |
| 12 | Users, roles, assignments | Passed | `test_users_form::each_change_leaves_exactly_one_role…`, `a_steward_gets_towns…`, `test_groups::non_admin_cannot_remove_memberships` |
| 13 | Reference data | Passed | `test_reference_pages::a_steward_cannot_add_by_posting`, `test_writes::only_admin_writes_reference_tables` |
| 14 | Add locality by command only | Passed | `test_add_locality::creates_county_and_towns`, `test_locality_page::nothing_can_be_added…` |
| 15 | View audit log: Admin | Passed | `test_audit_page::everyone_else_is_refused`, `test_audit::only_admins_read_the_log` |
| 16 | Edit or delete audit entries: nobody | Passed | `test_audit::nobody_updates_deletes_or_truncates_audit_rows`, `triggers_block_modification…` |
| 17 | Delete a validated observation: nobody | Passed | `test_writes::validated_observation_undeletable_by_any_role` |
| 18 | Run backup | Not checked: on hold | |
| 19 | Restore from the server only | Not checked: no restore script yet | |

## Non-functional requirements
| ID | Result | Evidence |
|---|---|---|
| S1 Argon2, 12 characters | Passed | `test_settings::new_passwords_are_hashed_with_argon2`, `twelve_characters_pass`, `eleven_characters_are_too_short` |
| S2 HTTPS, HSTS, secure cookies | Not checked | The switch is tested (`test_settings::https_switch…`); nothing is deployed. HttpOnly and SameSite pass |
| S3 CSRF on all forms; 30-minute staff idle | Passed | `test_phase6::every_form_target_refuses_a_post_without_the_token` (now with the reading add, change, validate and reject forms and the Run an import form), `test_import_pages::the_form_needs_its_token` (403 without it, 302 with it); no `csrf_exempt` in the code; `test_staff::staff_idle_for_31_minutes…` |
| S4 Lockout | Passed | `test_lockout::the_fifth_failure_locks…`, `even_the_right_password_is_refused…`, `guessing_during_the_lock…` |
| S5 Least-privilege roles, none superuser | Passed | `envdb` read: no `envdb_*` role is superuser; owner and definer can't log in; only backup bypasses RLS |
| S6 RLS | Passed | `test_structure::every_protected_table_has_enabled_and_forced_rls`, `test_owner_only::each_user_sees_only_their_own` |
| S7 Parameterized queries | Passed by review | No `raw`/`extra`/`RawSQL`; the only formatted SQL inserts fixed function and table names (`web/analyze.py`) |
| S8 Secrets in the environment | **Failed** (F6) | `config/settings.py` |
| S9 Append-only audit log | Passed | `test_audit::nobody_updates_deletes_or_truncates_audit_rows`, `web_cannot_write_the_log_directly` |
| S10 Two-factor for Admins | Passed | `test_two_step::after_an_admins_password…`, `the_right_code_turns_it_on…`, `an_admin_session_without_the_second_step…` |
| P1 Pages < 2 s, analyses < 3 s | Passed on this machine | Below |
| P2 GiST on geometry; (site, parameter, time) index | Passed | `envdb`: GiST on site location (and its geography) and locality boundary; `observation_spt_idx` |
| P3 25 concurrent users | Not checked | No load test (not run against the shared server) |
| U1 Town status within 3 clicks | Passed | `test_phase6::home_to_a_towns_status_in_two_clicks…` |
| U2 Methods linked everywhere | Passed | Footer on every page: `test_phase6::every_page_has_the_footers_disclaimer…` |
| U2 Units always shown | Not checked | Unit text is asserted on some pages only; no page-by-page check |
| A1 WCAG 2.2 AA | Public and Analyst: passed the checks below (not a full conformance claim: screen reader not checked). Staff (Should): F1 to F3, F9 to F11 and the import screens pass | Below |
| A2 Table for every map and chart | Passed for cleanup sites (F5 retest: the town page’s list matches its markers). Home map, proximity and the three kinds of chart have a table; the other town and pressure-site maps were not compared point by point with their lists | `test_home::rows_are_every_town…`, `test_analyze_proximity::map_markers_and_table_only` |
| D1 Keys, constraints, unique source record | Passed | `test_writes::value_outside_plausible_range_refused`, `overlapping_effective_dates_refused`, `test_import_usgs::same_data_again_changes_nothing` |
| D2 UTC stored, Eastern shown | Passed | `USE_TZ` and `TIME_ZONE='UTC'` (read); `test_lockout::the_fifth_failure_locks…`, `test_sources::last_retrieved_is_the_latest…`, `test_trends::monthly_summary_uses_local_months` |
| D3 Geography distances | Passed | `test_proximity::pressures_within_radius_nearest_first`, `test_analyze_proximity::distances_are_postgis_geography…` |
| D4 Provenance; reject, never delete | Passed | `test_writes::nobody_deletes_observations_through_the_web`, export provenance tests |
| R1 Nightly backups | Not checked: on hold | |
| M1 Rebuildable with Docker Compose and README | Not checked | Rebuilding is not allowed from a worktree; do it before the demo |
| C1 Chrome, and phone width | Passed | Headless Chrome at 1440, 390 and 320 px |
| C1 Firefox, Edge, Safari | Not checked | Needs a person |

## Page times (NFR P1)
Real data on Fedora's `envdb` (4,378 sites, 15,612 readings), read only, best of two except the public pages. Server time only: it leaves out the network and the browser's drawing.
- **Public** (dev server, timed once): home 0.32 s, town table 0.33 s, towns 0.31 s, a town 0.43 s, towns CSV 0.34 s, methods, sources, sign-in and search under 0.05 s.
- **Analyses** (views run as an Admin in a read-only transaction): exceedances 0.04 s, proximity 25 km (2,909 results) 0.19 s, trends 0.09 s, comparison of 5 towns 0.10 s.
- **Site pages:** water quality 0.03 s; gage since 2016 0.06 s (403 KB).
- **Staff:** Sites list 0.08 s; other lists under 0.05 s.
- **Readings** (as an Admin, read only): review queue 0.01 s (empty today), all readings 0.10 s, a search 0.12 s; add, one reading and its history 0.01 s.

## Accessibility
**Method:** axe-core 4.14.0 (npm integrity checked; a local tool, not in the project), WCAG 2.0–2.2 A and AA rules, on 60 pages at 1440 and 390 px, saved from a rolled-back test with made-up data (error and empty states included). Keyboard walk on each; contrast of 8,941 pieces of text measured against their solid background; reflow at 320 px with and without JavaScript.

| Check | Result |
|---|---|
| Names, labels, roles (axe) | Passed; staff after #27 (F3) |
| Text contrast | Passed (staff page numbers retested). Text over map tiles is not measured |
| Target size | Passed after #27 (F2). Map markers fail only where two overlap (position is essential, which 2.5.8 allows) |
| Keyboard: every page can be tabbed with visible focus | Passed. Town shapes show focus with a thicker stroke |
| Keyboard: map popups (Enter, Escape, focus return), search, phone menu | Passed on the real home page |
| Keyboard: Save, Delete and Export dialogs | Passed: open by Enter, focus moves inside, Escape returns it |
| Reflow at 320 px | Passed: the first 60 pages. Reading pages: failed on one (F9), passed on retest |
| Tables for maps and charts | See A2 |
| Zoom 200% (1440 px window) | Passed: 60 pages, no sideways scroll or clipped text |
| Text spacing (1.4.12), at 1440 and 390 px | Passed: 60 pages, no sideways scroll or clipped text |
| Errors identified in text (3.3.1) | Passed on the five error pages tried: sign in, register, exceedances, compare, staff Add site. On the Analyze filters the summary names the field and links to it, but the field itself isn’t marked invalid |
| Heading order (best practice, not a WCAG rule) | Proximity jumps from the page title to a third-level heading; the other pages are in order |
| Screen reader | Not checked: needs a person |

## Reading pages (S-02 to S-06), second pass
16 pages (queue as Admin and Steward, add, add with errors, change, view-only, history, both confirmation pages, and the staff lists again), saved from a rolled-back test.

| Check | Result |
|---|---|
| axe, WCAG 2.0 to 2.2 A and AA, at 1440 and 390 | Passed: no violations |
| Contrast, 5,564 pieces of text | Passed |
| Sideways scroll at 1440 and 390; script errors | Passed: none |
| Without JavaScript, at 390 | Passed: no sideways scroll; every field is visible and each form has its submit button |
| Keyboard only | Passed: Tab reaches the fields and buttons on add, change and both confirmations, and the history page’s link; on the queue, Space ticks a reading and Tab reaches the action menu and its Run button. Submitting was not driven by keyboard in the browser |
| Screen reader | Not checked |

## Staff home and Run an import (S-01, S-09, S-11), third pass
**How:** a throwaway copy of `envdb_sonnet_test` (`envdb_sonnet_live`, dropped afterwards) with the fixture county, users and made-up import requests and runs, served by a second dev server; signed in by session cookie (as the county’s Steward, a Steward of one town, an Admin with a 56-character name, and an Analyst). Nothing ran an import or a worker, and `envdb` was not written. Headless Chrome with the cache off; axe-core 4.14.0 (WCAG 2.0 to 2.2 A and AA, including target size), contrast of every visible piece of text, sideways scroll, what a click at the middle of every link, button and field reaches, and a Tab walk with the focus outline checked. 43 page loads in the first run.

| Page | States | Widths |
|---|---|---|
| Run an import form, as the county’s Steward, an Admin, a town Steward (403) and an Analyst (403) | with data; refused | 1440, 390 and 320 (the Steward also without JavaScript) |
| A request’s page | waiting; waiting with no worker for over 2 minutes; running; finished (USGS with warnings, Water Quality Portal as an Admin, wells); failed with a run; failed without one | 1440, 390, 320 |
| Import runs list; staff home as a Steward, a town Steward and an Admin | | 1440, 390, 320 |

| Check | Result |
|---|---|
| axe | No violations on any page. Unresolved items: colour contrast where axe couldn’t decide (my own measurement covers them) and `th-has-data-cells` in the staff sidebar |
| Contrast | Passed: 1,896 pieces of text in the first run |
| Target size | Passed (axe `target-size`) |
| Sideways scroll, script errors | None at 1440, 390 and 320 px, with and without JavaScript |
| What a click reaches | Every link, button and field reached itself on every page; “Skip to main content” was left out, as it is off-screen until focused |
| Keyboard | Tab reaches every control with a visible outline. **Submitted with the keyboard alone**, with JavaScript on and off: Tab to Run import and Enter with nothing chosen gives “This field is required” and a summary; the arrow keys choose the source, Tab and Enter save the request and open its waiting page; a second try says the import is already waiting, with a link. Focus returns to the top of the page after an error (a full reload), where the alert is announced |
| Without JavaScript | The form, its tables and the request pages work; the form was submitted without JavaScript |
| Waiting page on a phone | Looked at 320 and 390 px: title, details, “Check again” and “All import runs” fit; no horizontal scroll |
| Status column | In “Latest requests” it is second, so it is on screen at 390 px (the later columns scroll inside the table’s own box, which can be focused) |
| The new link | The staff home’s Latest import card has “Run an import” for an Admin and the county’s Steward and not for a town Steward (`test_staff_home::the_link_is_for_admins_and_the_countys_steward_only`, `it_follows_the_run_an_import_page`); seen at 390 px as an Admin |

Not checked: a real import through a worker (the Opus session’s checks used a copy of `envdb`); the pages against real data; a screen reader; Firefox, Safari and Edge.

## Needs a person
- Firefox, Safari and Edge on the main journeys.
- A screen reader on: home (map and table view), a site page (chart and table), sign in and register, one analysis with export, a staff form.
- A real phone.
- Real email delivery, and the site under HTTPS once deployed.
- Load with about 25 users (P3), on the deployed machine rather than a shared development server.
- Rebuild from the README on a clean machine.
