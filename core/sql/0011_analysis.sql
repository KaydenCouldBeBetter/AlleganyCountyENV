-- Analysis layer (design.md part C; requirements.md section 2; catalog and examples in docs/analysis.md).
--
-- How to read this file:
--  * Everything lives in the analysis schema and is owned by envdb_owner. Views are security_invoker and
--    functions are SECURITY INVOKER, so every query runs under the CALLER's row-level security: whatever a
--    view says, Public never sees a provisional or rejected reading.
--  * On top of RLS, observations are read through analysis.usable_observation only, which adds two rules:
--      - rejected readings are never used, even by Admins and Stewards who are allowed to see them (D30);
--      - provisional readings are used only when the transaction sets app.include_provisional = 'on'
--        (the Analyst toggle, set like app.user_id). Unset means validated only, so an Analyst with the
--        toggle off, a Public visitor and hand-run SQL in psql all get the same numbers.
--  * Days, months and years are local (America/New_York); observed_at is stored in UTC (NFR D2).
--  * Distances use geography (metres on the spheroid, NFR D3).
--  * Helper functions are LANGUAGE sql without SET search_path so the planner can inline them; every
--    table is schema-qualified instead. None is SECURITY DEFINER.
--  * Exceedances are derived here, never stored (design.md 3NF notes): they follow standard changes at once.

-- ---------------------------------------------------------------------------------------------
-- 1. Helpers
-- ---------------------------------------------------------------------------------------------

-- The Analyst toggle. Anything but 'on' (including unset) means validated readings only.
CREATE FUNCTION analysis.include_provisional() RETURNS boolean
LANGUAGE sql STABLE PARALLEL SAFE AS $$
  SELECT coalesce(current_setting('app.include_provisional', true), '') = 'on'
$$;

-- The calendar day in Allegany County for a stored UTC timestamp.
CREATE FUNCTION analysis.local_date(ts timestamptz) RETURNS date
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT (ts AT TIME ZONE 'America/New_York')::date
$$;

-- Day of year 1-365 on a non-leap calendar: Feb 29 counts as Feb 28, so March 1 is always day 60.
CREATE FUNCTION analysis.day_of_year(d date) RETURNS integer
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT extract(doy FROM make_date(2001, extract(month FROM d)::int,
                                    CASE WHEN extract(month FROM d) = 2 AND extract(day FROM d) = 29
                                         THEN 28 ELSE extract(day FROM d)::int END))::int
$$;

-- Proximity radius rule shown on A-03: 0.5 to 25 km.
CREATE FUNCTION analysis.check_radius(p_radius_km numeric) RETURNS void
LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
    IF p_radius_km IS NULL OR p_radius_km < 0.5 OR p_radius_km > 25 THEN
        RAISE EXCEPTION 'envdb: the radius must be from 0.5 to 25 km, not %', p_radius_km
            USING ERRCODE = '22023';
    END IF;
END $$;

-- ---------------------------------------------------------------------------------------------
-- 2. The readings every analysis uses
-- ---------------------------------------------------------------------------------------------
CREATE VIEW analysis.usable_observation WITH (security_invoker = true) AS
SELECT o.id AS observation_id, o.site_id, o.parameter_id, o.observed_at,
       analysis.local_date(o.observed_at) AS local_date,
       o.value, o.status::text AS status, o.data_source_id
FROM public.core_observation o
WHERE o.status = 'validated'
   OR (o.status = 'provisional' AND analysis.include_provisional());

-- ---------------------------------------------------------------------------------------------
-- 3. Readings against standards (US-08; P-03, P-04, A-02)
--    One row per (reading, standard that applied). What is compared depends on the standard's
--    compare_statistic (D34): each reading ('value'), the mean of a local day ('daily_mean') or the mean
--    of a calendar year ('annual_mean'). A mean is provisional if any reading in it is.
--    Which standard applies: same parameter and statistic, in force on the local date of the last reading
--    in the period, and either for the site's water class or for all classes. When both a class-specific
--    and an all-classes standard exist for the same comparator and averaging period, the class-specific
--    one wins, so a reading is never counted twice (D49).
-- ---------------------------------------------------------------------------------------------
CREATE VIEW analysis.obs_vs_standard WITH (security_invoker = true) AS
WITH wanted AS (      -- only aggregate the (parameter, statistic) pairs some standard asks for
    SELECT DISTINCT s.parameter_id, s.compare_statistic::text AS compare_statistic FROM public.core_standard s
), reading AS (
    SELECT 'value'::text AS compare_statistic, u.observation_id, u.site_id, u.parameter_id,
           u.local_date AS period_start, u.local_date AS period_end, u.observed_at, u.value,
           1::bigint AS n_readings, u.status
    FROM analysis.usable_observation u
    WHERE EXISTS (SELECT 1 FROM wanted w WHERE w.parameter_id = u.parameter_id AND w.compare_statistic = 'value')
    UNION ALL
    SELECT 'daily_mean', NULL, u.site_id, u.parameter_id, u.local_date, u.local_date, max(u.observed_at),
           round(avg(u.value), 6), count(*),
           CASE WHEN bool_and(u.status = 'validated') THEN 'validated' ELSE 'provisional' END
    FROM analysis.usable_observation u
    WHERE EXISTS (SELECT 1 FROM wanted w WHERE w.parameter_id = u.parameter_id AND w.compare_statistic = 'daily_mean')
    GROUP BY u.site_id, u.parameter_id, u.local_date
    UNION ALL
    SELECT 'annual_mean', NULL, u.site_id, u.parameter_id,
           date_trunc('year', u.local_date::timestamp)::date,
           (date_trunc('year', u.local_date::timestamp) + interval '1 year' - interval '1 day')::date,
           max(u.observed_at), round(avg(u.value), 6), count(*),
           CASE WHEN bool_and(u.status = 'validated') THEN 'validated' ELSE 'provisional' END
    FROM analysis.usable_observation u
    WHERE EXISTS (SELECT 1 FROM wanted w WHERE w.parameter_id = u.parameter_id AND w.compare_statistic = 'annual_mean')
    GROUP BY u.site_id, u.parameter_id, date_trunc('year', u.local_date::timestamp)
)
SELECT r.compare_statistic, r.observation_id, r.site_id, si.locality_id, r.parameter_id,
       r.period_start, r.period_end, r.observed_at, r.value, r.n_readings, r.status,
       st.id AS standard_id, st.comparator::text AS comparator, st.limit_value,
       st.averaging_period::text AS averaging_period, st.water_class_id AS standard_water_class_id,
       st.citation::text AS citation,
       CASE st.comparator WHEN 'max' THEN r.value > st.limit_value ELSE r.value < st.limit_value END AS exceeds,
       r.value - st.limit_value AS difference,
       CASE WHEN st.comparator = 'max' AND st.limit_value > 0 THEN round(r.value / st.limit_value, 3) END AS ratio
FROM reading r
JOIN public.core_site si ON si.id = r.site_id
CROSS JOIN LATERAL (SELECT analysis.local_date(r.observed_at) AS on_date) d
JOIN public.core_standard st
  ON st.parameter_id = r.parameter_id
 AND st.compare_statistic = r.compare_statistic
 AND d.on_date BETWEEN st.effective_from AND coalesce(st.effective_to, 'infinity')
 AND (st.water_class_id = si.water_class_id
      OR (st.water_class_id IS NULL AND NOT EXISTS (
            SELECT 1 FROM public.core_standard sp
            WHERE sp.parameter_id = st.parameter_id
              AND sp.comparator = st.comparator
              AND sp.averaging_period = st.averaging_period
              AND sp.water_class_id = si.water_class_id
              AND d.on_date BETWEEN sp.effective_from AND coalesce(sp.effective_to, 'infinity'))));

-- Readings beyond their standard. "Readings checked" on A-02 is the matching count from obs_vs_standard.
CREATE VIEW analysis.exceedance WITH (security_invoker = true) AS
SELECT v.compare_statistic, v.observation_id, v.site_id, v.locality_id, v.parameter_id,
       v.period_start, v.period_end, v.observed_at, v.value, v.n_readings, v.status,
       v.standard_id, v.comparator, v.limit_value, v.averaging_period, v.standard_water_class_id, v.citation,
       v.difference, v.ratio
FROM analysis.obs_vs_standard v
WHERE v.exceeds;

-- ---------------------------------------------------------------------------------------------
-- 4. Pressure density per town (Must; P-03, A-05)
--    One row per town and pressure type, zeros included, plus a county row that adds up its towns.
--    Sites always sit in a town (site_set_locality), so the county total is the sum of its towns.
-- ---------------------------------------------------------------------------------------------
CREATE VIEW analysis.town_pressure_density WITH (security_invoker = true) AS
WITH town AS (
    SELECT l.id AS locality_id, l.parent_id, t.code::text AS site_type_code, count(s.id) AS site_count
    FROM public.core_locality l
    CROSS JOIN public.core_sitetype t
    LEFT JOIN public.core_site s ON s.locality_id = l.id AND s.site_type_id = t.code
    WHERE l.level = 'town' AND t.kind = 'pressure'
    GROUP BY l.id, l.parent_id, t.code
), counted AS (
    SELECT locality_id, site_type_code, site_count FROM town
    UNION ALL
    SELECT parent_id, site_type_code, sum(site_count)::bigint FROM town GROUP BY parent_id, site_type_code
)
SELECT c.locality_id, l.name::text AS locality_name, l.level::text AS level, l.parent_id,
       c.site_type_code, c.site_count, l.land_area_km2,
       round(c.site_count / nullif(l.land_area_km2, 0), 4) AS per_km2
FROM counted c
JOIN public.core_locality l ON l.id = c.locality_id;

-- ---------------------------------------------------------------------------------------------
-- 5. Proximity (US-09; A-03, P-04, P-06). Straight-line distances on the spheroid, in metres.
-- ---------------------------------------------------------------------------------------------

-- Pressures within a radius of a site, nearest first. p_site_types: e.g. '{oil_gas_well,spill}'; NULL = all.
CREATE FUNCTION analysis.pressures_near(p_site_id bigint, p_radius_km numeric, p_site_types text[] DEFAULT NULL)
RETURNS TABLE (site_id bigint, site_type_code text, locality_id bigint, distance_m double precision)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    PERFORM analysis.check_radius(p_radius_km);
    RETURN QUERY
    SELECT p.id, p.site_type_id::text, p.locality_id,
           ST_Distance(p.location::geography, m.location::geography)
    FROM public.core_site m
    JOIN public.core_site p
      ON p.id <> m.id
     AND ST_DWithin(p.location::geography, m.location::geography, p_radius_km * 1000)
    JOIN public.core_sitetype t ON t.code = p.site_type_id AND t.kind = 'pressure'
    WHERE m.id = p_site_id
      AND (p_site_types IS NULL OR p.site_type_id = ANY (p_site_types))
    ORDER BY 4, 1;
END $$;

-- Pressures within a radius of a town's boundary. Pressures inside the town are 0 m away.
CREATE FUNCTION analysis.pressures_near_town(p_locality_id bigint, p_radius_km numeric, p_site_types text[] DEFAULT NULL)
RETURNS TABLE (site_id bigint, site_type_code text, locality_id bigint, distance_m double precision)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    PERFORM analysis.check_radius(p_radius_km);
    RETURN QUERY
    SELECT p.id, p.site_type_id::text, p.locality_id,
           ST_Distance(l.boundary::geography, p.location::geography)
    FROM public.core_locality l
    JOIN public.core_site p ON ST_DWithin(l.boundary::geography, p.location::geography, p_radius_km * 1000)
    JOIN public.core_sitetype t ON t.code = p.site_type_id AND t.kind = 'pressure'
    WHERE l.id = p_locality_id
      AND (p_site_types IS NULL OR p.site_type_id = ANY (p_site_types))
    ORDER BY 4, 1;
END $$;

-- The monitoring sites nearest to a site (P-06 "Nearest monitoring sites").
CREATE FUNCTION analysis.nearest_monitoring_sites(p_site_id bigint, p_limit integer DEFAULT 3)
RETURNS TABLE (site_id bigint, site_type_code text, locality_id bigint, distance_m double precision)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    IF p_limit IS NULL OR p_limit < 1 OR p_limit > 20 THEN
        RAISE EXCEPTION 'envdb: ask for 1 to 20 sites, not %', p_limit USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    SELECT s.id, s.site_type_id::text, s.locality_id,
           ST_Distance(s.location::geography, f.location::geography)
    FROM public.core_site f
    JOIN public.core_site s ON s.id <> f.id
    JOIN public.core_sitetype t ON t.code = s.site_type_id AND t.kind = 'monitoring'
    WHERE f.id = p_site_id
    ORDER BY 4, 1
    LIMIT p_limit;
END $$;

-- For each town: how many monitoring sites it has, and the nearest one (US-02 "nearest site + distance
-- if none in town"). A site inside the town is preferred and is 0 m away; otherwise the distance is from
-- the town boundary.
CREATE VIEW analysis.nearest_monitoring_site WITH (security_invoker = true) AS
SELECT l.id AS locality_id,
       (SELECT count(*) FROM public.core_site s JOIN public.core_sitetype t ON t.code = s.site_type_id
        WHERE t.kind = 'monitoring' AND s.locality_id = l.id) AS sites_in_town,
       n.site_id, n.site_locality_id, n.distance_m
FROM public.core_locality l
LEFT JOIN LATERAL (
    SELECT s.id AS site_id, s.locality_id AS site_locality_id,
           ST_Distance(l.boundary::geography, s.location::geography) AS distance_m
    FROM public.core_site s
    JOIN public.core_sitetype t ON t.code = s.site_type_id AND t.kind = 'monitoring'
    ORDER BY (s.locality_id = l.id) DESC, ST_Distance(l.boundary::geography, s.location::geography), s.id
    LIMIT 1
) n ON true
WHERE l.level = 'town';

-- ---------------------------------------------------------------------------------------------
-- 6. Summaries and trends (US-07; P-04, P-05, A-04)
-- ---------------------------------------------------------------------------------------------
CREATE VIEW analysis.monthly_summary WITH (security_invoker = true) AS
SELECT u.site_id, u.parameter_id, date_trunc('month', u.local_date::timestamp)::date AS month,
       count(*) AS n_readings, count(*) FILTER (WHERE u.status = 'provisional') AS n_provisional,
       round(avg(u.value), 6) AS mean_value, min(u.value) AS min_value, max(u.value) AS max_value
FROM analysis.usable_observation u
GROUP BY u.site_id, u.parameter_id, date_trunc('month', u.local_date::timestamp);

CREATE VIEW analysis.annual_summary WITH (security_invoker = true) AS
SELECT u.site_id, u.parameter_id, extract(year FROM u.local_date)::int AS year,
       count(*) AS n_readings, count(*) FILTER (WHERE u.status = 'provisional') AS n_provisional,
       round(avg(u.value), 6) AS mean_value, min(u.value) AS min_value, max(u.value) AS max_value
FROM analysis.usable_observation u
GROUP BY u.site_id, u.parameter_id, extract(year FROM u.local_date);

-- Two periods at one site (A-04). Readings are grouped into months or years (p_by); each period's mean is
-- the mean of its monthly or yearly means, so months with many readings do not outweigh the rest. The
-- trend is the least-squares slope through every monthly or yearly mean from the start of the earlier
-- period to the end of the later one, times 10 (per decade). change_pct is NULL when period A's mean is 0.
CREATE FUNCTION analysis.trend(p_site_id bigint, p_parameter_id bigint,
                               p_a_from date, p_a_to date, p_b_from date, p_b_to date, p_by text DEFAULT 'year')
RETURNS TABLE (period_a_mean numeric, period_a_buckets bigint, period_b_mean numeric, period_b_buckets bigint,
               change_pct numeric, slope_per_decade double precision, trend_buckets bigint)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    IF p_by IS NULL OR p_by NOT IN ('month', 'year') THEN
        RAISE EXCEPTION 'envdb: average by month or year, not %', p_by USING ERRCODE = '22023';
    END IF;
    IF p_a_from IS NULL OR p_a_to IS NULL OR p_b_from IS NULL OR p_b_to IS NULL
       OR p_a_from > p_a_to OR p_b_from > p_b_to THEN
        RAISE EXCEPTION 'envdb: each period needs a start on or before its end' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH r AS (
        SELECT u.local_date, u.value, date_trunc(p_by, u.local_date::timestamp)::date AS bucket
        FROM analysis.usable_observation u
        WHERE u.site_id = p_site_id AND u.parameter_id = p_parameter_id
          AND u.local_date BETWEEN least(p_a_from, p_b_from) AND greatest(p_a_to, p_b_to)
    ), a AS (
        SELECT round(avg(m), 6) AS mean, count(*) AS n
        FROM (SELECT avg(r.value) AS m FROM r WHERE r.local_date BETWEEN p_a_from AND p_a_to GROUP BY r.bucket) x
    ), b AS (
        SELECT round(avg(m), 6) AS mean, count(*) AS n
        FROM (SELECT avg(r.value) AS m FROM r WHERE r.local_date BETWEEN p_b_from AND p_b_to GROUP BY r.bucket) x
    ), t AS (
        SELECT regr_slope(m, x) * 10 AS slope, count(*) AS n
        FROM (SELECT avg(r.value)::float8 AS m,
                     extract(year FROM r.bucket) + (extract(month FROM r.bucket) - 1) / 12.0 AS x
              FROM r GROUP BY r.bucket) y
    )
    SELECT a.mean, a.n, b.mean, b.n,
           round((b.mean - a.mean) / nullif(a.mean, 0) * 100, 2),
           t.slope, t.n
    FROM a, b, t;
END $$;

-- ---------------------------------------------------------------------------------------------
-- 7. Streamflow against its own history (no standard exists; P-05, P-03, A-04)
--    flow_baseline: for each gage and day of the year, the 10th, 50th and 90th percentiles of daily flow
--    on days within 7 days of it (15-day window, wrapping across New Year), over every validated year on
--    record. Validated readings only, whatever the toggle says, so the band is the same for everyone.
--    A plain view, computed on demand (D51): a materialized view refreshes as its owner, who sees nothing.
-- ---------------------------------------------------------------------------------------------
CREATE VIEW analysis.flow_baseline WITH (security_invoker = true) AS
WITH daily AS (
    SELECT o.site_id, o.parameter_id, analysis.local_date(o.observed_at) AS local_date, avg(o.value)::float8 AS value
    FROM public.core_observation o
    JOIN public.core_parameter p ON p.id = o.parameter_id AND p.code = 'streamflow'
    WHERE o.status = 'validated'
    GROUP BY o.site_id, o.parameter_id, analysis.local_date(o.observed_at)
)
SELECT d.site_id, d.parameter_id,
       (analysis.day_of_year(d.local_date) - 1 + w.shift + 365) % 365 + 1 AS day_of_year,
       round(percentile_cont(0.1) WITHIN GROUP (ORDER BY d.value)::numeric, 3) AS p10,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY d.value)::numeric, 3) AS p50,
       round(percentile_cont(0.9) WITHIN GROUP (ORDER BY d.value)::numeric, 3) AS p90,
       count(*) AS n_values,
       min(extract(year FROM d.local_date))::int AS first_year,
       max(extract(year FROM d.local_date))::int AS last_year
FROM daily d
CROSS JOIN generate_series(-7, 7) AS w(shift)
GROUP BY d.site_id, d.parameter_id, (analysis.day_of_year(d.local_date) - 1 + w.shift + 365) % 365 + 1;

-- Each day's flow, classed against the band: below p10 lower than usual, above p90 higher than usual.
CREATE VIEW analysis.flow_condition WITH (security_invoker = true) AS
-- day_of_year is computed once per day here so the join to the band is on plain columns.
WITH daily AS (
    SELECT u.site_id, u.parameter_id, u.local_date, analysis.day_of_year(u.local_date) AS day_of_year,
           round(avg(u.value), 6) AS value, count(*) AS n_readings,
           CASE WHEN bool_and(u.status = 'validated') THEN 'validated' ELSE 'provisional' END AS status
    FROM analysis.usable_observation u
    JOIN public.core_parameter p ON p.id = u.parameter_id AND p.code = 'streamflow'
    GROUP BY u.site_id, u.parameter_id, u.local_date
)
SELECT d.site_id, d.parameter_id, d.local_date, d.value, d.n_readings, d.status,
       b.p10, b.p50, b.p90, b.first_year, b.last_year,
       CASE WHEN b.p10 IS NULL   THEN 'no_baseline'
            WHEN d.value < b.p10 THEN 'lower_than_usual'
            WHEN d.value > b.p90 THEN 'higher_than_usual'
            ELSE 'normal' END AS flow_class
FROM daily d
LEFT JOIN analysis.flow_baseline b
  ON b.site_id = d.site_id AND b.parameter_id = d.parameter_id AND b.day_of_year = d.day_of_year;

-- ---------------------------------------------------------------------------------------------
-- 8. Latest status per site and measure (US-02; P-03, P-06)
--    The latest reading, judged by the per-reading and daily-mean standards that applied to it (an annual
--    mean of a year in progress would mislead), else by the flow band, else 'no_standard'.
--    condition: exceeds | meets | lower_than_usual | normal | higher_than_usual | no_baseline | no_standard.
--    Two-sided standards (pH) come back as one range: lower_limit to upper_limit.
-- ---------------------------------------------------------------------------------------------
--    Shaped for the town page (a few sites at a time): a filter on locality_id is applied before the latest
--    reading is picked (locality_id leads the DISTINCT ON; each site is in exactly one town), and the two
--    LATERAL lookups run once per latest reading, so the standards and the flow band are computed only for
--    those sites (OFFSET 0 keeps the planner from flattening the second one and losing that).
CREATE VIEW analysis.town_latest_status WITH (security_invoker = true) AS
SELECT l.locality_id, l.site_id, l.parameter_id, l.observation_id, l.observed_at, l.local_date, l.value, l.status,
       j.lower_limit, j.upper_limit, j.citation,
       f.p10, f.p90, f.first_year AS baseline_first_year, f.last_year AS baseline_last_year,
       CASE WHEN j.n_standards > 0 THEN CASE WHEN j.exceeds THEN 'exceeds' ELSE 'meets' END
            WHEN f.flow_class IS NOT NULL THEN f.flow_class
            ELSE 'no_standard' END AS condition
FROM (
    SELECT DISTINCT ON (s.locality_id, u.site_id, u.parameter_id)
           s.locality_id, u.site_id, u.parameter_id, u.observation_id, u.observed_at, u.local_date, u.value, u.status
    FROM analysis.usable_observation u
    JOIN public.core_site s ON s.id = u.site_id
    ORDER BY s.locality_id, u.site_id, u.parameter_id, u.observed_at DESC, u.observation_id DESC
) l
CROSS JOIN LATERAL (
    SELECT count(*) AS n_standards, bool_or(v.exceeds) AS exceeds,
           max(v.limit_value) FILTER (WHERE v.comparator = 'min') AS lower_limit,
           min(v.limit_value) FILTER (WHERE v.comparator = 'max') AS upper_limit,
           string_agg(DISTINCT v.citation, '; ') AS citation
    FROM analysis.obs_vs_standard v
    WHERE v.site_id = l.site_id AND v.parameter_id = l.parameter_id
      AND ((v.compare_statistic = 'value' AND v.observation_id = l.observation_id)
        OR (v.compare_statistic = 'daily_mean' AND v.period_end = l.local_date))
) j
LEFT JOIN LATERAL (
    SELECT c.p10, c.p90, c.first_year, c.last_year, c.flow_class
    FROM analysis.flow_condition c
    WHERE c.site_id = l.site_id AND c.parameter_id = l.parameter_id AND c.local_date = l.local_date
    OFFSET 0
) f ON true;

-- ---------------------------------------------------------------------------------------------
-- 9. Who may use the analysis layer
--    envdb_web: through the app, under its existing policies. envdb_readonly (psql, QGIS, hand checks):
--    exactly what Public sees, fixed in its own policies (D50). It does NOT use app_role(): any session can
--    set app.user_id, so a readonly login that set an Admin's id would otherwise see what that Admin sees.
-- ---------------------------------------------------------------------------------------------
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA analysis FROM PUBLIC;
GRANT  EXECUTE ON ALL FUNCTIONS IN SCHEMA analysis TO envdb_web, envdb_readonly;
GRANT  SELECT  ON ALL TABLES    IN SCHEMA analysis TO envdb_web, envdb_readonly;

GRANT SELECT ON core_locality, core_datasource, core_unit, core_parameter, core_waterclass, core_standard,
    core_sitetype, core_qualifier, core_site, core_welldetail, core_spilldetail, core_remediationdetail,
    core_observation, core_observationqualifier TO envdb_readonly;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
        'core_sitetype', 'core_qualifier', 'core_site', 'core_welldetail', 'core_spilldetail',
        'core_remediationdetail'] LOOP
        EXECUTE format('CREATE POLICY readonly_read ON %I FOR SELECT TO envdb_readonly USING (true)', t);
    END LOOP;
END $$;
CREATE POLICY readonly_validated ON core_observation FOR SELECT TO envdb_readonly USING (status = 'validated');
CREATE POLICY readonly_read ON core_observationqualifier FOR SELECT TO envdb_readonly
    USING (EXISTS (SELECT 1 FROM core_observation o WHERE o.id = observation_id));
