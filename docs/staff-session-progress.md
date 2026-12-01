# Staff screens progress: logs, reference data and standards (Mac)

**Status (Nov 30, 2026):** built on `feature/staff-screens` (from `feature/analyst` at `b8abb8f`), merged into `main` the same day. `manage.py test tests core` passes (1,009 tests, in `envdb_test`). Plan: `docs/staff-session-plan.md`.

The staff site (`/staff/`) now has seven screens, up from one:

| Screen | Route | Who | What |
|---|---|---|---|
| S-16 Audit log | `/staff/core/auditlog/` | Admin | (already built) now on the shared role rule |
| S-17 Export log | `/staff/core/exportlog/` | Admin | every export: when, who, role, tool, filters in words, rows, checksum; filters by tool, role and date; search by user |
| S-10 Import runs | `/staff/core/importrun/` | Steward, Admin | read-only; a Steward sees what row-level security lets them see |
| S-15 Localities | `/staff/core/locality/` | Admin | read-only; the page says how to add a county (`manage.py add_locality`) |
| S-14 Reference data | `/staff/core/{unit,waterclass,sitetype,qualifier,parameter,datasource}/` | Admin | list, add, change; no delete |
| S-13 Standards | `/staff/core/standard/` | Admin | list, add, change; overlapping dates refused in plain words; no delete |

## Steps
Each step was one commit: tested in full, then broken on purpose.

| Commit | Step | What |
|---|---|---|
| `83a53d1` | 0 | The plan |
| `be3d76f` | 1 | `core/staff_access.py`: `RoleModelAdmin` with `view_roles`, `add_roles`, `change_roles`, `delete_roles`, answered by `app_role()`; the audit log moved onto it |
| `da648b9` | 2 | S-17 Export log |
| `49f4964` | 3 | S-10 Import runs |
| `04b2718` | 4 | S-15 Localities |
| `34bf668` | 5 | S-14 Reference data (six models on one `ReferenceAdmin`) |
| `50b4e6e`, `3ca3514` | 6 | S-13 Standards, then a fix for an end date before the start date |
| `b647b56` | 7 | Staff forms fit a phone (`static/css/admin-theme.css`) |
| (this commit) | 8 | Docs |

## Decisions (D99–D102 in the project record, numbered when this was merged on Nov 30)
- **D99 (was S1). Localities has no map preview.** The mockup draws one; it would be one more JavaScript file for a screen used rarely. The list shows name, level, FIPS, parent, number of towns and land area.
- **D100 (was S2). Reference data and standards are never deleted.** Rows are referenced by readings, sites and standards, so the database would refuse nearly every delete. A standard that stops applying gets an end date, so a past result still says which limit it was measured against. The database still lets an Admin delete (security.md section 2); the staff site just has no button and answers 403.
- **D101 (was S3). Staff model permissions come from `app_role()`, not from Django's permission rows.** Groups sit under row-level security and permission rows do not (D42), so a model admin names the roles that may view, add, change and delete (`core/staff_access.py`).
- **D102 (was S4). Overlapping standards are refused by the form,** in words that name the other standard ("These dates overlap another standard: Dissolved oxygen, class C, max, single sample, 2020-01-01 to open-ended."). The database's `standard_no_overlap` stays the backstop (tested: SQLSTATE 23P01).

## Verified
- **Tests:** 1,009 in all; 45 new, in `tests/security/` (`test_staff_access`, `test_exportlog_page`, `test_importrun_page`, `test_locality_page`, `test_reference_pages`, `test_standard_page`). `tests/security/staff_page.py` is the shared harness (`StaffPageCase`, with `get` and `post`), moved out of the audit log page's test.
- **Deliberate breaks,** each caught by a test unless noted:
  - the role check always answering yes;
  - a Steward allowed into the export log, and a delete permission on it;
  - an Add permission on Localities;
  - a delete permission on every reference table;
  - the standards form removed (Django's own wording instead of the plain message);
  - the end-before-start check removed: a standard ending before it starts, with nothing to overlap, **raised a 500** (`range lower bound must be less than or equal to range upper bound`, from the exclusion constraint). Found by that break, fixed in `3ca3514` with a field error, and tested;
  - "Analyst" added to Import runs' `view_roles`: **not caught by the model-level tests, because the staff site itself refuses Analysts first** (`accounts.staff.StaffSite`, 403). The two layers agree; only one has to hold.
- **Headless Chrome** (puppeteer-core in the scratchpad, not a project dependency) on the rendered pages with the test database's rows, at 1440 and 390 px: no sideways scroll on any list or form after `b647b56`. Before it, the Standards and Parameters forms were 18 px too wide on a phone, from a grid item that would not shrink below its dropdown.

## Open items found
- **Improved in session 11 (PRs #15 and #16; lists get about 260 px more, and the widest still scroll): wide lists at 1440 px scroll inside their frame.** With the left menu (275 px) and the filter column, the table gets about 540 px; on the export log, Rows and Checksum need a sideways scroll. The audit log does the same. A theme change in `admin-theme.css` (collapse the left menu by default, or move the filters above the table).
- **On a phone the filters sit above the table,** and the search box's button rendered oddly (the search bar was fixed in PR #15; the filters are still above the table). Same theme file.
- **Fixed in session 11 (D105): a concurrent overlap was a 500.** If two Admins save overlapping standards at the same instant, the second reaches the database's exclusion constraint after passing the form. Rare enough to leave; catching SQLSTATE 23P01 in `save_model` would close it.
- **Not built, as planned:** S-02 to S-06 (the review queue), S-07/S-08, S-09, S-12, S-18, and the staff homes S-01/S-11. The review queue is the next session.

## For the other session (its files)
From `feature/analyst-trends`, which is retired once Kayden says so: days with no typical range (`no_baseline`) are left out of the flow-class shares so the columns total 100%, with a caption giving their count; and no Trends series is chosen by default.

## Next
1. Kayden: review `feature/staff-screens`; it needs `feature/analyst` merged first. No migration was added.
2. Then: S-02 to S-06, the Steward's review queue.
