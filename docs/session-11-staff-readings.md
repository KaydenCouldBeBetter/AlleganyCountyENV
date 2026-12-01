# S-02 to S-06 Readings: plan (US-14, US-15, US-17)

**Branch:** `feature/staff-readings`, from `main` at `cc49b5d` · **Session:** Opus · **Status:** built Dec 1, 2026; in review.

Stewards (in their towns) and Admins review provisional readings, reject them with a reason, enter readings by hand, correct values and see each reading's history.

## What the database already does
| Rule | Where |
|---|---|
| Stewards add and change readings only at sites in their towns; Admins anywhere; nobody deletes | policies in 0009, no DELETE grant |
| A rejected reading needs a reason | `observation_reject_needs_reason` |
| A value must be in its plausible range | `observation_check_range` |
| Who reviewed it and when come from the database | `observation_stamp_review` |
| Every change is audited, reasons included | `audit_row_change` |

## Problems to solve
1. **An import undoes a correction.** It may change any provisional reading, and validated ones with no `reviewed_by`. A correction changes neither the status nor `reviewed_by`. The rule is in `import_update` (0014), the two qualifier policies, and both loaders (`owned_by_importer`).
2. **A correction has nowhere to put its reason,** and an old reason must not pass for a new one.
3. **Any column can be written.** The web role may update every column of a reading, so a mistake in a form could change its site, time or source. It may also insert a reading as validated, or as entered by someone else.
4. **Reviewing stops USGS updates.** Any review takes a reading out of the importer's reach (D54). All 155 provisional readings in `envdb` (since Oct 1, 2026) are from USGS, which normally approves or revises them itself. Validating the whole queue would stop updates to all of them. See R1.
5. **A reviewed reading keeps its `P` flag,** because the importer can't change it. `default_start` fetches from the oldest reading with that flag, so each routine import would reach further back for good. It must look only at readings the importer may still change.
6. **What someone reviewed may not be what they save.** An import can change a value after the queue was loaded, so validating by id alone could publish a number nobody saw.
7. **S-06 can't just read readings as the definer.** `series_last_reported` (the Live badge) relies on the definer's policy to leave out rejected readings. A second, wider policy would make them count there. The history function finds the site in the audit rows instead.
8. **Times.** `TIME_ZONE` is UTC, and S-04 asks for Eastern time. The form must convert explicitly and refuse the hour that doesn't exist in spring. For the repeated hour in fall it must ask which one.
9. **`envdb_readonly` has SELECT on the whole table,** so it would see new columns. It should see only what Public sees, so it gets named columns.

## Design
### Migration 0032 (next free number; checked against `origin` when it's written)
- **New columns on `core_observation`:** `correction_reason` (text, blank by default), `corrected_by`, `corrected_at`.
- **A trigger, `observation_stamp_correction`** (BEFORE INSERT OR UPDATE):
  - On INSERT, all three are empty.
  - When a signed-in person (`app_user_id()`) changes `value`, a reason is required: at least 10 characters after trimming, and different from the previous correction's. Otherwise: 23514, `envdb: a correction needs a new reason of at least 10 characters`. The database sets who and when.
  - On any other update all three keep their old values, so nobody can forge or clear them. An import's own change to a value needs no reason.
- **Imports leave corrected readings alone:** `corrected_at IS NULL` is added to the update policy and both qualifier policies, and to `owned_by_importer`. The loaders report a kept correction as they report a kept review. `default_start` looks only at readings the importer still owns.
- **Grants:** `envdb_web` may update only `value`, `status`, `reject_reason` and `correction_reason`. `envdb_readonly` may read every column except the three new ones.
- **`staff_insert`:** a reading from the web must be provisional, entered by the person signed in, and have no import run or source record id.
- **`public.observation_history(bigint)` (its own migration, 0033):** SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`, EXECUTE for `envdb_web` only.
  - **Who:** Admins for any reading; Stewards only if its site is now in their towns. Anyone else gets no rows.
  - **What:** when, what happened, old and new value and status, the reasons, flags added or removed, the import run, and who. "Who" is the name in `core_account`, or "User #12" without one (a username is an email), or the import.
  - **New rights for the definer, and no others:** SELECT on the audit log limited by policy to the two readings tables; `core_site` (id, locality) and `core_account` (user, name). Nothing new on `core_observation`. It takes the site from the audit rows, which 0032's grants keep true for web changes. A test checks that `series_last_reported` still ignores rejected readings.
  - **No index for flags** (planned, tried and dropped). Under row-level security PostgreSQL can't search by `->>`, so an index on the reading's id in the JSON still read and filtered every flag entry. Without it: 3 ms for the 15,305 entries in `envdb`, 33 ms for ten times as many.
- Reversible, and checked by undoing and reapplying it in a throwaway database, as 0031 was.

### `core/admin_observations.py` (one import line in `core/admin.py`)
- **S-02 queue:** it opens on provisional readings that aren't from USGS (R1). Stewards list only readings in their towns (the database lets any signed-in role read provisional readings everywhere); Admins list all. Columns and filters follow the mockup, plus source. "Provenance" is "Import #12", "Manual · name" or "Submitted by name".
- **Validate and Reject (S-02, S-03)** each open a page that lists every reading, up to 200 at a time, and carries what it showed (value and status). On save, the readings are locked in id order and compared with that. If any has changed or can't be changed, nothing is saved, and the page says which. Validating clears an old rejection reason; the audit log keeps it.
- **Reject reasons:** a choice plus details of at least 10 characters, saved as "Instrument fault: …". The mockup names only "Instrument fault"; the others will be "Sampling or handling error", "Wrong site, time or unit", "Implausible value", "Duplicate" and "Other".
- **S-04 add:** monitoring sites only, and only the Steward's towns, in a plain list (54 sites on Fedora; the mockup's search box would also find wells and spills, and needs a script); readings from 2016 on; any measure with a plausible range; Eastern date and time, not in the future; the value checked against the range, with its unit; optional `<`, `>` and `e` flags (the rest are USGS's), but not `<` and `>` together. It is provisional, entered by you, from Manual entry. The same site, measure and time from Manual entry, unless that one was rejected, is refused as a duplicate.
- **S-05 change:** only the value can be corrected, with an empty box for the reason. Flags can't be changed; a reading with a wrong flag is rejected and entered again. The status stays the same (answer 6). The row is locked first, a form opened before another change is refused, and only `value` and `correction_reason` are written. Validate and Reject… open the pages above. A reading in another town is view-only, with S05-refused's explanation.
- **S-06 history:** `observation_history`, oldest first, instead of Django's log. Old values are struck through and new ones bold. Text is escaped.
- **URL filters:** only the list's own filters are allowed, as on the users list.

## Answers so far
- **6 (Nov 30):** a correction needs a reason and is safe from re-imports. It doesn't change the status, so a corrected validated reading stays public.
- **7 (Dec 1):** Stewards see the full history, with staff names but no emails, only for readings at sites in their towns.

- **R1 (Dec 1):** USGS provisional readings are left out of the queue by default, with a filter to show them. The Validate and Reject pages say USGS updates to them will stop. Until someone enters a reading, the queue on Fedora is empty.
- **R2 (Dec 1):** someone may validate a reading they entered. The confirmation page says so, and the audit log shows who entered it and who validated it.

## Tests
- **Database:** each rule above, allowed and refused, for Public, an Analyst, a Steward in and out of their towns, an Admin, an inactive Admin, the importer, readonly and the migrator. Every column the web role may no longer update. A correction without a reason, with a short one, with the old one, and with forged stamps.
- **Imports (USGS and WQP):** a corrected reading keeps its value and flags, whether it was provisional or validated; one nobody touched still updates; `default_start` ignores reviewed and corrected readings.
- **History:** who may see what, including after a site moves to another town; no email anywhere in the output; rejected readings still don't count as live.
- **Pages:** each role and each state in the mockups; a value changed by an import after the page was shown; one bad row in a batch saves nothing; 201 readings; both clock changes; wrong units of time (a UTC value must not be saved as typed); duplicates; pressure sites; escaping; a steady number of queries.
- **Existing tests** that insert or update readings as the web role in ways 0032 forbids are changed to act as the role that really does it, never by loosening 0032.
- Then break each rule on purpose, and look at every page at 1440 and 390 px (screenshots, not only measurements).

## Steps (one commit each)
1. 0032: corrections, grants and the insert rule, with the import rules, loaders and their tests. The undo and reapply check.
2. 0033: `observation_history` and its tests.
3. S-02 queue.
4. Validate and Reject (S-02, S-03).
5. S-04 add.
6. S-05 change, then S-06 history.
7. Browser checks, real-data timing, docs (D112 onward), PR.

## Decisions (D106–D119; D106–D111 were S-12)
| # | Decision |
|---|---|
| D112 | When a person changes a reading's value, the database requires a new reason of at least 10 characters and records who and when (0032). The status doesn't change, so a corrected validated reading is public at once. Imports never change a corrected reading or its flags, and reviewed or corrected readings no longer stretch the USGS import window |
| D113 | The web role may change only a reading's value, status, reject reason and correction reason. A reading it adds must be provisional, entered by the person signed in, with no import run or source record id. `envdb_readonly` doesn't see the correction columns (0032) |
| D114 | S-06 reads `public.observation_history` (0033): any reading for an Admin, readings at sites now in their towns for a Steward. It gives names and never emails. It finds the site in the audit log and adds no rights on readings, because the Live badge relies on the definer's one policy there. It has no flag index: row-level security stops PostgreSQL searching by `->>` |
| D115 | The review queue leaves out USGS provisional readings unless asked for (R1). `review_queue(request)` is the one definition, shared with the staff home pages |
| D116 | Validate and Reject always ask first. They save up to 200 readings, all or none, and only if each still has the value, time, status and flags the page showed, checked under a lock. They say when imports will stop updating a reading, and when you are validating one you entered yourself (R2) |
| D117 | S-04 takes Eastern times, refuses the hour skipped in spring and asks which when an hour repeats in fall. A lock on the site, measure and time stops the same form sent twice from adding two readings. S-05 corrects only the value; a reading with a wrong flag is rejected and entered again |

## Found while building
- **Reproduced before the fix:** after a Steward corrected 281 to 28.1, the next USGS import put 281 back, whether the reading was provisional or approved.
- **Sonnet's Phase 6 findings F1–F3** were reproduced in Chrome, fixed here and measured again: page numbers went from 1.00:1 to 6.44:1 (7.77:1 on hover, with a 3 px outline when reached by Tab) and the current page is 10.75:1; filter headings went from 20 to 28 px; both delete boxes now name their town; the role field no longer points at missing help text. `tests/security/test_staff_labels.py` checks the labels and descriptions on ten staff pages.

## Checked (Dec 1)
- **Tests:** the full suite passes (the count is in the PR).
- **Broken on purpose:** 153 breaks, all caught: 0032 19, 0033 17, queue 24, Validate and Reject 30, add 25, correct and history 34, labels 4. Each round began with the same tests passing unbroken. Some breaks were missed at first and led to better tests; the most serious would have let a reading a colleague had just rejected be published.
- **Migrations:** 0032 and 0033 were each undone and reapplied in a throwaway database, with no difference left. Both also ran on a copy of Fedora's `envdb`.
- **Speed** on that copy (15,612 readings, 39,809 audit rows), server time, worst of three, as an Admin, a county Steward and a town Steward: queue 64 ms, all readings 98 ms, the last page of them 176 ms, search 97 ms, one reading 27 ms, its history 19 ms.
- **Headless Chrome on a live server,** made-up data in a throwaway database, 1440 and 390 px: 13 staff readings pages and states. No sideways page scroll or script errors, apart from the missing favicon. Fixed after looking at screenshots: the note about USGS readings squeezed the queue's title, and the Reject page was 3 px too wide on a phone.
- **A Steward's journey** there, with the real forms (filled in and submitted by script): a value that is too high, then saved (10:20 AM Eastern stored as 14:20 UTC), validated, corrected (refused without a reason first), rejected (the same) and shown in the history.
- **Not checked:** overlapping saves with two real connections (tests imitate them on one); the readings pages without JavaScript; axe on them; using each whole form by keyboard alone; Firefox, Edge, Safari; a screen reader.
- **Known:** on a phone every staff list has its filters above the list, so it takes a long scroll to reach (already in `docs/staff-session-progress.md`). At 1440 px with long site names, the queue table scrolls sideways by about 40 px inside its box and can cut off the status badge.

## When this is merged
- Back up `envdb`, apply 0032 and 0033, then update the preview, in that order: the code needs the new columns.
- Update `docs/security.md`: the matrix (readings: columns, the insert rule, imports and corrections, readonly), section 3 (the new trigger and function), section 6 (the correction message) and section 12 (readings). Add D112–D117 to the project record, with Sonnet's newest decisions, and update the README.
- Sonnet: retest F1–F3, add the new URLs to `test_phase6.py`, and start S-01/S-11 with `review_queue(request)`.
