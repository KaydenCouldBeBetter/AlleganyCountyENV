-- Timing check for the analysis layer (NFR P1: analyses < 3 s on 10 years of data). Loads a made-up
-- county (FIPS 99002: 30 towns, 5 gages with daily flow 2016-2026, 30 water-quality sites with 6 measures
-- monthly, 2,000 wells, 200 spills, 20 cleanup sites; about 43,000 readings), then times each analysis
-- with EXPLAIN ANALYZE as Public and as an Analyst with the provisional toggle on. Everything is ROLLED BACK.
-- Run against the test database, never the working one:
--   docker compose exec -T db psql -U postgres -d envdb_test -q < db/tests/analysis-timing.sql | grep -E '^\[|^====|Execution Time'
-- jit is off, as on the app's connection (config/settings.py); see docs/analysis.md section 6.
\set ON_ERROR_STOP 1
BEGIN;
SELECT setseed(0.42);
-- A made-up county: 30 towns of 0.1° x 0.1°, about 90 km² each.
INSERT INTO core_locality (name, level, fips, boundary, land_area_km2)
VALUES ('Timing County', 'county', '99002', ST_Multi(ST_MakeEnvelope(-108.6, 42.0, -108.0, 42.5, 4326)), 2700);
INSERT INTO core_locality (name, level, fips, parent_id, boundary, land_area_km2)
SELECT 'T' || i, 'town', '99002' || lpad(i::text, 5, '0'), (SELECT id FROM core_locality WHERE fips = '99002'),
       ST_Multi(ST_MakeEnvelope(-108.6 + (i % 6) * 0.1, 42.0 + (i / 6) * 0.1, -108.5 + (i % 6) * 0.1, 42.1 + (i / 6) * 0.1, 4326)), 90
FROM generate_series(0, 29) i;
INSERT INTO core_datasource (name, home_url, terms, terms_url, attribution) VALUES ('Timing', '', '', '', 'Timing');
INSERT INTO core_unit (name, symbol) VALUES ('timing unit', 'tu');
INSERT INTO core_waterclass (code, description, citation) VALUES ('TC', 'Timing class', '');
INSERT INTO core_parameter (code, name, canonical_unit_id, plausible_min, plausible_max)
SELECT c, c, (SELECT id FROM core_unit WHERE symbol = 'tu'), -100, 100000 FROM unnest(ARRAY['p_cl','p_ph','p_do','p_temp','p_nh3','p_sc']) c;
INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, compare_statistic, averaging_period, citation, effective_from)
SELECT (SELECT id FROM core_parameter WHERE code = p), NULL, cmp, lim, stat, avg_, 'timing', '2000-01-01'
FROM (VALUES ('p_cl','max',250,'value','single_sample'), ('p_ph','min',6.5,'value','single_sample'), ('p_ph','max',8.5,'value','single_sample'),
             ('p_do','min',5,'daily_mean','daily_average'), ('p_temp','max',25,'value','single_sample'),
             ('p_nh3','max',10,'annual_mean','annual_mean')) v(p, cmp, lim, stat, avg_);
-- An Analyst
INSERT INTO auth_user (password, is_superuser, username, first_name, last_name, email, is_staff, is_active, date_joined)
VALUES ('!', false, 'timing_analyst', '', '', 'timing@example.org', false, true, now());
INSERT INTO auth_group (name) VALUES ('Analyst') ON CONFLICT DO NOTHING;
INSERT INTO auth_user_groups (user_id, group_id) SELECT u.id, g.id FROM auth_user u, auth_group g WHERE u.username = 'timing_analyst' AND g.name = 'Analyst';
-- 5 gages, 30 water-quality sites, 2,000 wells, 200 spills, 20 cleanup sites
INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_id, water_class_citation, location)
SELECT k || i, k, (SELECT id FROM core_datasource WHERE name = 'Timing'), k || i,
       CASE WHEN k = 'water_quality_site' THEN (SELECT id FROM core_waterclass WHERE code = 'TC') END,
       CASE WHEN k = 'water_quality_site' THEN 'timing' ELSE '' END,
       ST_SetSRID(ST_MakePoint(-108.599 + random() * 0.598, 42.001 + random() * 0.498), 4326)
FROM (VALUES ('stream_gage', 5), ('water_quality_site', 30), ('oil_gas_well', 2000), ('spill', 200), ('remediation_site', 20)) v(k, n),
     generate_series(1, n) i;
-- Gages: daily flow 2016-2025 validated, then 2026 provisional
INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, source_record_id, import_run_id, entered_by_id, status, reject_reason)
SELECT s.id, (SELECT id FROM core_parameter WHERE code = 'streamflow'), (d::date)::timestamp AT TIME ZONE 'America/New_York',
       round((200 + 150 * sin(extract(doy FROM d) / 58.0) + random() * 300)::numeric, 1), s.data_source_id, s.id || '-' || d::date,
       NULL, (SELECT min(id) FROM auth_user), CASE WHEN d < '2026-01-01' THEN 'validated' ELSE 'provisional' END, ''
FROM core_site s, generate_series('2016-01-01'::date, '2026-10-31'::date, interval '1 day') d
WHERE s.site_type_id = 'stream_gage' AND s.source_site_id LIKE 'stream_gage%';
-- Water-quality sites: 6 measures monthly
INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, source_record_id, entered_by_id, status, reject_reason)
SELECT s.id, p.id, (d::date + 14)::timestamp AT TIME ZONE 'America/New_York' + interval '10 hours',
       round((CASE p.code WHEN 'p_cl' THEN random() * 300 WHEN 'p_ph' THEN 6 + random() * 3 WHEN 'p_do' THEN 3 + random() * 9
                          WHEN 'p_temp' THEN random() * 30 WHEN 'p_nh3' THEN random() * 15 ELSE random() * 900 END)::numeric, 2),
       s.data_source_id, s.id || '-' || p.id || '-' || d::date, (SELECT min(id) FROM auth_user),
       CASE WHEN d < '2026-01-01' THEN 'validated' ELSE 'provisional' END, ''
FROM core_site s, core_parameter p, generate_series('2016-01-01'::date, '2026-10-01'::date, interval '1 month') d
WHERE s.site_type_id = 'water_quality_site' AND s.source_site_id LIKE 'water_quality_site%' AND p.code LIKE 'p\_%';
ANALYZE core_observation; ANALYZE core_site; ANALYZE core_locality; ANALYZE core_standard;
SELECT 'observations', count(*) FROM core_observation UNION ALL SELECT 'sites', count(*) FROM core_site;
SELECT set_config('timing.gage', (SELECT min(id)::text FROM core_site WHERE source_site_id LIKE 'stream_gage%'), true),
       set_config('timing.wq', (SELECT min(id)::text FROM core_site WHERE source_site_id LIKE 'water_quality_site%'), true),
       set_config('timing.town', (SELECT min(id)::text FROM core_locality WHERE fips LIKE '99002_%'), true),
       set_config('timing.flow', (SELECT id::text FROM core_parameter WHERE code = 'streamflow'), true),
       set_config('timing.uid', (SELECT id::text FROM auth_user WHERE username = 'timing_analyst'), true) \gset
SET LOCAL ROLE envdb_web;
SET LOCAL jit = off;
\echo ==== PUBLIC
\echo [exceedance: 2 towns, 2016-2026, count + list]
EXPLAIN ANALYZE SELECT * FROM analysis.exceedance e WHERE e.locality_id IN (SELECT id FROM core_locality WHERE fips LIKE '99002_%' ORDER BY id LIMIT 2) AND e.period_end >= '2016-01-01' ORDER BY e.period_end DESC;
\echo [readings checked: whole county]
EXPLAIN ANALYZE SELECT count(DISTINCT (compare_statistic, site_id, parameter_id, period_start, observation_id)) FROM analysis.obs_vs_standard;
\echo [town_pressure_density: all]
EXPLAIN ANALYZE SELECT * FROM analysis.town_pressure_density;
\echo [pressures_near: gage, 5 km]
EXPLAIN ANALYZE SELECT * FROM analysis.pressures_near(current_setting('timing.gage')::bigint, 5, NULL);
\echo [pressures_near_town: town, 5 km]
EXPLAIN ANALYZE SELECT * FROM analysis.pressures_near_town(current_setting('timing.town')::bigint, 5, NULL);
\echo [pressures_near: gage, 25 km (max)]
EXPLAIN ANALYZE SELECT * FROM analysis.pressures_near(current_setting('timing.gage')::bigint, 25, NULL);
\echo [nearest_monitoring_site: all towns]
EXPLAIN ANALYZE SELECT * FROM analysis.nearest_monitoring_site;
\echo [monthly_summary: one gage, 12 months]
EXPLAIN ANALYZE SELECT * FROM analysis.monthly_summary WHERE site_id = current_setting('timing.gage')::bigint AND month >= '2025-01-01';
\echo [trend by year: gage]
EXPLAIN ANALYZE SELECT * FROM analysis.trend(current_setting('timing.gage')::bigint, current_setting('timing.flow')::bigint, '2016-01-01', '2020-12-31', '2021-01-01', '2025-12-31', 'year');
\echo [trend by month: gage]
EXPLAIN ANALYZE SELECT * FROM analysis.trend(current_setting('timing.gage')::bigint, current_setting('timing.flow')::bigint, '2016-01-01', '2020-12-31', '2021-01-01', '2025-12-31', 'month');
\echo [flow_baseline: one gage, 365 days]
EXPLAIN ANALYZE SELECT * FROM analysis.flow_baseline WHERE site_id = current_setting('timing.gage')::bigint;
\echo [flow_condition: one gage, last 12 months]
EXPLAIN ANALYZE SELECT * FROM analysis.flow_condition WHERE site_id = current_setting('timing.gage')::bigint AND local_date >= '2025-11-01';
\echo [flow classes: one gage, 2016-2020]
EXPLAIN ANALYZE SELECT flow_class, count(*) FROM analysis.flow_condition WHERE site_id = current_setting('timing.gage')::bigint AND local_date BETWEEN '2016-01-01' AND '2020-12-31' GROUP BY 1;
\echo [town_latest_status: one town]
EXPLAIN ANALYZE SELECT * FROM analysis.town_latest_status WHERE locality_id = current_setting('timing.town')::bigint;
\echo [town_latest_status: whole county]
EXPLAIN ANALYZE SELECT * FROM analysis.town_latest_status;
SELECT set_config('app.user_id', current_setting('timing.uid'), true), set_config('app.include_provisional', 'on', true);
\echo ==== ANALYST, provisional on
\echo [exceedance: 2 towns, 2016-2026, count + list]
EXPLAIN ANALYZE SELECT * FROM analysis.exceedance e WHERE e.locality_id IN (SELECT id FROM core_locality WHERE fips LIKE '99002_%' ORDER BY id LIMIT 2) AND e.period_end >= '2016-01-01' ORDER BY e.period_end DESC;
\echo [readings checked: whole county]
EXPLAIN ANALYZE SELECT count(DISTINCT (compare_statistic, site_id, parameter_id, period_start, observation_id)) FROM analysis.obs_vs_standard;
\echo [town_pressure_density: all]
EXPLAIN ANALYZE SELECT * FROM analysis.town_pressure_density;
\echo [pressures_near: gage, 5 km]
EXPLAIN ANALYZE SELECT * FROM analysis.pressures_near(current_setting('timing.gage')::bigint, 5, NULL);
\echo [pressures_near_town: town, 5 km]
EXPLAIN ANALYZE SELECT * FROM analysis.pressures_near_town(current_setting('timing.town')::bigint, 5, NULL);
\echo [pressures_near: gage, 25 km (max)]
EXPLAIN ANALYZE SELECT * FROM analysis.pressures_near(current_setting('timing.gage')::bigint, 25, NULL);
\echo [nearest_monitoring_site: all towns]
EXPLAIN ANALYZE SELECT * FROM analysis.nearest_monitoring_site;
\echo [monthly_summary: one gage, 12 months]
EXPLAIN ANALYZE SELECT * FROM analysis.monthly_summary WHERE site_id = current_setting('timing.gage')::bigint AND month >= '2025-01-01';
\echo [trend by year: gage]
EXPLAIN ANALYZE SELECT * FROM analysis.trend(current_setting('timing.gage')::bigint, current_setting('timing.flow')::bigint, '2016-01-01', '2020-12-31', '2021-01-01', '2025-12-31', 'year');
\echo [trend by month: gage]
EXPLAIN ANALYZE SELECT * FROM analysis.trend(current_setting('timing.gage')::bigint, current_setting('timing.flow')::bigint, '2016-01-01', '2020-12-31', '2021-01-01', '2025-12-31', 'month');
\echo [flow_baseline: one gage, 365 days]
EXPLAIN ANALYZE SELECT * FROM analysis.flow_baseline WHERE site_id = current_setting('timing.gage')::bigint;
\echo [flow_condition: one gage, last 12 months]
EXPLAIN ANALYZE SELECT * FROM analysis.flow_condition WHERE site_id = current_setting('timing.gage')::bigint AND local_date >= '2025-11-01';
\echo [flow classes: one gage, 2016-2020]
EXPLAIN ANALYZE SELECT flow_class, count(*) FROM analysis.flow_condition WHERE site_id = current_setting('timing.gage')::bigint AND local_date BETWEEN '2016-01-01' AND '2020-12-31' GROUP BY 1;
\echo [town_latest_status: one town]
EXPLAIN ANALYZE SELECT * FROM analysis.town_latest_status WHERE locality_id = current_setting('timing.town')::bigint;
\echo [town_latest_status: whole county]
EXPLAIN ANALYZE SELECT * FROM analysis.town_latest_status;
ROLLBACK;
