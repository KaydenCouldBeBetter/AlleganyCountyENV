# S-09 Run an import: plan (US-13)

**Branch:** `feature/staff-imports`, from `main` at `f2b7556` · **Session:** Opus · **Status:** planned Dec 1, 2026; I1 and I2 open, nothing built.

An Admin, or a Steward assigned the whole county, asks for an import in the staff site. The web app only saves the request. A separate worker, signed in as `envdb_import`, runs it, and the page shows the result (Kayden's answers 8 and 9).

## What is there now
- **Five importers** (USGS, Water Quality Portal, DEC wells, cleanup sites and spills), each run by a command. Each covers a whole county, is safe to re-run, and keeps its data changes in one transaction. `execute_run` marks a run failed when an error stops it. The eight runs on Fedora took from 0.5 s to 98 s.
- **S-10** lists the runs. Row-level security shows a Steward their own runs and those for their localities, so only a Steward assigned the county sees county runs.
- **`core_importrun.run_by`** exists, but nothing sets it.

## Problems to solve
1. **The web role can write import history.** 0009 lets staff insert and update `core_importrun`. No page needs that. A bug there could add or change a "succeeded" run, and so the public "last retrieved" date.
2. **A killed worker leaves its run "Running" forever.** `execute_run` handles errors, not a kill or a power cut.
3. **After a crash, a request and its run must already be linked,** or nothing can tell which run belonged to which request.
4. **Two workers, or the same request sent twice,** must not run the same import twice.
5. **A request can wait with no worker running,** and the page has to say so.
6. **The import login must stay out of web requests** (answer 9; `docs/security.md`).

## Design
### Migration 0034 (next free number; checked against `origin` when it's written)
- **`core_importrequest`:** importer (one of the five codes, by CHECK), county, requested by and when, status (waiting, running, succeeded, failed), when it started and finished, its import run, and an error message. CHECKs keep the times and status consistent.
- **One at a time:** a partial unique index on importer and county while a request is waiting or running, so the second of two identical requests is refused.
- **Web role:**
  - It may insert a waiting request, as the person signed in, for a county. That person must be an Admin, or a Steward whose `app_localities()` includes the county itself, which being assigned every town doesn't give. The database sets the time.
  - It reads all requests for an Admin, and a Steward's own and their county's. It never updates or deletes one.
- **`envdb_import`:** reads requests and updates only the status, times, run and error. It can't insert a request, or change who asked or what for.
- **Web role and `core_importrun`:** INSERT and UPDATE are revoked and their two policies dropped. It still reads runs as before.
- Nothing for `envdb_readonly`. Not audited: like the export log, the table is itself the record, and nobody can delete a row. Import runs stay audited.
- Reversible, and checked by undoing and reapplying it, as before.

### Importers
- **`core/importers/registry.py`:** the five codes, with their labels, source, function and client, used by the form and the worker. A test keeps it in step with the CHECK.
- **`start_run(…, request=None)`:** in the same transaction as the new run, sets `run_by` to whoever asked and links the run to the request. Each import function passes `request` on; commands pass nothing and work as before.

### The worker: `manage.py run_import_requests [--once]`
- **Login:** the `import` alias only. It doesn't use the web login, and a test checks that.
- **One worker:** it holds a session-level advisory lock while it runs. A second one stops with a message.
- **Claiming:** the oldest waiting request, with `FOR UPDATE SKIP LOCKED`, marked running and committed **before** the import, so no row stays locked while it downloads.
- **After each import:** marks the request succeeded or failed. An error is recorded, and the worker goes on to the next request.
- **When it starts, with the lock held:** any request still marked running was left by a worker that stopped.
  - If its run has finished, the request takes the run's result: the data was already saved or rolled back.
  - Otherwise the run, if any, and the request are marked failed: "The import worker stopped before this finished. Nothing was changed." That is true, because the data is one transaction, and PostgreSQL undoes it when the connection ends.
  - It never touches runs started by a command, which have no request and may still be going.
- **A lost connection:** PostgreSQL releases the lock when its connection ends, so the worker must stop rather than go on without it. It checks before claiming each request. If the connection was lost during an import, it exits with an error, and the next start cleans up.
- **Stopping:** Ctrl-C or SIGTERM while waiting stops it at once. During an import, the import rolls back, and the run and request are marked failed.
- **Between requests** it looks every 5 seconds, with no transaction open.

### The page: `/staff/imports/run/` (`core/admin_imports.py`)
- **Form:** source and county (the only one, if there is one), with each source's last successful run. It doesn't have the mockup's "From" date, because each importer chooses its own window, or its choice of towns (answer 8). Anyone else gets a 403, and a town Steward's page says why.
- **After asking,** it goes to the request's page: waiting, running, succeeded or failed, with the run's counts in plain words, what each count means for that source, and a link to the run. A "Check again" link reloads it. It doesn't reload itself, which can interrupt a screen reader (WCAG 2.2.1, 3.2.5).
- **Waiting for over 2 minutes** with nothing running: "The import worker may not be running. Ask an Admin to start it."
- **S-10** gets a "Run an import" button for those who may, and shows who asked.
- **Wording:** the mockup says new readings are "saved as provisional". That isn't always true (USGS-approved and WQP readings arrive validated), so the page doesn't say it.

## Accepted limits
- **If someone loses their role after asking,** a request still waiting is still run. It only refreshes public data, can be re-run safely, and records who asked.
- **In development the web process can read the import password,** because one `.env` holds every login. Web requests never use it. Giving each process only its own login is part of deployment, and the deployment notes must say so.

## Questions
| # | Question | Recommended |
|---|---|---|
| I1 | Should the worker also run imports on a schedule? | No. In Phase 7, a system timer runs the existing commands, which need no worker |
| I2 | How soon may the same source be asked for again? | 10 minutes after its last request finished, so one impatient person can't keep hitting a public service. The form enforces it; the commands don't |

## Tests
- **Database:** who may ask, for which county, and in which state, for every role, including a Steward assigned every town but not the county; forged requester, status, time, run and error; every column the import role may and may not change; duplicates; that nobody deletes a request; and that the web role can no longer insert or update a run, even as an Admin.
- **Linking:** the run has the right `run_by` and request from the moment it starts, for all five importers, including when the import fails. Commands work as before.
- **Worker:** oldest first; success; a failed import that changes nothing, with the worker carrying on; an unknown error; a second worker refused; every recovery case; a command's run left alone; Ctrl-C; a lost connection; and no use of the web login.
- **Two real connections, in a throwaway database:** two workers; a worker killed with SIGKILL during an import, then restarted; and the same request sent twice at once.
- **Pages:** each role and state; a refused duplicate and the 10-minute wait (if chosen), as form errors; escaped error text; labels (added to `test_staff_labels.py`); and a steady number of queries.
- **Existing tests** that write runs as the web role are changed to use the role that really does it, and now also check that the web role can't.
- Then break each rule on purpose, after the same tests pass unbroken. Look at each page at 1440 and 390 px. Run one real import on the live server **in a throwaway copy of `envdb`**, never in `envdb` itself.

## Steps (one commit each)
1. 0034 with its tests; undo and reapply.
2. The registry, `start_run(request=…)` and the five importers.
3. The worker and its recovery, with the real-connection checks.
4. The page, the request's page and S-10's button.
5. Browser checks, the import on a copy, docs (D118 and D119, then D140 onward, because D120–D139 are Sonnet's), PR.
