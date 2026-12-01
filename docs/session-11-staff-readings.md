# S-02 to S-06 Readings: plan (US-14, US-15, US-17)

**Branch:** `feature/staff-readings`, from `main` at `cc49b5d` · **Session:** Opus · **Status:** planned and answered Dec 1, 2026; being built.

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
- **S-04 add:** monitoring sites only, and only the Steward's towns; any measure with a plausible range; Eastern date and time, not in the future; the value checked against the range, with its unit; optional `<`, `>` and `e` flags (the rest are USGS's), but not `<` and `>` together. It is provisional, entered by you, from Manual entry. The same site, measure and time from Manual entry, unless that one was rejected, is refused as a duplicate.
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
