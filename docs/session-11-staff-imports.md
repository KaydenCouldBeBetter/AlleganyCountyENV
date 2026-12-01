# S-09 Run an import: plan (US-13)

**Branch:** `feature/staff-imports`, from `main` at `f2b7556` · **Session:** Opus · **Status:** merged Dec 1, 2026 (PR #32, `d547fc3`).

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
  - It may insert only three columns: importer, county and who asked (the person signed in). The database fills in the status and time, and only the worker can set the rest. That person must be an Admin, or a Steward whose `app_localities()` includes the county itself, which being assigned every town doesn't give.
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
  - Otherwise the run, if any, and the request are marked failed: "The import was stopped before it finished. Nothing was changed." That is true, because the data is one transaction, and PostgreSQL undoes it when the connection ends.
  - It never touches runs started by a command, which have no request and may still be going.
- **A lost connection:** PostgreSQL releases the lock when its connection ends, so the worker must stop rather than go on without it. It checks before claiming each request. If the connection was lost during an import, it exits with an error, and the next start cleans up.
- **Stopping:** Ctrl-C or SIGTERM while waiting stops it at once. During an import, the import rolls back, and the run and request are marked failed. If it had already saved its data, both are marked succeeded.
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

## Answers (Kayden, Dec 1)
- **I1:** the worker runs imports only when someone asks. In Phase 7, a system timer runs the existing commands daily.
- **I2:** 10 minutes after the last request for a source finishes, even if it failed. The form enforces it and says when to try again; the commands don't.

## Tests
- **Database:** who may ask, for which county, and in which state, for every role, including a Steward assigned every town but not the county; forged requester, status, time, run and error; every column the import role may and may not change; duplicates; that nobody deletes a request; and that the web role can no longer insert or update a run, even as an Admin.
- **Linking:** the run has the right `run_by` and request from the moment it starts, for all five importers, including when the import fails. Commands work as before.
- **Worker:** oldest first; success; a failed import that changes nothing, with the worker carrying on; an unknown error; a second worker refused; every recovery case; a command's run left alone; Ctrl-C; a lost connection; and no use of the web login.
- **Two real connections, in a throwaway database:** two workers; a worker killed with SIGKILL during an import, then restarted; and the same request sent twice at once.
- **Pages:** each role and state; a refused duplicate and the 10-minute wait, as form errors; escaped error text; labels (added to `test_staff_labels.py`); and a steady number of queries.
- **Existing tests** that write runs as the web role are changed to use the role that really does it, and now also check that the web role can't.
- Then break each rule on purpose, after the same tests pass unbroken. Look at each page at 1440 and 390 px. Run one real import on the live server **in a throwaway copy of `envdb`**, never in `envdb` itself.

## Steps (one commit each)
1. 0034 with its tests; undo and reapply.
2. The registry, `start_run(request=…)` and the five importers.
3. The worker and its recovery, with the real-connection checks.
4. The page, the request's page and S-10's button.
5. Browser checks, the import on a copy, docs (D118 and D119, then D140 onward, because D120–D139 are Sonnet's), PR.

## Decisions
| # | Decision |
|---|---|
| D118 | The web app saves an import request and never runs one. It may insert only the importer, the county and the person signed in. The database allows Admins, and Stewards assigned the county itself; being assigned every town isn't enough. Nobody can delete a request (0034). |
| D119 | The web role can no longer insert or update `core_importrun`, even for an Admin (0034). No page needed it, and the public "last retrieved" dates come from that table. |
| D140 | One worker at a time, using a PostgreSQL advisory lock that lasts as long as its connection. Every change to a request checks for the lock in the same transaction, because Django can reconnect without it. At startup, the worker settles any request left running. It never restarts one by itself, and never touches a run started by a command. |
| D141 | A run and its link to the request are saved in one transaction. The run decides the result: once its data is saved it has succeeded, whatever goes wrong afterwards. `mark_failed` now changes a run only while it's still "running" (see "Found and fixed"). |
| D142 | The same importer and county can't have two requests waiting or running; the database enforces it. The form also makes people wait 10 minutes after the last request ended. Both apply to each importer and county. Commands have neither limit, and the worker has no schedule. |
| D143 | The request page never reloads itself (WCAG 2.2.1, 3.2.5). These pages and the import runs list (S-10) show names, never emails. S-10 showed usernames, which are emails, and runs now record who asked. |
| D144 | The staff site has no theme button. The site is light only, so the button did nothing, and on a phone it covered the page title (F10). |

## Found and fixed
- **An import that had saved its data could be marked failed.** If Ctrl-C arrived just after the commit, `mark_failed` replaced "succeeded" with "failed", although the rows were saved. This also affected the commands. A test reproduced it before the fix.
- **Log out couldn't be tapped on a phone (already on `main`).** The staff header couldn't grow past 56 px, so at 320 and 390 px the page title covered its last row, which has Log out (and Change password, when shown). A click there reached the title. Now Log out is what a click reaches at 320, 390, 768 and 1440 px.
- **F9:** the buttons beside a page title now wrap, so a reading's page fits at 320 px. **F10:** see D144.
- **The worker's first line wasn't flushed,** so a service log wouldn't have shown it until the worker printed something else.

## Checked
- **Tests:** 1,429 pass. 121 deliberate breaks (19 in 0034, 14 in the run links, 32 in the worker and 56 in the pages) were each tried after the same tests passed unbroken. Four were missed at first; their tests were strengthened and now catch them. The browser fixes (D144, F9 and the header) had no deliberate breaks; F9 and the header were checked only in Chrome.
- **0034:** undone and reapplied in a throwaway database. The permissions, policies, constraints, indexes and columns of both import tables matched each time.
- **Real processes and logins, in a throwaway database, with made-up imports:**
  - The same request sent twice at once, 10 times: one was saved and one refused every time.
  - A second worker was refused and changed nothing. No request row was locked during the download.
  - After SIGKILL during an import, the next start marked it failed and ran the next request. None of the stopped import's data was saved.
  - SIGTERM and Ctrl-C during an import undid it and recorded it as failed. While waiting, both stopped the worker within 3 seconds.
  - With its connection cut during an import, the worker stopped with an explanation and didn't start the next request; the next start cleaned up. With it cut while waiting, the worker stopped with an explanation.
  - While waiting, it had no transaction open. In the restart check, it connected only with the import login.
- **Real imports, in a throwaway copy of `envdb`:** a county Steward used the page (through Django's test client) to ask for cleanup sites (nothing new) and USGS (32 readings added). The real command ran both, each in 3 s, and each run recorded the Steward. The form took 50 ms and the request pages 10 to 12 ms. In `envdb`, the latest migration and the number of runs, readings, sites, audit entries and users were the same before and after.
- **Headless Chrome on a live server, with made-up data:**
  - The form, finished, failed, running, refused and import runs pages at 1440, 390 and 320 px: none scrolls sideways. I looked at five phone screenshots and three at 1440 px (the form with an error, a finished request and the import runs list; the last two before the final style fixes).
  - At 1440 px, using the real form: nothing chosen, already running, too soon, asked, Check again, and Try again.
  - After the screenshots, the Status column moved to second place in "Latest requests". I didn't look at it again.
  - Loaded without JavaScript, Tab reached both fields and both buttons in order.

## Not checked
- Submitting the form with the keyboard alone, or without JavaScript.
- axe, contrast and target sizes on these pages, a screen reader, and other browsers. Sonnet is asked to check these pages in Phase 6, once this is merged.
- Water Quality Portal, wells and spills through the worker with real data. The tests check that each one starts its own importer, linked to its request.
- The worker running for days, or as a service.

## Running the worker
- `python manage.py run_import_requests` runs until it's stopped. Add `--once` to run only what's waiting, then stop.
- Without a worker, requests stay waiting; after 2 minutes, their page says it may not be running.
- **Deployment (Phase 7):** run it as a service that restarts if it stops, and give each process only its own database login. Today one `.env` holds every login, so the web process can read the import password (see "Accepted limits").

## After the merge (Dec 1)
- **`main` (`d547fc3`, with #28 to #32):** all 1,450 tests pass, and no migrations are missing.
- **Fedora's `envdb`:**
  - It was backed up and the backup read to the end. All 39 tables compared below are in it.
  - 0034 was applied. No row changed in those tables: every one in `public` and `audit` except PostGIS's `spatial_ref_sys` and three of Django's own. Those three gained only what a new table adds: 1 row in the migration list (69 to 70), 1 content type (38 to 39) and 4 permissions (152 to 156). I compared only their row counts.
  - Its owners, permissions, policies, constraints, indexes, triggers and functions match `envdb_test` (880 entries). Before comparing, I sorted both lists and treated two ways PostgreSQL writes the same `ARRAY[...]` cast as equal.
  - No worker or staff import has been run there.
- **The preview (port 8000)** was moved to `d547fc3` after that. Signed out, the home page and Towns load, and `/staff/imports/run/` goes to sign-in. I didn't sign in.
- **The Mac's `envdb` still needs 0034** and any earlier migrations it doesn't have.
- **Sonnet's next branch:** retest F9, F10 and Log out on phones, run the Phase 6 checks for these pages, and add a link to S-09 on the staff home page's import card.
