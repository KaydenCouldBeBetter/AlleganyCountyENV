# Brief for the Sonnet session (session 11)

You are one of two Claude sessions on this project. Read `docs/session-11-plan.md` first; its "Keeping apart" rules apply to everything here. Kayden decides. If something isn't settled by the docs or the code, ask Kayden rather than guessing.

## Setup (already done)
- Your folder is the worktree `AlleganyCountyENV-sonnet`, on `feature/data-sources`. Never switch branches or edit files in the other checkouts.
- `.env` is a local copy that sets `POSTGRES_TEST_DB=envdb_sonnet_test`. Never commit it or print its values. `.venv` is a link to the main checkout's, so don't install or upgrade packages.
- Check the setup before you change anything: `git status -sb`, then `.venv/bin/python manage.py test tests core`. All tests should pass.
- Dev server: `.venv/bin/python manage.py runserver 127.0.0.1:8001`. It reads the shared `envdb`: don't migrate it, import into it, or write test data to it.

## How to work
1. **Research, then plan.** Read the requirements, the screen's notes (`allegany-env-ui/docs/annotations.md`), its mockups (`allegany-env-ui/screens/`), related decisions (`allegany-env-ui/docs/project-record.md`), `docs/security.md`, and the nearest existing feature and its tests. Write `docs/session-11-<feature>.md`: what it does, the files, the access rules, the tests, and any questions. Ask Kayden the questions and wait for the answers before building what they affect.
2. **Build in small steps.** Write each test so that it fails without its change. Short, plain commit messages, with **no co-author line**. Stage files by name.
3. **Check.** Run all the tests. Break each important rule on purpose, make sure a test fails, and restore it. Check pages at 1440 and 390 px: no sideways scroll, no script errors, usable by keyboard and without JavaScript.
4. **Hand over.** Push your branch and open a PR into `main` saying what was checked and what wasn't, with no "generated with" line. Don't merge it: Opus reviews it and Kayden merges. Start the next feature on a new branch from up-to-date `main`.

Report only what you checked. **No migrations.** If a feature seems to need one, or a change in an Opus file, stop and tell Kayden.

## The database in brief
- Every page runs as `envdb_web` under row-level security, and `app_role()` decides the role. Never use `is_staff`, `is_superuser` or Django's permission rows (D42, D101).
- Public sees only validated readings. Text from imports is untrusted, so leave template escaping on and use `web/export.py`'s `cell()` for CSV.
- Page tests use `tests/pages/base.py`; staff page tests use `tests/security/staff_page.py`. Both run requests as `envdb_web` and roll back.

## 1. G-12 Data sources (`feature/data-sources`)
`/sources/`, `templates/pages/sources.html`, for everyone. It lists each source with what it provides, its terms, its exact attribution text and when it was last retrieved. Link it from the footer.
- Use `web.queries.sources_shown()`, so Manual entry appears only once it is used (D104).
- Public can't read import runs. `public.source_last_retrieved` (0025, D81) gives only the date of a source's latest successful run; see how the site pages use it. A source with no recorded run, which may include the Census boundaries, must not get an invented date.
- The mockup's rows are sample data. Air sources are left out (D78). Check what the mockup's "Planned" rows and its standards and OpenStreetMap rows should become, and ask Kayden if it isn't clear. "What we use" has no database column: plan where that text lives, and what a source without any shows.
- `envdb` may still hold leftover Alpha, Beta and Zulu sources; Opus is dealing with them. Don't filter them out in code.

**Also, as its own commit: the Trends caption.** The flow-class table on A-04 (`web/analyze.py` `FLOW_SHARES_SQL`, `web/analyze_views.py`, `templates/analyze/trends.html`) already leaves out days whose class is `no_baseline`. Say how many, and only when there are some: "3 days had no typical range yet and are not counted." ("1 day had … and is not counted."). Kayden chose this on Nov 30. Test none, one and several, and that the shares still add up to 100%.

## 2. S-07/S-08 Sites (`feature/staff-sites`, US-16)
In `core/admin_sites.py`: a site list, and forms to add and change a site, for Stewards (their towns) and Admins. There is no delete. New sites use the Manual entry source (`DataSource.MANUAL`).
- Subclass `RoleModelAdmin`. It shows database refusals as form errors (D105); override `refusal_message` where S-08 needs its own words (S08-refused).
- The database already sets the town from the location, refuses a point outside every town, limits Stewards to their towns and requires a citation with a water class. Forms help with these rules but never replace them.
- The map pin needs latitude and longitude fields as its non-drag alternative (WCAG 2.5.7), kept in sync. Leaflet is already in `static/vendor/`; load nothing new from a CDN.
- **Work out in your plan, and ask Kayden about anything unsettled:**
  - Which fields do the importers overwrite on a re-run (`core/importers/*_loader.py`)? Editing those on an imported site would be undone.
  - What happens to "town only" sites (`location_precision`, D67), whose point is only a stand-in?
  - Which site types may be added by hand? Wells, spills and cleanup sites have their own detail tables.
- **Test:** every role; a Steward adding in, outside and between their towns, including moving another town's site into their own; a point outside the county; a missing citation; an ID already used by that source.

## 3. A-05, then A-06 (`feature/compare-towns`, `feature/saved-comparisons`)
Follow `docs/session-10-analyst-plan.md`, sections 1 and 2 and steps 1–3. Kayden's answers are at the top of that file. Their tables and access rules exist (0009), so neither needs a migration. If that turns out to be wrong, stop.

## Later
S-01/S-11 wait for S-02 and S-18 to be merged. A-08 and the climate import come after that. Read `docs/session-11-plan.md` on an up-to-date `main` before starting each one.
