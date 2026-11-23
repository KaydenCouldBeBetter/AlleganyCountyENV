# Session 5 progress: analysis layer (Mac) and USGS importer (Fedora)

**Status (Nov 23, 2026):** both halves of session 5 are merged on `main`; `manage.py test tests core` passes (234 tests, run in `envdb_test`). The analysis layer (Part 1) was built on the Mac, the USGS importer (Part 2) on Fedora, in parallel; merging them renumbered the importer's migrations and decisions (see "Merging the two"). Fedora's `envdb` holds 14,722 USGS daily values at 4 sites. **Not built yet:** WQP and DEC importers, pages, accounts, `notify_exceedance`.

## Part 1: analysis layer (built on the Mac)
**Status (Nov 23, 2026):** `manage.py test tests core` passes (156 tests, run in `envdb_test`; 43 new). Built on branch `analysis-functions` from GitHub `main` (Fedora's Nov 4 work), on the Mac. Six deliberate breaks of the SQL (provisional toggle ignored, rejected readings used, class override removed, 13-day flow window, UTC days, a view without `security_invoker`) were each caught by the tests, and migration 0011 reverses cleanly. Every analysis runs in under 0.3 s on 10 years of synthetic data (`docs/analysis.md` section 6). **Not built yet:** pages, `notify_exceedance`, the composite index. The USGS importer (Part 2) was merged afterwards.

### What was built
- **Migration `0011_analysis`** (`core/sql/0011_analysis.sql` + `_reverse.sql`), all in the `analysis` schema, owned by `envdb_owner`, every view `security_invoker`, no SECURITY DEFINER:
  - `usable_observation`: the only place observations are read. It drops rejected readings for everyone, and drops provisional readings unless `app.include_provisional = 'on'`.
  - `obs_vs_standard` and `exceedance`: each reading, daily mean or annual mean (by `compare_statistic`) against the standard in force for the site's water class, with difference and ratio (US-08).
  - `town_pressure_density`: pressure counts and per km² by town and county, zeros included.
  - `pressures_near`, `pressures_near_town`, `nearest_monitoring_sites`, `nearest_monitoring_site`: geography distances, radius 0.5–25 km (US-09, US-02).
  - `monthly_summary`, `annual_summary`, `trend`: two-period means, % change, `regr_slope` per decade (US-07).
  - `flow_baseline` and `flow_condition`: p10/p50/p90 by day of year (±7 days, wraps at New Year, Feb 29 folded into Feb 28), validated only, and each day classed lower than usual / normal / higher than usual.
  - `town_latest_status`: latest reading per site and measure, judged against standards or the flow band (P-03, P-06).
- **`envdb_readonly`** now has Public-level access through its own policies (`readonly_read`, `readonly_validated`).
- **`config/settings.py`:** the web connection sets `-c jit=off` (D53).
- **Tests:** `tests/analysis/` (standards, proximity, trends and baseline, catalog) and `tests/security/test_readonly.py`. Fixtures stay in the made-up county 99001.
- **Timing script:** `db/tests/analysis-timing.sql` (test database only; rolls back).
- **Docs:** `docs/analysis.md` (catalog, rules, hand-run SQL, performance); `docs/security.md` matrix gains an `envdb_readonly` column.

### Decisions
- **D49:** a class-specific standard replaces the all-classes one for the same parameter, comparator and averaging period. Annual means use the standard in force on the year's last reading.
- **D50:** `envdb_readonly` sees exactly what Public sees, fixed in its own policies (any session can set `app.user_id`, so `app_role()` would let it impersonate an Admin).
- **D51:** `flow_baseline` is a plain view, not materialized (a materialized view refreshes as its owner, who sees nothing, D41). About 45 ms per gage.
- **D52:** the provisional toggle (D46) is the transaction-local setting `app.include_provisional`. Unset means validated only, so Analyst-off, Public and hand-run SQL agree.
- **D53:** JIT off on the web connection. RLS inflates plan costs past `jit_above_cost`, and compilation cost 0.7–0.9 s per analysis query.

### For later sessions
- **Merged with the Mac work** (branch `staff-audit-log`, on top of this branch): the `/staff/` restyle and the Admin audit log page. Their migration was renumbered from `0010_audit_user_index` to `0012_audit_user_index` (after `0011_analysis`); 172 tests pass. Only a database that ran the old Mac `0010_audit_user_index` needs a one-time fix before `migrate`, or `0012` fails with "already exists". **Done on the Mac's `envdb` on Nov 23**; Fedora's `envdb` never had the old migration. If another such database turns up, this does nothing unless the stale record is there (so it never drops the index `0012` created), then migrate as usual:
  ```
  docker compose exec -T db psql -U postgres -d envdb -c "DO \$\$ BEGIN IF EXISTS (SELECT 1 FROM django_migrations WHERE app = 'core' AND name = '0010_audit_user_index') THEN DROP INDEX audit.audit_log_user_idx; DELETE FROM django_migrations WHERE app = 'core' AND name = '0010_audit_user_index'; END IF; END \$\$;"
  .venv/bin/python manage.py migrate --database=migrator
  ```
- **Pages:** call functions with typed arguments (`%s::numeric` for the radius, `%s::text[]` for types). Set `app.include_provisional` only for signed-in users with `?provisional=1`. Translate SQLSTATE 22023 (`envdb: the radius…`, `envdb: average by…`, `envdb: each period…`) into form errors.
- **A-02 "readings checked"** counts distinct readings, not reading-standard pairs (query in `docs/analysis.md`).
- `flow_baseline` covers `streamflow` only. Groundwater level and climate percentiles would reuse the pattern.
- `notify_exceedance` (US-25) can reuse the standard-matching rule but must insert through a definer-owned function.
- Mac dev setup (Homebrew GDAL/GEOS paths, arm64 PostGIS image) comes with `staff-audit-log`; `analysis-functions` alone needs a local settings override on the Mac.


## Part 2: USGS importer (built on Fedora)
**Status (Nov 23, 2026):** `manage.py test tests core` passes (175 tests, run in `envdb_test`). The working database `envdb` holds **14,722 USGS daily values at 4 sites** (14,567 validated, 155 provisional), loaded by import run #2; a routine re-run (#3) found nothing new. Plan and research: `docs/session-5-usgs-importer-plan.md`. **Not built yet:** the other importers (WQP, DEC wells), the analysis views, any page.

### What was built
- **`manage.py import_usgs <county FIPS> [--start] [--end] [--site USGS-ID …] [--dry-run] [--database import]`** (US-13, UC-3):
  - Finds the county's **live daily-mean series** by FIPS code at the USGS Water Data API v1 (`combined-metadata`, D20), then fetches each series' values by its exact `time_series_id`.
  - Writes through the `import` database alias (role `envdb_import`); the `ImportRun` is committed first, all data in one transaction, so a failed run changes nothing and is recorded as `failed` (D61).
  - `--dry-run` does everything inside a transaction that is rolled back, including the run record.
- **Code:** `core/importers/usgs.py` (HTTP client and parsing, no database), `core/importers/usgs_loader.py` (writes), `core/importers/runs.py` (run lifecycle, shared by later importers), `core/management/commands/import_usgs.py`.
- **Migration `0013_seed_usgs_reference`:** unit `ft`; parameters `groundwater_depth` (−100 to 1,000 ft) and `gage_height` (−10 to 50 ft); qualifiers `P`, `A`, `e`, `Ice`, `R`, `>`, `<`, `Eqp`.
- **Migration `0014_import_policies`** (SQL + reverse): `envdb_import` may insert `provisional` or `validated` observations (always with its run, never `rejected`), may update only rows that are still its own, and may add and remove qualifier flags on those rows (new DELETE grant). `docs/security.md` updated.
- **Optional `USGS_API_KEY`** in `.env` (header `X-Api-Key` only); without it USGS rate-limits by IP.

### What is in `envdb`
| Site | Town | Parameter | Values (2016-01-01 to Nov 22, 2026) |
|---|---|---|---|
| USGS-04221000 Genesee River at Wellsville | Wellsville | streamflow (ft³/s) | 3,979 |
| USGS-421512077472801 Ag-261 at Alfred | Alfred | groundwater_depth (ft) | 3,969 |
| USGS-421544078021301 Ag-262 "near Belmont" | **Angelica** | groundwater_depth (ft) | 3,861 |
| USGS-03010674 Root Creek at Bolivar | Bolivar | gage_height (ft) | 2,913 |

Ag-262 is named for Belmont but stands in the Town of Angelica: the town comes from the point, never the name (D20). Flags: `A` 14,567, `P` 155, `e` 415, `R` 100, `>` 13, `Ice` 2, `Eqp` 1. No values were rejected. Each imported observation has an audit-log row (`db_role = envdb_import`, `user_id` NULL).

### Decisions (D54–D61, recorded in `allegany-env-ui/docs/project-record.md`)
D54 human review wins · D55 USGS-approved imports as validated · D56 approval and USGS qualifiers as flags, removed when USGS drops them · D57 unknown qualifier: import without it, warn · D58 scope = live daily-mean series of mapped parameters · D59 default window · D60 sites must fall in one of the county's towns, else skipped and reported · D61 run lifecycle and checksum.

### Verified
- 62 new tests: the client (25, saved real responses, fake transport, no network), the loader and command (25, run **as `envdb_import`** so they also prove its rights are enough), seed (5) and security (`ImportRoleTests` 4 → 11).
- Mutation check: with the loader's review rule switched off in memory, RLS still refused the write and the run failed ("updated 0 of 1") instead of losing a Steward's review.
- Migrations 0013 and 0014 reverse cleanly; after reversing 0014 the policy expressions are exactly those of 0009.
- Rehearsal: real TIGER towns + live USGS data in `envdb_test` inside one rolled-back transaction, then the real load in `envdb` gave the same counts.

### Worth knowing
- **Checksums differ between runs of the same data.** Every USGS response carries a `timeStamp` of when it was generated, so the bytes change on each fetch. `file_sha256` proves what a run received, not that the data changed.
- **Import run ids have gaps.** A dry run creates and rolls back its run; PostgreSQL never reuses sequence numbers (there is no run #1 in `envdb`).
- **Routine runs are small.** After the first load, a run fetches only the last 30 days plus anything still provisional (run #3: 0.07 MB, 155 values re-checked).
- **USGS API v1 is young** (v0 → v1 during this project). The base URL is one constant in `core/importers/usgs.py`; the client tests pin the response format.
- A status changed directly in SQL by the migrator or a superuser leaves `reviewed_by` empty, so the importer treats that row as its own. Change statuses only through the web UI or the importer.

### For later sessions
- **"Live" badge** (Kayden's request): show it next to values from a series USGS still updates daily. Derive it (latest `observed_at` for the site and parameter within 3 days), don't store it; add it to StatusBadge and screens P-02/P-03.
- Site page: show flag meanings (`e` = Estimated) and "Approved by USGS" (import run, no reviewer) versus "Validated by <Steward>".
- Scheduling the routine run (cron, Phase 7) and a Steward "Import" admin action are not built.
- The Scio gauge `0422151208` named in R2 has no time series; it is a water-quality site for the WQP importer.
- **Still to check by hand:** the wording of the USGS terms page (URL works) and the provisional-data statement (blocks scripts; open it in a browser). The 100,000 ft³/s ceiling is confirmed safe (record peak at Wellsville 38,500 ft³/s, 1972). The groundwater and gage-height ranges are judgment calls.


## Merging the two (Nov 23)
- Both machines had used migration numbers 0011/0012 and decisions D49 onward. The Mac's were already on GitHub and applied on the Mac, so the importer's were renumbered: migrations `0011_seed_usgs_reference` → **`0013_seed_usgs_reference`** and `0012_import_policies` → **`0014_import_policies`** (now after `0012_audit_user_index`), decisions D49–D56 → **D54–D61**. Code, tests and docs use the new numbers.
- The two halves do not overlap in the database: `0011_analysis` adds `envdb_readonly` access and the analysis views; `0014` changes only `envdb_import`'s policies.
- **One-time fix on a database that ran the importer before the merge** (Fedora's `envdb` and `envdb_test`): `django_migrations` still names the old files. Renaming the records is not enough (Django refuses a history where `0013` precedes its new dependency `0012_audit_user_index`), so delete the two stale records and migrate: that runs `0011_analysis`, `0012_audit_user_index`, then `0013` and `0014` again. Both are safe to repeat (`get_or_create`; `ALTER POLICY`, `GRANT` and `DROP POLICY IF EXISTS` before `CREATE POLICY`), so the seed rows, the policies and every imported observation stay as they are. The delete only matches the pre-merge names, so it does nothing on any other database:
  ```
  docker compose exec -T db psql -U postgres -d envdb -c "DELETE FROM django_migrations WHERE app = 'core' AND name IN ('0011_seed_usgs_reference', '0012_import_policies');"
  .venv/bin/python manage.py migrate --database=migrator
  ```
- The Mac's `tests/security/test_audit_page.py::test_filter_by_date` assumed a 30-day-old audit row shows on the first page of 50 and matched `'777'` as a substring of the page. In a test database that keeps committed migration audit rows (ids in the tens of thousands) it failed intermittently, once 0013 added its seed rows. It now finds the row by id (`old-777`) and compares Row cells exactly; 5 consecutive full runs pass.

## Next
1. Validate a sample of the real USGS data and compare `analysis.flow_baseline` for 04221000 with the USGS daily flow statistics (now possible: 14,567 validated streamflow-site values are loaded).
2. First pages: `base.html` with header and footer, then P-01 home map and P-03 town page (`town_pressure_density`, `town_latest_status`, `nearest_monitoring_site`), with the "Live" badge.
3. Water Quality Portal importer (R3) and DEC oil and gas wells (R5), reusing `core/importers/runs.py`.
4. Correct the USGS source's attribution text (it says "Streamflow data … National Water Information System"; it now also covers groundwater and stage, from the Water Data APIs) once the terms page has been read.
