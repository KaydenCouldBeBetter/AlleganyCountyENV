-- Reverse of 0023_censored_comparisons.sql: back to the 0011 definitions, verbatim below.
-- CREATE OR REPLACE cannot remove columns, so the three views are dropped (dependants first) and recreated.
-- The analysis schema's default privileges (db/init/sql/database.sql) give the recreated views the same grants;
-- the GRANT repeats 0011's for databases set up without them.

DROP VIEW analysis.town_latest_status;
DROP VIEW analysis.exceedance;
DROP VIEW analysis.obs_vs_standard;
DROP VIEW analysis.censored_observation;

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

GRANT SELECT ON analysis.obs_vs_standard, analysis.exceedance, analysis.town_latest_status TO envdb_web, envdb_readonly;
