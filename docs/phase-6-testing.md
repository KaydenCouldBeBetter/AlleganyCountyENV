# Phase 6: testing the finished pages

**Branch:** `test/phase-6` · **Started:** Dec 1, 2026 · **Source:** `allegany-env-ui/docs/requirements.md` (user stories, role matrix, NFRs).

## Scope
In: the public pages, accounts, the Analyst pages, the staff Users, Sites and reference pages, the audit, export and import-run lists, and the command-line importers.

S-02 to S-06 were added in a second pass on Dec 1, after #27 merged. A third pass, later on Dec 1 on `main` at `f19efec`, adds S-01 and S-11 (the staff home pages, #29) and S-09 (running an import, #32), and retests F5, F9, F10 and Log out on phones. Still out: S-18 (on hold) and the backup part of S-11, which isn't built (D137). Stories that depend only on them are listed as out of scope, not as passed.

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

**Test run:** 1,339 tests passed on `envdb_sonnet_test` on `main` with #27 merged, plus the two reading-page tests added to `test_phase6.py`. Third pass: 1,453 pass on `envdb_test` (1,450 on `main` at `f19efec`, plus 3 new in `test_phase6.py`).

**Dec 2 (US-21 file, U2, A2):** 1,481 tests pass with 1 expected failure (F13, since fixed: 1,483 pass, none expected to fail) on `envdb_sonnet_test`, on `main` at `a24015b` plus the 23 tests added here (`tests/commands/`, `tests/pages/test_map_matches_list.py`, `tests/pages/test_units_shown.py`, `tests/security/test_staff_units.py`). None of the new tests was run against a deliberately broken app.

**What counts as evidence:** only this pass. Each named test was read for what it asserts; where a result is about something drawn or clicked, it was seen in headless Chrome in this pass.
Test files are under `tests/` (`pages`, `security`, `accounts`, `analysis`) and `core/tests/`.

## Summary of what is not passed
| # | What | Result | Where |
|---|---|---|---|
| F1 | Staff list page numbers 2 and up were invisible | **Passed** after retest on `main` (#27): contrast 10.75 (current), 6.44, and 7.77 on hover and Tab focus | |
| F2 | Staff list filter headings were 20 px targets | **Passed** after retest: 28 px at 1440 and 390; no axe finding | |
| F3 | Unlabelled delete box and broken description reference on the user page | **Passed** after retest: no axe finding; `test_staff_labels::every_field_has_a_name…`, `a_delete_box_names_its_town` | |
| F4 | Scrolling tables not reachable by keyboard; unnamed maps; 20 px map markers | **Passed** after retest on `main` (#24 merged) | |
| F5 | Cleanup sites have no table or list for Public (NFR A2) | **Passed** after retest on `main` (#30): see the third pass | Kayden approved a list on Dec 1 |
| F6 | `SECRET_KEY` is committed (NFR S8) | **Passed** after #45: the key is gone from the code, and production refuses to start without its own (`test_production_settings::test_production_needs_its_own_long_key`, `test_the_old_committed_key_is_gone`). The old key is still in the git history, and nothing uses it | |
| F7 | In-app alerts (US-25, Should) are not built | **Failed** | A-09 |
| F8 | A county added with `add_locality` doesn’t appear in the public or Analyst pickers (US-21b, Should) | **Accepted limitation** (Kayden, Dec 1): one county is enough for this submission | |
| N1 | Backups and restore (US-23, NFR R1) | **Not checked**: on hold | Kayden |
| F9 | At 320 px a reading’s change page is 17 px wider than the screen, from the “History” button, with and without JavaScript (WCAG 1.4.10) | **Passed** after retest on `main` (#32): no sideways scroll on the change page, its history and the queue at 320 px, with and without JavaScript, for an Admin, a county Steward and a town Steward | |
| F10 | At 390 px, with a long signed-in name, the staff header’s theme button covers the page title | **Passed** after retest on `main` (#32): the theme button is gone (D144), and with a 42-character name the page title starts below the header at 320, 390, 768 and 1440 px | |
| Log out | On a phone the page title covered Log out, so it couldn’t be tapped | **Passed** after retest on `main` (#32): a real tap or click on Log out signed out at 320, 390, 768 and 1440 px | |
| F11 | A signed-in name of about 40 characters (an email address) makes the staff header, and so every staff page, wider than a phone: a 36-character name scrolls at 320 px and a 42-character one at 390 px; 18 characters fit (WCAG 1.4.10) | **Passed** after retest on `main` (#35): names of 18 to 58 characters fit at 320, 390, 768 and 1440 px | Found in this pass |
| F12 | Tabbing to a link in a staff list’s wide table can leave it mostly hidden: the frame scrolls only when none of the link shows. The last sort link on Import runs showed 3 of 111 px behind the filter column. Five of the seven lists tried were affected, at 1440 or 390 px (WCAG 2.4.7, 2.4.11) | **Passed** after retest on `main` (#36): on seven staff lists at 1440 and 390 px, every focused link in a table stays visible | Found in this pass |
| F13 | A monitoring site with no validated readings is drawn on its town's map and counted (“2 monitoring sites in this town”), but is a row in no list: the readings table has only sites with a reading (NFR A2, “a table for every map”) | **Passed** after the fix (found Dec 2, failed; Kayden approved a row) | Was: give a town a second stream gage with no validated reading and the map and the count had it but no list did. Now the readings table has a row for it, “No validated readings yet” (`web.sites.town_sites_without_readings`). `test_map_matches_list`: every monitoring point is a row of the table and none twice, in Alfred (one site without readings), Almond (none) and Wellsville (its only site has none, and the table still appears); the count above the table equals its sites; the row's words. With the fix switched off, 4 of those tests fail. Seen in the page's HTML, not in a browser: the new row's layout at 390 and 320 px was not looked at. How many such sites `envdb` holds was not counted |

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
| US-13 | Re-runs never duplicate; reports counts; a failed run changes nothing | Passed for the five importers | `same_data_again_changes_nothing`, `imports_and_reports…` and `a_failure…changes_nothing` in each of `test_import_usgs`, `_wqp`, `_dec_wells`, `_dec_remediation`, `_dec_spills`. Through the staff screen (S-09): see the third pass |
| | Records the source and the retrieval date | Passed | `test_import_usgs::run_record_has_counts…` and `a_failure_part_way…` assert the finish time; the DEC run-record tests assert the source only, and no test asserts either for WQP. On `envdb`, all 8 succeeded runs of the five sources have a finish date |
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
| | Reading them from a TIGER file | Passed | `test_add_locality_file` (6 tests, `tests/commands/`): `--file` reads a made-up TIGER-style zip written by `tiger_file.py` (state code 99; two active towns, a reservation with FUNCSTAT F, and a town of another county). Only the two active towns of the county are saved; areas from ALAND (10.0, 20.0, county 30.0 km²); boundaries are WGS84 multipolygons within 1e-5° of the file's squares and the county outline covers them; the SHA-256 printed is the file's; a re-run keeps the same rows; a county with no active towns in the file saves nothing. No change to `core/` was needed. Not done: breaking `read_towns` to see these fail (it is in `core/`). Not the real Census download (needs the network) |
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
| 9 | Import | Passed, with the screen (third pass) | `test_writes::import_inserts_provisional_observations`, `import_cannot_touch_validated_rows`, `test_importrun_page::a_steward_sees_own_runs…`; the screen: `test_phase6::the_import_pages_by_every_role` and the third pass. The matrix says a Steward is “Assigned”; the screen admits only Stewards assigned the whole county (Kayden’s answer 8, Dec 1), so a town Steward is told why they can’t |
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
| S2 HTTPS, HSTS, secure cookies | Passed behind Caddy; **the real front isn't checked** | `test_proxy_and_email` (forms over HTTPS, `https://` links, HSTS, Secure cookies, the redirect). Practice run through Caddy, with requests sent as the front would: the same, plus no `Server` header (`docs/session-11-deployment.md`, step 4). Through Cloudflare Tunnel or Funnel: after step 6 |
| S3 CSRF on all forms; 30-minute staff idle | Passed | `test_phase6::every_form_target_refuses_a_post_without_the_token` (now with the reading add, change, validate and reject forms, and the import form); no `csrf_exempt` in the code; `test_staff::staff_idle_for_31_minutes…` |
| S4 Lockout | Passed | `test_lockout::the_fifth_failure_locks…`, `even_the_right_password_is_refused…`, `guessing_during_the_lock…` |
| S5 Least-privilege roles, none superuser | Passed | `envdb` read: no `envdb_*` role is superuser; owner and definer can't log in; only backup bypasses RLS |
| S6 RLS | Passed | `test_structure::every_protected_table_has_enabled_and_forced_rls`, `test_owner_only::each_user_sees_only_their_own` |
| S7 Parameterized queries | Passed by review | No `raw`/`extra`/`RawSQL`; the only formatted SQL inserts fixed function and table names (`web/analyze.py`) |
| S8 Secrets in the environment | Passed (F6) | `test_production_settings`; production's secrets are only in its env file |
| S9 Append-only audit log | Passed | `test_audit::nobody_updates_deletes_or_truncates_audit_rows`, `web_cannot_write_the_log_directly` |
| S10 Two-factor for Admins | Passed | `test_two_step::after_an_admins_password…`, `the_right_code_turns_it_on…`, `an_admin_session_without_the_second_step…` |
| P1 Pages < 2 s, analyses < 3 s | Passed on this machine | Below |
| P2 GiST on geometry; (site, parameter, time) index | Passed | `envdb`: GiST on site location (and its geography) and locality boundary; `observation_spt_idx` |
| P3 25 concurrent users | Passed on this machine | Practice run, 25 visitors pausing 3 to 10 s on each page: median 0.34 s, 95th percentile 0.96 s, none over 2 s (four Gunicorn processes; one process had 18 of 328 pages over 2 s). On the live machine: after going live |
| U1 Town status within 3 clicks | Passed | `test_phase6::home_to_a_towns_status_in_two_clicks…` |
| U2 Methods linked everywhere | Passed | Footer on every page: `test_phase6::every_page_has_the_footers_disclaimer…` |
| U2 Units always shown | Passed for every place that shows a measured value, with one limit below | Page by page, in this pass. **Town:** `test_town` (status table value). **Site:** `test_site` (latest and readings tables, the standard, the chart data and the measure list). **Exceedances:** `test_units_shown::ExceedanceUnitTests` (value, standard and difference of every row carry that measure's own unit; the CSV's `unit` on every row matches the database). **Trends:** `TrendUnitTests` (every mean in the table; `unit` on all 10 CSV rows) and `test_analyze_trends` (stat labels, “per decade”). **Proximity and Compare:** `km`, `/km²` and the column names `distance_km`, `land_area_km2`, `per_km2`. **Staff:** `test_staff_units` (queue, change page, add form's 17 measures, parameters list: four readings on four units, each shown with its own). The fixtures give each measure a different unit, so one unit for all would fail. Pages with no measured value: Home, Towns list, Watchlist (read in the templates, not by test). Methods has only worked examples, and they carry units (“&lt; 1 µg/L”, “wells per km²”). **Limit:** on the staff add and correction forms, the box you type a number into doesn't name the unit. The measure picker (add) and the current value (correction) name it beside it, and the add form's help says “In the measure's unit”. The standard form says “In the parameter's canonical unit”. Kayden to say if that is enough |
| A1 WCAG 2.2 AA | Public and Analyst: passed the checks below (not a full conformance claim: screen reader not checked). Staff (Should): F1 to F3, F9 and F10 pass; **F11 and F12 failed**, fixed on branches | Below |
| A2 Table for every map and chart | Cleanup sites now have a list (F5, retested); before that, **failed** for them. Home map, proximity and the three kinds of chart have a table. **Compared point by point on Dec 2:** the pressure-site maps **pass**; the town map **passed for everything but one case, F13, now fixed** | `test_home::rows_are_every_town…`, `test_analyze_proximity::map_markers_and_table_only`, and in `test_map_matches_list`: the town map draws exactly the town's exact-point sites (id, name, type, page, coordinates against the database; no well, none known only to the town); every row of the readings table is a point; every cleanup point is a row of the cleanup list, and the one known only to the town is listed and not drawn; each pressure count equals the points drawn plus those not drawn; a pressure page draws itself and exactly the 3 sites in its Nearest table, at their stored coordinates; a town-only spill or cleanup draws and lists nothing |
| D1 Keys, constraints, unique source record | Passed | `test_writes::value_outside_plausible_range_refused`, `overlapping_effective_dates_refused`, `test_import_usgs::same_data_again_changes_nothing` |
| D2 UTC stored, Eastern shown | Passed | `USE_TZ` and `TIME_ZONE='UTC'` (read); `test_lockout::the_fifth_failure_locks…`, `test_sources::last_retrieved_is_the_latest…`, `test_trends::monthly_summary_uses_local_months` |
| D3 Geography distances | Passed | `test_proximity::pressures_within_radius_nearest_first`, `test_analyze_proximity::distances_are_postgis_geography…` |
| D4 Provenance; reject, never delete | Passed | `test_writes::nobody_deletes_observations_through_the_web`, export provenance tests |
| R1 Nightly backups | Not checked: on hold | |
| M1 Rebuildable with Docker Compose and README | Passed: the practice run rebuilt the whole site from an empty volume with `compose.production.yml` and the README's commands (migrate, the county, the five imports, the Admin). A clean machine is still to try | |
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
| Reflow at 320 px | Passed: the first 60 pages. Reading pages: **failed** on one (F9) |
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

## Staff home pages and imports (S-01, S-11, S-09), third pass
Dec 1, on `main` at `f19efec` plus this branch's tests (1,453 tests pass on `envdb_test`). Pages were seen in headless Chrome against throwaway databases: one built from scratch with made-up users and readings, for the states (empty queue, no towns, refused, waiting, running, failed, succeeded), and one that is a copy of the Mac's `envdb` (4,378 sites, 15,616 readings), migrated to 0034, for the numbers and the times. `envdb` itself was only copied, and is still at migration 0029. Neither throwaway database is kept.

### What the screens promise
| Screen | Criterion | Result | Evidence |
|---|---|---|---|
| S-01 | Steward’s home: queue count for their towns, their towns, the latest import | Passed | `test_staff_home::counts_what_the_review_queue_shows_for_each_role`, `the_oldest_reading_is_named`, `your_towns`, `latest_import_is_the_newest_one_the_steward_may_see`. Seen: the card’s number equalled the rows on the queue page (town Steward 1, county Steward 2, Admin 2) |
| | The count leaves out USGS provisional readings and says so (D136) | Passed | `test_staff_home::usgs_provisional_readings_are_not_counted_and_the_card_says_so`. On the copy of `envdb` all 159 provisional readings are USGS, so all three roles saw “Nothing is waiting for review” and the note, which matches the database |
| | A town Steward isn’t told “No import runs yet” when a county run exists | Passed | `test_staff_home::a_county_run_hidden_from_a_town_steward_is_not_called_missing` |
| | Only Stewards and Admins; no cards on Django’s app pages | Passed | `test_phase6::the_staff_home_is_for_stewards_and_admins_only`, `test_staff_home::only_stewards_and_admins_get_the_page`, `the_app_pages_have_no_cards_and_run_none_of_their_queries` |
| S-11 | Admin’s home: pending reviews for all towns, and the latest four audit entries | Passed | `test_staff_home::counts_what_the_review_queue_shows_for_each_role` (Admin), `the_four_latest_audit_entries` (four, newest first, linked). Seen: the card’s four entries equalled the four newest rows of `audit.audit_log` |
| | Last backup, and its failure state | **Not built** (US-23 on hold, D137) | `test_staff_home::no_backup_card` asserts that no card pretends |
| S-01, S-11 | Every link works for the role that sees it | Passed | New: `test_phase6::every_link_on_the_staff_home_works_for_the_role_that_sees_it` (a Steward of one town, the county’s Steward, an Admin: every link answers 200). Also followed in Chrome on the four home pages and the S-09 and S-10 pages: all 200 |
| S-01, S-11 | A way to S-09 from the home page | Passed after #37 | Was missing. Now a Steward assigned the county has it in the Latest import card, and an Admin in an Imports card; a town Steward has none. `test_staff_home::ImportLinkTests`. Seen at 1440 and 390 px: axe clean, no sideways scroll, and the link opens Run an import |
| S-09 (US-13) | Only Admins and Stewards assigned the whole county may ask; a town Steward is told why | Passed | New: `test_phase6::the_import_pages_by_every_role`. `test_import_pages::test_admins_and_the_countys_stewards_get_the_form`, `a_town_steward_is_refused_and_told_why`, `every_town_is_not_the_county`, `nobody_else`; at the database, `test_import_requests::test_an_admin_and_the_countys_steward_may_ask`, `nobody_else_may`, `every_town_is_not_the_county`, `only_as_yourself`. Seen: a town Steward gets 403 with the reason in words |
| | The web app only saves a request: three columns, nothing forged | Passed | `test_import_requests::the_web_app_can_write_only_three_columns`, `test_import_pages::nothing_else_in_the_post_counts`, `it_starts_no_import_and_never_uses_the_import_login` |
| | One at a time per source and county, and a 10-minute wait, as plain form errors | Passed | `test_import_pages::one_already_waiting_or_running`, `two_at_once`, `ten_minutes_after_the_last_one_even_if_it_failed`, `the_time_given_is_eastern_and_never_too_early`. Seen: the “already waiting” message with its “See its progress” link, and “Try again after 11:09 ET” for a request that ended at 10:58 |
| | Reports added, updated, rejected and skipped; the source and finish time; who asked | Passed | `test_import_pages::test_finished`, `each_source_says_what_its_counts_mean`, `each_sources_last_success`, `the_latest_five_requests_by_name`. Seen: the finished page, and the form’s “Last successful imports” and “Latest requests” |
| | A failed import says nothing was changed, and the next one still runs | Passed | `test_import_pages::test_failed`, `failed_before_there_was_a_run`; `test_import_worker::a_failed_import_changes_nothing_and_the_next_one_still_runs`, `killed_during_an_import`. These use fake importers; the real importers’ failure tests are cited under US-13 |
| | Names, never email addresses | Passed | `test_import_pages::no_email_is_shown_to_anyone`. Seen on the form, a request’s page and the runs list |
| | Waiting with no worker running says so, and tells Admins the command | Passed | `test_import_pages::waiting_with_no_worker`. Not seen with a live worker: see below |
| | The form needs its token | Passed | `test_import_pages::the_form_needs_its_token`, and now `test_phase6::every_form_target_refuses_a_post_without_the_token` |

**Deliberate breaks of the three new tests,** each caught: a Steward of one town allowed into the form (the role test failed for that Steward); the import form exempt from CSRF (the CSRF test failed for it); a dead link on the home page (the link test failed).

### Accessibility
**Method:** as above: axe-core 4.14.0 (WCAG 2.0 to 2.2 A and AA rules, then its best-practice rules), then keyboard, contrast, reflow, zoom and text spacing, on 13 pages: home as a Steward of one town, the county’s Steward, a Steward with no towns and an Admin; the S-09 form as an Admin and as the county’s Steward; S-09 refused (a town Steward); a request waiting, running, failed and succeeded; Import runs as an Admin and as the county’s Steward.

| Check | Result |
|---|---|
| Names, labels, roles (axe) at 1440 and 390 px | Passed: no violations on any of the 13 pages. axe could not decide the contrast of Django’s Add, Change and View links (an icon is their background): measured by hand, the lowest ratio was 5.83 |
| Contrast of every piece of text | Passed: none failed on any page, at either width |
| Target size | Passed (axe, 2.5.8) |
| Page titles, heading order, landmarks, language | Passed: each page has its own title and `lang`; headings go in order; no axe best-practice finding |
| Keyboard: Tab order, visible focus, not covered | Passed on all 13 pages except one link on Import runs (**F12**) |
| Keyboard: asking for an import | Passed: Tab to Source, typing a letter chooses it, Tab, Tab, Enter saves the request and opens its page. With and without JavaScript. Opus listed this as not checked |
| Errors in text (3.3.1) | Passed on three states: nothing chosen (“This field is required.”, with the summary announced as an alert, the field marked invalid and described by its message), “already waiting” and “too soon”. axe clean on the first two. Focus stays at the top of the page after an error (no script moves it) |
| Reflow at 320 px, with and without JavaScript | Passed on all pages with an 18-character name; **F11** for names of 36 characters (320 px) or 42 (390 px) and longer |
| Zoom 200% (720 px window) and text spacing (1.4.12) | Passed: no sideways scroll; the only clipped text is the visually hidden table headers and headings |
| Without JavaScript, at 390 px | Passed: no sideways scroll; both fields and the button are there and work |
| Screen reader | Not checked: needs a person |

### Page times (NFR P1)
On the copy of the Mac’s `envdb`, server time as in the first pass (a first request, then the best of three):

| Page | Time |
|---|---|
| Admin home | 0.054 s, then 0.023 s |
| Steward homes (county, town) | 0.034 s |
| Run an import (Admin, county Steward) | 0.034 s to 0.038 s |
| A request’s page (finished, waiting) | 0.030 s |
| Import runs (Admin) | 0.039 s |

### F5, retested
The town page lists its cleanup sites in a table with a caption and a link for each. On the copy of `envdb`: the Town of Friendship shows 5 and Bolivar 2, as the database does. No sideways scroll at 1440 or 390 px. axe found only the known overlap of map markers (position is essential, which 2.5.8 allows).

### Moved from #39
Sonnet's #39 repeated most of this pass, so it was closed. These parts weren't here yet:

| What | Result | Evidence |
|---|---|---|
| Who can open a request's page when it's waiting, running, finished or failed (before, only waiting) | Passed | `test_phase6::the_import_pages_by_every_role`. Public is sent to sign in, an Analyst gets 403, a Steward of one town gets 404, and the county's Steward and an Admin get the page |
| The “Run an import” link shows exactly when that page opens, and goes away when a Steward loses the county | Passed | `test_staff_home::the_link_is_offered_exactly_when_the_page_opens` |
| F5 on Fedora's real data | Passed, checked again for this: in all 11 towns that have cleanup sites, the list has as many rows as `envdb` has sites (18 in total). Only the numbers were compared, signed out, on the preview at `d547fc3` (the town pages haven't changed since) | |
| What a click reaches, at 1440, 390 and 320 px | Passed in Sonnet's check on `d547fc3`, before #34 to #37; not repeated. On the staff home, Import runs and S-09 pages, the middle of every link, button and field reached that element. “Skip to main content” was left out because it's off-screen until focused | |

**Deliberate breaks,** each caught by these two tests and missed by the earlier versions of the same two test files (other test files weren't run on the breaks): a Steward with no towns may import for every county; the link ignores the page's rule; only Admins can open a request that has started; row-level security shows finished and failed requests to everyone.

**Not moved:** tests already covered here, tests for #39's card, and its long-name results, because the long name never appeared on the page (F11 has the correct result).

### Not checked
- A live worker through the pages: waiting, then running, then finished. Opus did it with real imports in a throwaway copy (`docs/session-11-staff-imports.md`); here each state was seen from rows put in place by hand. No real import was run, because the importers call the USGS, Water Quality Portal and DEC web services.
- The worker running for days, or as a service (deployment).
- Screen reader, Firefox, Edge, Safari, a real phone.
- Retested on `main` after #34 to #37 (`10f7a40`): F11 (names of 18 to 58 characters, which scrolled sideways before) and F12 (seven lists, five of which hid a focused link before) both pass.

## Needs a person
- Firefox, Safari and Edge on the main journeys.
- A screen reader on: home (map and table view), a site page (chart and table), sign in and register, one analysis with export, a staff form.
- A real phone.
- Real email delivery, and the site under HTTPS once deployed.
- Load with about 25 users (P3), on the deployed machine rather than a shared development server.
- Rebuild from the README on a clean machine.
