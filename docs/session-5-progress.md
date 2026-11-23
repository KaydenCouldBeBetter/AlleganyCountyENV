# Session 5 progress: analysis layer

**Status (Nov 23, 2026):** `manage.py test tests core` passes (156 tests, run in `envdb_test`; 43 new). Built on branch `analysis-functions` from GitHub `main` (Fedora's Nov 4 work), on the Mac. Six deliberate breaks of the SQL (provisional toggle ignored, rejected readings used, class override removed, 13-day flow window, UTC days, a view without `security_invoker`) were each caught by the tests, and migration 0011 reverses cleanly. Every analysis runs in under 0.3 s on 10 years of synthetic data (`docs/analysis.md` section 6). **Not built yet:** pages, `notify_exceedance`, the composite index. The USGS importer exists on the Fedora machine but is not on GitHub yet.

## What was built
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

## Decisions
- **D49:** a class-specific standard replaces the all-classes one for the same parameter, comparator and averaging period. Annual means use the standard in force on the year's last reading.
- **D50:** `envdb_readonly` sees exactly what Public sees, fixed in its own policies (any session can set `app.user_id`, so `app_role()` would let it impersonate an Admin).
- **D51:** `flow_baseline` is a plain view, not materialized (a materialized view refreshes as its owner, who sees nothing, D41). About 45 ms per gage.
- **D52:** the provisional toggle (D46) is the transaction-local setting `app.include_provisional`. Unset means validated only, so Analyst-off, Public and hand-run SQL agree.
- **D53:** JIT off on the web connection. RLS inflates plan costs past `jit_above_cost`, and compilation cost 0.7–0.9 s per analysis query.

## For later sessions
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

## Next
1. Push the USGS importer from Fedora and merge it; check its migration numbers against `0011_analysis` and `0012_audit_user_index`.
2. Load real USGS data into `envdb`, validate a sample, and compare `flow_baseline` with the USGS daily flow statistics for 04221000 as a sanity check.
3. First pages: `base.html` with header and footer, then P-01 home map and P-03 town page (`town_pressure_density`, `town_latest_status`, `nearest_monitoring_site`).
