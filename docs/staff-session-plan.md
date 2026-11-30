# Staff session plan: read-only logs, reference data and standards (S-10, S-13, S-14, S-15, S-17)

**Branch:** `feature/staff-screens`, from `feature/analyst` at `b8abb8f` · **Written:** Nov 30, 2026 (Mac) · **Status:** plan, written for a Sonnet session; nothing built yet.

Goal: grow the staff site (`/staff/`) beyond the audit log (S-16, the only screen built) with the screens whose rules are already fixed by the database and the mockups. Each is the same Django-admin pattern, so a session can build them one commit at a time.

The file is `staff-session-plan.md`, not `session-10-*`: another session (on `feature/analyst`) plans session 10 for the remaining Analyst screens. Number this one when the branches meet.

## 0. Working beside the other session
| Rule | Why |
|---|---|
| This branch changes `core/admin.py`, new `core/staff_*.py` files, `templates/admin/*`, `static/css/admin-theme.css`, `tests/security/` and `tests/staff/` | The other session owns `web/`, `templates/analyze/`, `templates/sites/`, `static/css/site.css`, the Spotlight and analyze JS, and `tests/pages/test_analyze*.py` |
| No migration | The other session holds 0030. If a step turns out to need one, stop and ask Kayden |
| No decision numbers (D99 onward are the other session's) | Write decisions as `S1`, `S2`… here; number them when merging |
| Never commit to `feature/analyst`; never push | |
| `docs/` files touched: only this plan and `docs/staff-session-progress.md`. README and `project-record.md` get a short staff note in the last step, after checking `git log feature/analyst` for edits to the same lines | Both sessions edit those two files |

## 1. What exists (checked Nov 30)
- `accounts.staff.StaffSite`: Steward or Admin by `app_role()`, `database_role(request)` for the role, 30-minute idle sign-out, no admin login page.
- `core/admin.py`: only `AuditLogAdmin` (S-16). Its access check asks Django groups. The comment in `accounts/staff.py` says per-role permissions "come with the staff screens", so they do not exist yet.
- `core/audit_display.py`: JSON snapshots to readable before/after. Reused later by S-06.
- `templates/admin/base_site.html` and `static/css/admin-theme.css`: the restyle. Mockups are `allegany-env-ui/screens/staff/S*.html`; notes are `allegany-env-ui/docs/annotations.md`, section Staff.
- Tests: `tests/security/test_audit_page.py` is the pattern (requests on the rolled-back connection acting as `envdb_web`, so RLS applies as in production, with `pass_second_step` for Admins).
- Database grants (docs/security.md section 2): reference tables are R for everyone, I/U/D for Admin only; `import_run` is R own or own localities for a Steward, all for an Admin; `export_log` is R all for an Admin, own for others.

## 2. Build steps (one commit each, tested, broken on purpose)
0. **This plan.**
1. **One access rule for model admins.** `core/staff_access.py`: a `RoleModelAdmin` mixin with `view_roles`, `add_roles`, `change_roles` and `delete_roles` tuples, answered from `accounts.staff.database_role(request)` (the same source as the database). `has_module_permission` follows view. Move `AuditLogAdmin` onto it (view `('admin',)`, nothing else) so one rule exists. Tests: for each role (Public, Analyst, Steward, Admin) and each permission, with a tiny test admin class.
2. **S-17 Export log.** `core/admin.py`: read-only `ExportLogAdmin`, Admin only. Columns: when (ET), user, role, tool, filters in words (from `filters.label`, else the JSON shortened with `audit_display.short`), rows, short SHA-256 (full in the detail page). Filters: tool, role, date (today, past 7 days; the same `DateFilter` shape as S-16), user. Search: user name. 50 per page, newest first. Tests: Admin sees every user's rows, Steward and Analyst get 403, Public goes to sign in; no add, change or delete; the filters; a filter value with HTML is escaped.
3. **S-10 Import runs.** Read-only `ImportRunAdmin`, Steward and Admin. Row-level security decides what a Steward sees (own runs and their localities'); the admin adds no filter of its own and has a test proving it. Columns: started (ET), source, town, status badge, run by (or "scheduled"), added, updated, rejected, skipped. Filters: source, status, date. The error message is shown on the detail page only. Tests: a Steward does not see another Steward's run; an Admin sees all; no add, change or delete.
4. **S-15 Localities.** Read-only `LocalityAdmin`, Admin only: name, FIPS, type, state, number of towns. No add permission; the page tells the admin the command to run: `manage.py add_locality <fips> --name "<name>"`. **The map preview in the mockup is left out** (one more JS file for a screen used rarely); recorded as S1.
5. **S-14 Reference data.** One shared `ReferenceAdmin` base for Units, Water classes, Site types, Qualifiers, Parameters (with plausible range) and Data sources (terms, attribution). Admin may view, add and change; **no delete** (rows are referenced by readings and standards; the database would refuse most deletes with a foreign-key error, so the button is removed rather than shown and failing; recorded as S2). Plain-language form errors for the existing constraints (range min above max, duplicate code). Tests: each model's list and form for Admin; Steward 403; a duplicate code gives a form error, never a 500; the audit log gets a row for a change.
6. **S-13 Standards.** `StandardAdmin` on the same base: value, comparator, statistic, averaging period, class, citation, effective from and to, filters by parameter and class. The EXCLUDE constraint (overlapping dates) raises SQLSTATE 23P01; catch it in the form's `clean` or `save_model` inside a savepoint and say which standard overlaps ("Overlaps the standard for pH, class C, effective 2008-06-12 to open-ended"), never a 500. Mockup limits are samples; the real rows are shown. Tests: an overlapping standard is refused with the other one named; non-overlapping adjacent dates are accepted; two different classes may overlap; the edit is audited.
7. **Look and feel checks.** Each new list and form at 1440 and 390 px in headless Chrome (puppeteer-core in the scratchpad, as in session 9): no sideways scroll, no script errors, tables readable on a phone, badges not colour alone.
8. **Docs.** `docs/staff-session-progress.md`; `docs/security.md` section 12 (which role may do what in the staff site); README status line; `project-record.md` decisions S1–S2 and the open item list.

## 3. Cleanups in the same session (outside the other session's files)
- **Retire `feature/analyst-trends`:** it duplicates A-04 and conflicts with `feature/analyst` in five files. Its worktree is `.claude/worktrees/analyst-trends`. Delete only when Kayden says so, after step 0, because it is the only copy of two ideas (below).
- **Ideas to hand to the other session** (its files, so not ported here), from `docs/session-9-trends-plan.md` on that branch:
  - days with no typical range (`no_baseline`) are left out of the flow-class shares so the three columns total 100%, with a caption giving their count;
  - no series is chosen by default, so a visit to the Trends tab runs nothing until one is picked.
- Make sure `git status` in the main checkout has no stray files committed by accident: the untracked `the_tragedy_of_the_missing_wifi.txt` mentioned in the session 9 notes stays out of every commit.

## 4. Deliberate breaks to try in step 7
Each must be caught by a test:
- a Steward allowed into the export log;
- `has_delete_permission` left on for a reference table;
- the Import runs admin filtered in Python (hiding the fact that RLS is what limits it);
- an overlapping standard raising a 500;
- a filter value rendered without escaping;
- the add button shown on Localities.

## 5. Out of scope, and why
| Screens | Why not now |
|---|---|
| S-02 to S-06 Observations (review queue, reject with reason, add, change, history) | The core Steward workflow and the largest piece: bulk actions, an intermediate page, locality-scoped autocomplete, correction reasons. Its own session, next |
| S-07, S-08 Sites | A Leaflet pin widget with a latitude and longitude alternative (WCAG 2.5.7) and a trigger-set town |
| S-09 Run import | Needs a safe way to start the importers from a request |
| S-12 Users | Authentication critical: roles by group, last Admin protected, another Admin resetting two-step. Wants its own review |
| S-18 Backups | Needs the backup service script (Phase 8) |
| S-01, S-11 Staff homes | Their dashboard modules point at screens not built yet |

## 6. Defaults taken (Kayden can change any of them)
- Reference data: Admin adds and changes, nobody deletes (S2).
- Localities: no map preview (S1).
- S-17 shows the filters' words when `filters.label` exists, and the JSON otherwise.
- All commits: short plain messages, no co-author line.
