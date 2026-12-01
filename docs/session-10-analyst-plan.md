# Session 10 plan: the remaining Analyst screens (A-05, A-06, A-08, A-09, A-10)

**Branch:** `feature/analyst-more`, stacked on `feature/analyst` (session 9, not yet merged: merge it first) · **Written:** Nov 30, 2026 (Mac) · **Status:** plan; questions answered Nov 30, steps not started.

> **Updated Nov 30 (session 11, `docs/session-11-plan.md`).** Session 9 and the staff screens are merged, and `feature/analyst-more` was merged as this plan only. Must staff screens now come first. Sonnet builds A-05, A-06 and A-08; Opus builds A-09 and A-10. Migration **0030 is now the Manual entry source**, so the two migrations below are named, not numbered: each takes the next free number when it is written. Decisions use session 11's ranges. Step 9 is replaced by the readings admin of S-02 to S-06, and the notes on branches below are history.

Goal (US-06, US-12, US-24, US-25, UC-2): the rest of the Analyst section.
- **A-05 Compare towns:** 2 to 5 towns side by side, as a table and a bar chart, raw counts or per km².
- **A-06 Saved comparisons:** save a comparison, then name, reopen, rename or delete it; only you see yours.
- **A-08 Watchlist:** follow towns and monitoring sites.
- **A-09 Notifications:** the database raises an in-app alert when a newly validated reading at a followed place exceeds its standard, shown under a bell in the header and on a notifications page.
- **A-10 Submit a reading:** field measurements, saved as provisional for a Steward to review.

Answers from Kayden, Nov 30:
- **Scope:** all five screens.
- **Alerts:** single readings only. A reading that becomes validated and certainly exceeds a per-reading standard raises one alert per follower; daily means don't.
- **A-05 measures:** oil and gas wells, spills, cleanup sites, monitoring sites, and exceedances in the period. Each can be shown as raw counts or per km².
- **Following a town with no monitoring site** is allowed (5 of the 29 towns have none). The watchlist says it can't alert and links the nearest site, so the user can follow that instead.
- **A-10's "How you measured it":** goes in a new `core_observation.field_note` column.
- **Who may submit (A-10):** any signed-in Analyst, Steward or Admin, at any monitoring site. The reading is always provisional, `entered_by` is the submitter, and the source is "Field submissions".
- **Notification kinds:** exceedances only. The mockup's "new readings" and "export finished" notices are left out.
- **Commits:** as in session 9. Claude commits each step on the branch, with short plain messages and no Co-Authored-By line, and pushes nothing.

## 0. Where things stand (`feature/analyst` at `5241fd5`)
- **Already built:** Analyze (A-01 to A-04, A-07), the shared Spotlight pick mode (`includes/spotlight_pick.html`), the export machinery (`web/export.py`, `EXPORTS`), and the town table's sort and public CSV (merged from `test/qwen-p02-sort`).
- **Tables exist since 0009, with owner-only row-level security:**

  | Table | What the web role may do |
  |---|---|
  | `core_savedcomparison` + `core_savedcomparisonlocality` | everything, on your own rows only |
  | `core_watch` | everything, on your own rows only (exactly one of town or site) |
  | `core_notification` | read, mark read (`read_at` only) and delete your own; **no INSERT**, so a trigger must create them |
  | `core_exportlog` | `tool` already allows `compare` |

- **What's missing:**
  - a `notify_exceedance` trigger (`docs/analysis.md` section 5);
  - any way for an Analyst to insert a reading (`staff_insert` allows Stewards and Admins only, 0009);
  - a note column on readings;
  - a "Field submissions" data source.
- **How readings arrive:** an import may insert readings already validated (USGS "Approved", D54/D55), and adds their `<` and `>` flags in a later statement of the same transaction (`usgs_loader`). A Steward validates others later (S-02/S-05). The alert must see the flags, so it is decided at commit (section 3).
- **Real data on the Mac:**
  - 29 towns, all with a land area;
  - 5 towns without a monitoring site;
  - 18 exceedances county-wide (A-05's "Exceedances" column will be mostly zeros, which is the honest answer).
- **Another session** (Sonnet, `feature/staff-screens` off `feature/analyst`) is adding staff admin classes at the end of `core/admin.py` (S-16, S-17, import runs, reference data, standards). It isn't building an `ObservationAdmin` (S-02 to S-06 are out of its scope). This session's only change there is step 9.

## 1. Pages
### A-05 Compare towns (`/analyze/compare/`, `analyze/compare.html`)
- **The tab and the hub card:** Compare towns joins the tabs (D94's list) and gets a hub card showing "N saved comparisons".
- **Filters (GET):**
  - **Towns:** 2 to 5, with the pick mode used on A-02. Fewer than 2 gives A05-few: "Pick at least 2 towns to compare. You have 1." and nothing is compared.
  - **Measure:** oil and gas wells, spills, cleanup sites, monitoring sites, or exceedances.
  - **Period:** used for exceedances only; the form says so, and hides it for the other measures with CSS `:has`.
  - **Basis:** raw counts or per km².
  - **Include provisional data:** affects exceedances only.
- **Results:**
  - a bar chart (Chart.js core: its bar controller), the towns in the order picked (annotation), with Chart/Table buttons as on A-04;
  - the table, always in the page: town; the measure as a count; per km²; monitoring sites; exceedances in the period. A County row follows for comparison (`town_pressure_density` already has it);
  - the footnote "Per km² divides by each town's land area, so large and small towns compare fairly", with the sources.
- **Counts:**
  - **pressures and monitoring sites:** `analysis.town_pressure_density` and the site table (sites known only to their town count for it, D67);
  - **exceedances:** `exceedance_summary` per town (step 4 of session 9), so a town's number matches A-02 for the same filters.
- **Actions:** **Save comparison** opens the A-06 dialog. **Export CSV** uses the A-07 dialog with tool `compare`.

### A-06 Saved comparisons (`/saved/`, `analyze/saved_list.html`, dialog `analyze/_save_dialog.html`)
- **Save:** a `<dialog>` holding a POST form with the name (required, up to 120 characters, unique per user: `saved_comparison_name_uniq`) and the filters as hidden fields. On success it redirects to `/saved/` with "Saved “…”" (A06-list). A duplicate name is a form error, not a 500. Without JavaScript, the Save link goes to a page with the same form.
- **The list:** name and towns; measure and period; date saved; **Open** (the A-05 URL rebuilt from the row), **Rename** (a small form) and **Delete** (a confirmation dialog, or a confirmation page without JavaScript; "it can't be undone"). Empty state: A06-empty. "Only you can see these" is true by row-level security, and a test checks it with two users.
- **Where it lives:** under My account (breadcrumb Home › My account › Saved comparisons), and in the account menu.
- **Saved fields:** `measure` (one of the A-05 codes), `basis`, `period_start`/`period_end` (exceedances only), and the towns in order. The model has no order column, so the order picked is the order of the `SavedComparisonLocality` ids.

### A-08 Watchlist (`/watchlist/`, `alerts/watchlist.html`)
- **Follow:** a town or a monitoring site, with one picker holding both, grouped Towns / Monitoring sites, as a POST.
- **Each row:**
  - what is followed (town, with its site count; or site, with its type and code);
  - its latest status ("1 exceeds", "Meets standards", "Normal flow", "No site"), with the same wording as P-06's nearest sites (`status_phrase`);
  - the last alert (date and measure), or "No alerts yet";
  - **Unfollow** (POST).
- **A town without a monitoring site** says "No monitoring site, so no alerts", and links its nearest site with a Follow button (Kayden's answer).
- **Footnote (from the mockup):** "Alerts are in-app only (the bell). The database creates an alert when a new validated reading at a followed place exceeds its standard."
- **Following from elsewhere:** a **Follow this site** / **Following** button on the site page (P-04/P-05; it closes the open item "Follow this site"), and **Follow this town** on the town page (P-03), for Analysts and above.

### A-09 Notifications (`/notifications/`, `alerts/notifications.html`, the header bell)
- **The bell:** in the header for Analysts and above. It shows the unread count, or none, labelled "Notifications, none unread". It opens a `<details>` disclosure (works without JavaScript), and Escape closes it with focus returning to the bell, as the account menu does. The dropdown lists the 5 newest, with "See all".
- **The page:**
  - each alert: "Chloride exceeds the standard at Dyke Creek near Wellsville", "268 mg/L on 2026-09-18 (max 250 mg/L)", and when it was raised;
  - unread rows are tinted and bold, with visually hidden "Unread:" text;
  - opening one marks it read and goes to the site page;
  - **Mark all as read** (POST);
  - empty state A09-none.
- **Who sees what:** only your own alerts, by row-level security (0009). A reading that is later rejected is no longer readable, so its alert disappears. It isn't deleted; a test pins this behaviour.

### A-10 Submit a reading (`/submit/`, `observations/submit.html`)
- **Form fields:**
  - monitoring site (single pick);
  - measure, from those with a plausible range: all of them;
  - date and time sampled (Eastern);
  - value, with "Plausible range 0–20 mg/L" from the parameter;
  - "How you measured it" (optional, up to 500 characters).
- **Checks before the database** (A10-error):
  - the value must be within the plausible range (as the `observation_check_range` trigger does; the trigger stays the backstop);
  - the date can't be in the future;
  - the site and measure must exist.
- **On save:** a provisional reading with `entered_by` = you, source "Field submissions", and no import run. Then the confirmation (A10-done): "Saved as provisional. A data steward checks it before it can appear on public pages." It links to the site page, where the submitter, as an Analyst, can see it with provisional data switched on.
- **The banner from the mockup:** "Readings you submit are saved as provisional… Your name is recorded with it."

## 2. Data and queries
- **`web/analyze.py`:** `compare_counts(towns, measure, start, end)` returns per-town counts, per km² and the county row. `town_status_phrase(town)` and the site status phrase serve the watchlist.
- **`web/alerts.py` (new):**
  - follow and unfollow, through the ORM as the user, so row-level security decides;
  - the unread count for the bell, one indexed query (`notification_unread_idx`), run only for Analysts and above, in a context processor;
  - notifications with their reading, site, measure and standard (one query).
- **`web/submit.py` (new):** the A-10 form (a Django `Form`), and a save that runs as the user.

## 3. Database (two migrations; each takes the next free number)
- **The alerts migration (`notify_exceedance`):**
  - **The trigger:** a **deferred constraint trigger** (`CREATE CONSTRAINT TRIGGER … AFTER INSERT OR UPDATE OF status ON core_observation DEFERRABLE INITIALLY DEFERRED FOR EACH ROW`). It runs at commit, so an import's flags, inserted after the reading, are already there.
  - **The function:**
    - SECURITY DEFINER, owner `envdb_definer`, pinned `search_path`; EXECUTE for nobody (only the trigger calls it).
    - It reads the reading's current status, and does nothing unless the reading is validated now and wasn't before. On INSERT that means it is validated. On UPDATE it means the status changed to validated.
    - It works out whether a per-reading standard was certainly exceeded, by the same rule as `obs_vs_standard`: class standard, else all-classes (D49); in force on the local date; flags `<`/`>` as in D76.
    - Then it inserts one `core_notification` per follower of the site, or of the site's town. Duplicates are ignored (`notification_user_observation_uniq`).
  - **The definer's grants:** the narrowest set, with policies limited to what the function reads (observations, qualifiers, sites, standards, watches) and INSERT on `core_notification`.
  - **Tests** (`tests/security/test_notify_exceedance.py`):
    - an import's validated reading with its `<` flag added in the same transaction does not alert;
    - a Steward validating an exceeding reading alerts the followers of the site and of its town, once each;
    - nobody else is alerted;
    - a provisional reading doesn't alert;
    - re-validating doesn't alert twice;
    - the web role still can't insert notifications.
- **The field submissions migration:**
  - **The column:** `core_observation.field_note` (text, up to 500 characters, blank by default), audited like every column.
  - **The source:** a data source "Field submissions", with attribution "Field readings submitted by registered users; provisional until a data steward reviews them."
  - **The policy:** `submit_insert ON core_observation FOR INSERT TO envdb_web WITH CHECK` allows exactly this: role Analyst or above, status provisional, `entered_by_id` = `app_user_id()`, the "Field submissions" source, no import run, no source record id.
  - **Tests:** Public refused (42501); a validated status refused; someone else's `entered_by` refused; another source refused; an Analyst's provisional submission accepted; the plausible-range trigger still refuses 91 mg/L of dissolved oxygen (23514).

## 4. Decisions to record (numbers from session 11's ranges)
A-05 measures and counts; A-06 order and the duplicate-name rule; following and the no-site note; the alert rule and why it is deferred; the bell; field submissions (policy, source and note).

## 5. Out of scope
- RSS per town (US-25, Could).
- Email alerts (Won't).
- Daily-mean alerts (Kayden: single readings only).
- Other kinds of notification.
- The Steward's review screens (S-02/S-03), which the other session or a later one covers. Submissions appear in the staff site's observation list until then.

## 6. Build steps (one per commit; each tested and broken on purpose; pages checked in headless Chrome at 1440 and 390 px)
0. This plan.
1. **A-05 queries:** `compare_counts`. Tests: per km² from land area; exceedances equal A-02's totals for the same town and period; the County row.
2. **A-05 page:** the tab and hub card, the form (the 2-to-5 rule), table, bar chart, and export (tool `compare`).
3. **A-06:** the save dialog and page, the list, open, rename, delete with confirmation. Tests: owner-only with two users; a duplicate name; the order kept; reopening gives the same URL.
4. **The alerts migration** and its security tests.
5. **A-08 watchlist:** follow and unfollow, the statuses, the no-site note, Follow buttons on the site and town pages.
6. **A-09:** the bell, the dropdown and the page; mark read on open; mark all as read.
7. **The field submissions migration:** the column, source and policy, with security tests.
8. **A-10 page:** the form, its checks, the confirmation.
9. **Staff view of field notes:** `field_note` shown read-only on an `ObservationAdmin` appended at the **end** of `core/admin.py`, subclassing `core.staff_access.RoleModelAdmin` (view/add/change/delete role tuples), as the other session asked (Nov 30). That base class is on its branch `feature/staff-screens`, so this step waits until that branch is merged; until then it is left out and listed as open. Staff page tests can reuse `tests/security/staff_page.py` (`StaffPageCase`).
10. **Checks:** an Analyst's journey (follow a site; a Steward validates an exceeding reading; the bell shows it; save and reopen a comparison; submit a reading); headless Chrome; real-data timing.
11. **Docs:** `docs/session-10-progress.md`, the decisions, `docs/analysis.md`, `docs/security.md`, Methods (comparisons, alerts, field submissions), README.

## 7. Checks Kayden runs at the end
- `manage.py migrate --database=migrator` (both migrations) · `manage.py test tests core`.
- As an Analyst: compare 4 towns, save the comparison, reopen it, export it; follow a site; submit a reading.
- As a Steward or Admin: validate an exceeding reading at that site in the staff site, then see the bell as the Analyst.

## 8. Risks
- **The deferred trigger runs at commit for every validated reading.** A USGS import of thousands of approved daily values pays one indexed lookup each. Most sites have no followers, so the function checks for a follower first and returns at once. This is timed on a full re-import in step 10.
- **The alert rule restates `obs_vs_standard`'s per-reading rule in PL/pgSQL.** A test runs both on the same readings and compares them, so they can't drift apart.
- **Field submissions widen who can write readings.** The policy is exact and tested both ways; the plausible-range trigger and the audit log still apply; and nothing submitted is public until a Steward validates it.
- **Two sessions on stacked branches:** `feature/analyst` must be merged first. This branch and the other session's both start from it, and touch different files except `core/admin.py` (step 9, announced).
