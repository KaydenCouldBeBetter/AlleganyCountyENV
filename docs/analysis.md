# Analysis layer (Phase 5, session 5)

Everything the analysis pages compute lives in the `analysis` schema, written by hand in
`core/sql/0011_analysis.sql` (reverse: `0011_analysis_reverse.sql`, migration `core/migrations/0011_analysis.py`).
Later changes: `0018` (sites known only to their town in the proximity functions, D67), `0023` (readings flagged `<`/`>`
compared only where the bound decides, D76) and `0025` (`public.source_last_retrieved` for the site pages, D81).
Source rules: `allegany-env-ui/docs/design.md` part C, `requirements.md` section 2, US-02/07/08/09/10, decisions D34, D35, D46, D49–D53, D76.
Tests: `tests/analysis/` and `tests/security/test_readonly.py`. Timing: `db/tests/analysis-timing.sql` (section 6).

## 1. Rules every object follows
| Rule | How |
|---|---|
| The caller's row-level security applies | Views are `security_invoker = true`; functions are SECURITY INVOKER. Public never sees a provisional or rejected reading, whatever a view says. A catalog test fails if a view or function breaks this. |
| Rejected readings are never used | `analysis.usable_observation` (the only place observations are read) drops them, even for Admins and Stewards who may see them in the table. |
| Provisional readings only on request | Same view: used only when the transaction sets `app.include_provisional = 'on'` (D52). Unset means validated only, so an Analyst with the toggle off, a Public visitor and hand-run SQL all get the same numbers. RLS still hides provisional data from Public even if the setting is forced on. |
| Local time | Days, months and years are America/New_York (`analysis.local_date`); `observed_at` is stored in UTC. |
| Distances | `geography`: straight-line metres on the spheroid (NFR D3). |
| Derived, never stored | Exceedances follow a standard change immediately (design.md 3NF notes). |

### The provisional toggle in Django
Set it in the request's transaction, the same way the middleware sets `app.user_id`:
```python
with connection.cursor() as cur:
    cur.execute("SELECT set_config('app.include_provisional', %s, true)", ['on' if include_provisional else ''])
```
Only set it for signed-in users who ticked the box (D46: off on every visit, `?provisional=1`); it is transaction-local, so it ends with the request.

## 2. Catalog
Ids are `bigint`. "Status" is the reading's data status: `validated` or `provisional` (a mean is provisional if any reading in it is).

| Object | Kind | One row per | Used on |
|---|---|---|---|
| `usable_observation` | view | reading the caller may use (rules above) | everything below |
| `censored_observation` | view | reading flagged `<`, `>` or both (`<>`), with that flag (0023) | the two views below |
| `obs_vs_standard` | view | (reading or mean, standard that applied) | P-03, P-04, A-02 |
| `exceedance` | view | row of `obs_vs_standard` beyond its limit | A-02, A-05 |
| `town_pressure_density` | view | (town or county, pressure type), zeros included | P-03, A-05 |
| `pressures_near(site, km, types)` | function | pressure within `km` of a site; sites known only to their town are left out (D67, 0018) | A-03, P-04 |
| `pressures_near_town(town, km, types)` | function | pressure within `km` of a town's boundary (inside = 0 m); a site known only to its town counts for that town alone, at 0 m (D67, 0018) | A-03 |
| `nearest_monitoring_sites(site, n = 3)` | function | monitoring site, nearest first | P-06 |
| `nearest_monitoring_site` | view | town: its monitoring-site count and nearest site | P-03 (US-02) |
| `monthly_summary`, `annual_summary` | views | (site, parameter, local month / year) | A-04 (the site pages chart every reading instead) |
| `trend(site, parameter, a_from, a_to, b_from, b_to, by = 'year')` | function | one row: both period means, % change, slope per decade | A-04 |
| `flow_baseline` | view | (gage, day of year 1–365): p10, p50, p90 | P-05 |
| `flow_condition` | view | (gage, local day): flow and its class | P-05, A-04 |
| `town_latest_status` | view | (site, parameter): latest reading and its verdict | P-03, P-04/P-05 "Latest results", P-06 nearest sites' status |
| `public.series_last_reported(site_ids)` | function, SECURITY DEFINER (in `public`, not `analysis`: every `analysis` object runs as the caller) | (site, parameter): date the series last reported, any status but rejected (D62) | P-03, P-04/P-05 "Live" badge |
| `public.source_last_retrieved(source_ids)` | function, SECURITY DEFINER (0025) | source: date of its latest succeeded import run, nothing else (D81) | P-04/P-05, P-06 "retrieved" date; A-03 and A-04 exports |
| `public.import_run_dates(run_ids)` | function, SECURITY DEFINER (0029) | succeeded import run: the local date it finished, nothing else (D98) | A-07: the `retrieved` column of the exceedance export |
| `include_provisional()`, `local_date(ts)`, `day_of_year(d)`, `check_radius(km)` | helpers | | |

### Readings against standards (`obs_vs_standard`, `exceedance`)
- **What is compared** depends on the standard's `compare_statistic` (D34): each reading (`value`), the mean of a local day (`daily_mean`) or the mean of a calendar year (`annual_mean`).
- **Which standard applies:** same parameter and statistic; in force (`effective_from`–`effective_to`, both inclusive) on the local date of the last reading in the period; for the site's water class or for all classes. **D49:** when a class-specific and an all-classes standard both exist for the same comparator and averaging period, only the class-specific one applies, so nothing is counted twice.
- **Columns:** `compare_statistic, observation_id` (NULL for means)`, site_id, locality_id, parameter_id, period_start, period_end, observed_at, value, n_readings, status, standard_id, comparator, limit_value, averaging_period, standard_water_class_id, citation, exceeds, difference, ratio, censored, verdict`. `exceedance` has the same columns up to `ratio`, then `censored`.
- `difference = value − limit` (A-02 "+18 mg/L", "−0.4 mg/L"); `ratio = value / limit` for maximum limits only (A-02 "1.07×"). A value equal to its limit meets the standard.
- **Readings flagged `<` or `>` (D76, 0023)** are bounds: a non-detect is stored at its detection limit with `<` (D70). `verdict` is `exceeds`, `meets` or `not_determinable`:

  | Reading | Max limit L | Min limit L |
  |---|---|---|
  | plain `v` | `v > L` exceeds, else meets | `v < L` exceeds, else meets |
  | `< v` | `v ≤ L` meets, else not determinable | `v ≤ L` exceeds, else not determinable |
  | `> v` | `v ≥ L` exceeds, else not determinable | `v ≥ L` meets, else not determinable |

  `exceeds` is true only for the verdict `exceeds`, so a non-detect never exceeds a maximum (W-1). A mean that includes flagged readings is `<` if they are all `<`, `>` if all `>`, else `<>` (not determinable). `difference` and `ratio` are NULL for flagged rows: a distance from a bound is not a distance from the value.
- A two-sided standard (pH) is two rows, one `min` and one `max`.
- **A-02 "readings checked"** counts distinct readings, not (reading, standard) pairs:
  `count(DISTINCT (compare_statistic, site_id, parameter_id, period_start, observation_id))`.

### Pressure density (`town_pressure_density`)
`locality_id, locality_name, level, parent_id, site_type_code, site_count, land_area_km2, per_km2` (4 decimals).
Every town × pressure type has a row (zero counts included); the county row adds up its towns. Plugged wells count: a well on the list is a potential pressure.

### Proximity
- Radius 0.5 to 25 km, else SQLSTATE 22023 (`envdb: the radius must be from 0.5 to 25 km`). Pass it as `numeric` (`%s::numeric`): a Python float arrives as double precision and does not match the signature.
- `types` is a `text[]` of site-type codes (`'{oil_gas_well,spill}'`); NULL means all pressure types.
- Results: `site_id, site_type_code, locality_id, distance_m`, nearest first. The UI shows km to 0.1.
- `nearest_monitoring_site`: `locality_id, sites_in_town, site_id, site_locality_id, distance_m`. A site inside the town is preferred (0 m); otherwise the distance is from the town's edge.

### Summaries and trends
- `monthly_summary`: `site_id, parameter_id, month` (first day), `n_readings, n_provisional, mean_value, min_value, max_value`. `annual_summary` has `year` instead of `month`.
- `trend(...)` returns `period_a_mean, period_a_buckets, period_b_mean, period_b_buckets, change_pct, slope_per_decade, trend_buckets`.
  - Readings are grouped by local month or year (`by`). Each period's mean is the mean of its monthly or yearly means, so a month with many readings does not outweigh the rest.
  - The slope is `regr_slope` through every monthly or yearly mean from the start of the earlier period to the end of the later one, × 10 (A-04: "regr_slope over annual means × 10").
  - `change_pct = (B − A) / A × 100`, NULL when A is 0. Bad `by` or a period that ends before it starts: 22023.

### Streamflow against its own history
- **`flow_baseline`** (`site_id, parameter_id, day_of_year, p10, p50, p90, n_values, first_year, last_year`): for parameter `streamflow`, daily flows within ±7 days of each day of the year (a 15-day window that wraps across New Year), over every validated year on record. Feb 29 counts as Feb 28, so day 60 is always March 1. `percentile_cont` (linear interpolation).
- **Validated readings only, whatever the toggle says**, so the band is the same for everyone. **D51:** a plain view, computed on demand; a materialized view would refresh as its owner, who sees no rows (D41).
- **`flow_condition`** (`site_id, parameter_id, local_date, value, n_readings, status, p10, p50, p90, first_year, last_year, flow_class`): `lower_than_usual` below p10, `higher_than_usual` above p90, else `normal`; `no_baseline` when there is no band yet. Labels on P-05/A-04: "Lower than usual", "Normal", "Higher than usual".

### Latest status (`town_latest_status`)
`locality_id, site_id, parameter_id, observation_id, observed_at, local_date, value, status, lower_limit, upper_limit, citation, p10, p90, baseline_first_year, baseline_last_year, condition, censored`.
- The latest usable reading per site and parameter, judged by the per-reading and daily-mean standards that applied to it (a year-to-date annual mean would mislead), else by the flow band, else `no_standard`.
- `condition`: `exceeds`, `meets`, `not_determinable` (a flagged reading the bound cannot settle, D76; P-03 "Can't compare"), `lower_than_usual`, `normal`, `higher_than_usual`, `no_baseline`, `no_standard`. A certain exceedance of any standard that applied wins.
- A two-sided standard comes back as one range, `lower_limit`–`upper_limit` (P-03 "6.5–8.5").
- Built for one town at a time: filter on `locality_id` (it leads the view's `DISTINCT ON`, so the filter is applied before the latest reading is picked), and the standards and flow band are looked up only for that town's sites. One town takes about 10 ms, 50 ms with a gage; the whole county about 0.3 s.

### The site pages (`web/sites.py`, session 7)
The site pages add no view. Their SQL is in `web/sites.py` and reads only the objects above, as the caller, inside the
request's transaction. The provisional switch (D46) is set before the first query, so Latest results, the counts, the
table and the chart all use the same readings.
- **Readings for one measure and period (`READINGS_SQL`):** every usable reading, with the verdict `town_latest_status`
  would give it. Each reading is judged against its per-reading standards and the daily-mean standard for its local day
  (`obs_vs_standard`; annual means are left out, section 5): a certain exceedance wins, then `not_determinable`, else
  `meets`. No standard gives NULL. Verdicts, flags (`censored_observation`) and qualifier codes are gathered once for
  the period and joined. The Wellsville gage's 3,926 days take about 30 ms (Fedora, Nov 25).
- **Standards drawn on the chart (`STANDARDS_SQL`):** the measure's per-reading and daily-mean standards for the site's
  class, else the all-classes one (D49, the same rule as `obs_vs_standard`). Only standards in force during the period
  are drawn, each clipped to its effective dates.
- **Flow (P-05):** each day's class and band come from `flow_condition` (one query for the period), so the band is built
  from validated readings only, the same for everyone (D51).
- **Pressure pages (P-06):** `nearest_monitoring_sites(site, 3)`, then `town_latest_status` for those sites only. A
  site known only to its town is not queried at all (D67).
- **Monitoring pages:** "Pressures within 2 km" counts from `pressures_near(site, 2, NULL)`.

### The Analyze pages (`web/analyze.py`, session 9)
The Analyze pages add no view either. Their SQL is in `web/analyze.py`, read as the caller in the request's transaction,
with the provisional switch set first (D46), exactly as on the site pages. Each CSV export re-runs the same query
(`web/analyze_views.py`, `EXPORTS`), so the file and the page can't disagree.
- **A-02 Exceedances:** one filter (`EXCEEDANCE_FILTER`: towns, measure, and a comparison period that overlaps the dates)
  shared by the rows (`analysis.exceedance`), the tiles (`obs_vs_standard`) and the export. "Readings checked" is the
  distinct count above, so a pH reading checked against both ends of its range counts once. A row's "Range" comes from
  the other comparator's standard in force on the same day (pH 6.5–8.5). On the Mac's `envdb` (Nov 30) the whole county
  gives 18 exceedances out of 428 readings checked, in about 40 ms.
- **A-03 Proximity:** `pressures_near` or `pressures_near_town`, joined to the DEC detail tables for the labels. The page
  checks the radius first; the functions' own check (22023) is the last word and becomes a form error inside a
  savepoint. The map's ring is `ST_Buffer` on geography (a circle around the site, or the town grown by the radius),
  so it is the same distance as the search. A 25 km search around the Town of Wellsville finds 2,909 pressures in
  about 160 ms; above 500 the map draws none and the table carries the list.
- **A-04 Trends:** the pairs offered are those with readings in 3 or more years of `annual_summary` (17 on the Mac).
  The tiles are `trend(...)`; the chart is the same monthly or yearly means (`SERIES_SQL`, grouped as `trend` groups
  them) with the least-squares line through them, whose slope × 10 equals the tile (tested). For streamflow, the
  share of days in each class per period comes from `flow_condition`.

## 3. Who can use it
| Role | Access | Sees |
|---|---|---|
| `envdb_web` | SELECT on the views, EXECUTE on the functions | what the signed-in user may see (existing policies) |
| `envdb_readonly` | same, plus SELECT on places, sites, reference data and observations | **exactly Public** (D50): validated readings only, fixed in its own policies (`readonly_read`, `readonly_validated`). They do not use `app_role()`: any session can set `app.user_id`, so a readonly login claiming an Admin's id would otherwise see what that Admin sees. No access to users, assignments, saved comparisons, watches, notifications, exports, imports, backups or the audit log. |
| everyone else | nothing (EXECUTE revoked from PUBLIC) | |

## 4. Hand-run SQL (psql as `envdb_readonly`, or as the superuser inside `BEGIN; SET LOCAL ROLE envdb_readonly; … ROLLBACK;`)
```sql
-- A-02: exceedances in two towns, 2016 to today, validated only
SELECT e.period_end, s.name AS site, p.name AS measure, e.value, e.comparator, e.limit_value, e.difference, e.citation
FROM analysis.exceedance e
JOIN core_site s ON s.id = e.site_id
JOIN core_parameter p ON p.id = e.parameter_id
JOIN core_locality l ON l.id = e.locality_id
WHERE l.name IN ('Wellsville', 'Scio') AND e.period_end >= '2016-01-01'
ORDER BY e.period_end DESC;

-- The same total written against the base tables (US-08 acceptance; per-reading standards only)
SELECT count(*)
FROM core_observation o
JOIN core_site s ON s.id = o.site_id
JOIN core_standard st ON st.parameter_id = o.parameter_id AND st.compare_statistic = 'value'
WHERE o.status = 'validated'
  AND (o.observed_at AT TIME ZONE 'America/New_York')::date BETWEEN st.effective_from AND coalesce(st.effective_to, 'infinity')
  AND (st.water_class_id = s.water_class_id OR (st.water_class_id IS NULL AND NOT EXISTS (
        SELECT 1 FROM core_standard x WHERE x.parameter_id = st.parameter_id AND x.comparator = st.comparator
          AND x.averaging_period = st.averaging_period AND x.water_class_id = s.water_class_id)))
  AND CASE st.comparator WHEN 'max' THEN o.value > st.limit_value ELSE o.value < st.limit_value END;

-- A-05 / P-03: wells per km², towns and the county
SELECT locality_name, level, site_count, per_km2
FROM analysis.town_pressure_density WHERE site_type_code = 'oil_gas_well' ORDER BY per_km2 DESC;

-- A-03: pressures within 5 km of the Wellsville gage, with an independent distance check
SELECT n.site_id, n.site_type_code, round((n.distance_m / 1000)::numeric, 1) AS km
FROM analysis.pressures_near((SELECT id FROM core_site WHERE source_site_id = '04221000'), 5, NULL) n;

-- A-04: two periods and the trend per decade
SELECT * FROM analysis.trend((SELECT id FROM core_site WHERE source_site_id = '04221000'),
                             (SELECT id FROM core_parameter WHERE code = 'streamflow'),
                             '2016-01-01', '2020-12-31', '2021-01-01', '2025-12-31', 'year');

-- A-04: share of days in each flow class, per period
SELECT flow_class, count(*), round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS pct
FROM analysis.flow_condition
WHERE site_id = (SELECT id FROM core_site WHERE source_site_id = '04221000')
  AND local_date BETWEEN '2016-01-01' AND '2020-12-31'
GROUP BY flow_class;

-- P-03: latest status for every site and measure in one town
SELECT s.name, p.name, t.value, t.lower_limit, t.upper_limit, t.condition, t.local_date
FROM analysis.town_latest_status t
JOIN core_site s ON s.id = t.site_id JOIN core_parameter p ON p.id = t.parameter_id
WHERE t.locality_id = (SELECT id FROM core_locality WHERE name = 'Wellsville');
```

## 5. Limits and follow-ups
- `flow_baseline` covers parameter `streamflow` only. Climate percentiles (Should) can reuse the same pattern when NCEI data arrives.
- Annual-mean standards on a year in progress appear in `obs_vs_standard` (the period is the whole calendar year); pages should say "year to date" or show complete years only.
- `notify_exceedance` (US-25, Should) is not built; it can reuse the matching rule in `obs_vs_standard`, but must insert notifications through a definer-owned function (web has no INSERT on `core_notification`).
- The composite index (Could) is not built.

## 6. Performance (NFR P1: analyses < 3 s on 10 years of data)
`db/tests/analysis-timing.sql` loads a made-up county into the **test** database inside a transaction that is rolled back: 30 towns, 5 gages with daily flow 2016–Oct 2026, 30 water-quality sites with 6 measures monthly, 2,000 wells, 200 spills, 20 cleanup sites (43,185 readings, 2,255 sites). It then runs each analysis with `EXPLAIN ANALYZE` as `envdb_web`, as Public and as an Analyst with the toggle on.
```
docker compose exec -T db psql -U postgres -d envdb_test -q < db/tests/analysis-timing.sql | grep -E '^\[|^====|Execution Time'
```
Results on the Mac dev container (Nov 23, 2026), JIT off as on the app's connection:

| Analysis (screen) | Public ms | Analyst ms |
|---|---|---|
| Exceedances, 2 towns, 2016–2026 (A-02) | 47 | 50 |
| Readings checked, whole county (A-02) | 82 | 90 |
| Pressure density, all towns (P-03, A-05) | 1 | 1 |
| Pressures within 5 km of a gage (A-03, P-04) | 4 | 0.4 |
| Pressures within 5 km of a town (A-03) | 2 | 2 |
| Pressures within 25 km of a gage (A-03 maximum) | 3 | 3 |
| Nearest monitoring site, all towns (P-03) | 5 | 4 |
| Monthly summary, one gage, 12 months (P-04, P-05) | 2 | 2 |
| Trend by year / by month, one gage (A-04) | 5 / 5 | 5 / 5 |
| Flow band, one gage, 365 days (P-05) | 45 | 44 |
| Flow condition, one gage, 12 months (P-05) | 45 | 45 |
| Flow-class shares, one gage, 2016–2020 (A-04) | 41 | 42 |
| Latest status, one town (P-03) | 11 | 9 |
| Latest status, whole county | 275 | 257 |

**Re-run after 0023 (Nov 24, 2026, same container):** exceedances for 2 towns 62 → 76 ms (Public) and 66 → 81 ms (Analyst); every other row unchanged within noise. The flags are joined once from `censored_observation`; a per-reading function was measured at 456 ms and dropped (comment in `core/sql/0023_censored_comparisons.sql`).

**D53, JIT off.** With PostgreSQL's default `jit = on`, the same latest-status query took 1.5 s, of which about 0.9 s was JIT compilation: row-level security makes the plans look expensive (cost above `jit_above_cost`), so PostgreSQL compiles them, which never pays off at this size. The web connection sets `-c jit=off` (`config/settings.py`). A psql session as `envdb_readonly` still has JIT on; run `SET jit = off;` first for representative timings.

Two shapes matter and are commented in the SQL: `town_latest_status` puts `locality_id` first in its `DISTINCT ON` and uses `LATERAL` lookups (from 557 ms to 11 ms for one town), and `flow_condition` computes the day of the year once per day so the join to the band is on plain columns (from 256 ms to 41 ms for five years).
