-- Censored readings against standards (D76; docs/session-6-water-quality-plan.md section 4; W-1).
--
-- A reading flagged '<' is a bound, not a measurement: "< 1" means somewhere below 1 (a non-detect stored as its
-- detection limit, D70). '>' means somewhere above it (USGS GREATERTHAN). Comparing the bound as if it were the
-- value would call a non-detect with a high detection limit an exceedance. The verdict is therefore:
--
--     reading   max limit L                                  min limit L
--     plain     v > L exceeds, else meets                    v < L exceeds, else meets      (unchanged)
--     < v       v <= L meets, else not_determinable          v <= L exceeds, else not_determinable
--     > v       v >= L exceeds, else not_determinable        v >= L meets, else not_determinable
--
-- A daily or annual mean with censored readings in it is '<' when they are all '<', '>' when all '>', else '<>'
-- (both flags: never decidable). The bound is used in the mean, which then bounds the true mean the same way.
--
-- Changed in place (CREATE OR REPLACE, new columns last), so column order, grants and dependants stay:
--   obs_vs_standard   + censored, verdict; exceeds = (verdict = 'exceeds'); difference and ratio are NULL for
--                       censored rows (a distance from a bound is not a distance from the value)
--   exceedance        + censored (A-02 shows "> 7,560"); still exactly the rows where exceeds is true
--   town_latest_status + censored; condition gains 'not_determinable'
-- usable_observation is left alone on purpose: the summaries, trends and flow views read it, and they are out of
-- scope here (plan section 4).

-- The censoring flag of each flagged reading: '<', '>' or '<>' (both, contradictory). Readings without either flag
-- have no row (plain values). Reads core_observationqualifier under the caller's row-level security, which shows a
-- reading's flags to whoever may see the reading (0009 read_follows_observation, 0011 readonly_read), so every role
-- gets the same verdict.
-- A view joined once, not a function called per reading: flagged readings are few, so this is a small hash join.
-- (A per-reading function took the 2-town exceedance list on the timing data from 62 ms to 456 ms; an inlined
-- EXISTS version to over 1 s.)
CREATE VIEW analysis.censored_observation WITH (security_invoker = true) AS
SELECT oq.observation_id,
       CASE WHEN bool_or(q.code = '<') AND bool_or(q.code = '>') THEN '<>'
            WHEN bool_or(q.code = '<') THEN '<'
            ELSE '>' END AS censored
FROM public.core_observationqualifier oq
JOIN public.core_qualifier q ON q.id = oq.qualifier_id
WHERE q.code IN ('<', '>')
GROUP BY oq.observation_id;

-- ---------------------------------------------------------------------------------------------
-- Readings against standards: as 0011 section 3, plus the censoring of each reading or mean.
-- ---------------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW analysis.obs_vs_standard WITH (security_invoker = true) AS
WITH wanted AS (      -- only aggregate the (parameter, statistic) pairs some standard asks for
    SELECT DISTINCT s.parameter_id, s.compare_statistic::text AS compare_statistic FROM public.core_standard s
), flagged AS NOT MATERIALIZED (
    -- Each usable reading of a wanted parameter, with its censoring flag. Used three times, which would make
    -- PostgreSQL compute it once for every reading; NOT MATERIALIZED keeps a caller's site filter (the town page)
    -- reaching down to the readings, as in 0011.
    SELECT u.*, c.censored
    FROM analysis.usable_observation u
    LEFT JOIN analysis.censored_observation c ON c.observation_id = u.observation_id
    WHERE EXISTS (SELECT 1 FROM wanted w WHERE w.parameter_id = u.parameter_id)
), reading AS (
    SELECT 'value'::text AS compare_statistic, u.observation_id, u.site_id, u.parameter_id,
           u.local_date AS period_start, u.local_date AS period_end, u.observed_at, u.value,
           1::bigint AS n_readings, u.status, u.censored
    FROM flagged u
    WHERE EXISTS (SELECT 1 FROM wanted w WHERE w.parameter_id = u.parameter_id AND w.compare_statistic = 'value')
    UNION ALL
    SELECT 'daily_mean', NULL, u.site_id, u.parameter_id, u.local_date, u.local_date, max(u.observed_at),
           round(avg(u.value), 6), count(*),
           CASE WHEN bool_and(u.status = 'validated') THEN 'validated' ELSE 'provisional' END,
           CASE WHEN count(u.censored) = 0 THEN NULL
                WHEN bool_and(u.censored IS NULL OR u.censored = '<') THEN '<'
                WHEN bool_and(u.censored IS NULL OR u.censored = '>') THEN '>'
                ELSE '<>' END
    FROM flagged u
    WHERE EXISTS (SELECT 1 FROM wanted w WHERE w.parameter_id = u.parameter_id AND w.compare_statistic = 'daily_mean')
    GROUP BY u.site_id, u.parameter_id, u.local_date
    UNION ALL
    SELECT 'annual_mean', NULL, u.site_id, u.parameter_id,
           date_trunc('year', u.local_date::timestamp)::date,
           (date_trunc('year', u.local_date::timestamp) + interval '1 year' - interval '1 day')::date,
           max(u.observed_at), round(avg(u.value), 6), count(*),
           CASE WHEN bool_and(u.status = 'validated') THEN 'validated' ELSE 'provisional' END,
           CASE WHEN count(u.censored) = 0 THEN NULL
                WHEN bool_and(u.censored IS NULL OR u.censored = '<') THEN '<'
                WHEN bool_and(u.censored IS NULL OR u.censored = '>') THEN '>'
                ELSE '<>' END
    FROM flagged u
    WHERE EXISTS (SELECT 1 FROM wanted w WHERE w.parameter_id = u.parameter_id AND w.compare_statistic = 'annual_mean')
    GROUP BY u.site_id, u.parameter_id, date_trunc('year', u.local_date::timestamp)
), judged AS (
    SELECT r.*, si.locality_id, st.id AS standard_id, st.comparator::text AS comparator, st.limit_value,
           st.averaging_period::text AS averaging_period, st.water_class_id AS standard_water_class_id,
           st.citation::text AS citation,
           CASE
             WHEN r.censored IS NULL THEN
               CASE WHEN CASE st.comparator WHEN 'max' THEN r.value > st.limit_value ELSE r.value < st.limit_value END
                    THEN 'exceeds' ELSE 'meets' END
             WHEN r.censored = '<' THEN
               CASE WHEN r.value <= st.limit_value THEN CASE st.comparator WHEN 'max' THEN 'meets' ELSE 'exceeds' END
                    ELSE 'not_determinable' END
             WHEN r.censored = '>' THEN
               CASE WHEN r.value >= st.limit_value THEN CASE st.comparator WHEN 'max' THEN 'exceeds' ELSE 'meets' END
                    ELSE 'not_determinable' END
             ELSE 'not_determinable'
           END AS verdict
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
                  AND d.on_date BETWEEN sp.effective_from AND coalesce(sp.effective_to, 'infinity'))))
)
SELECT j.compare_statistic, j.observation_id, j.site_id, j.locality_id, j.parameter_id,
       j.period_start, j.period_end, j.observed_at, j.value, j.n_readings, j.status,
       j.standard_id, j.comparator, j.limit_value, j.averaging_period, j.standard_water_class_id, j.citation,
       j.verdict = 'exceeds' AS exceeds,
       CASE WHEN j.censored IS NULL THEN j.value - j.limit_value END AS difference,
       CASE WHEN j.censored IS NULL AND j.comparator = 'max' AND j.limit_value > 0
            THEN round(j.value / j.limit_value, 3) END AS ratio,
       j.censored, j.verdict
FROM judged j;

-- Readings certainly beyond their standard (unchanged rule: exceeds is true), now with their censoring flag.
CREATE OR REPLACE VIEW analysis.exceedance WITH (security_invoker = true) AS
SELECT v.compare_statistic, v.observation_id, v.site_id, v.locality_id, v.parameter_id,
       v.period_start, v.period_end, v.observed_at, v.value, v.n_readings, v.status,
       v.standard_id, v.comparator, v.limit_value, v.averaging_period, v.standard_water_class_id, v.citation,
       v.difference, v.ratio, v.censored
FROM analysis.obs_vs_standard v
WHERE v.exceeds;

-- ---------------------------------------------------------------------------------------------
-- Latest status per site and measure: as 0011 section 8, plus the reading's censoring flag and the
-- not_determinable condition. A certain exceedance of any applicable standard still wins.
-- ---------------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW analysis.town_latest_status WITH (security_invoker = true) AS
SELECT l.locality_id, l.site_id, l.parameter_id, l.observation_id, l.observed_at, l.local_date, l.value, l.status,
       j.lower_limit, j.upper_limit, j.citation,
       f.p10, f.p90, f.first_year AS baseline_first_year, f.last_year AS baseline_last_year,
       CASE WHEN j.n_standards > 0 THEN CASE WHEN j.exceeds THEN 'exceeds'
                                             WHEN j.undecided THEN 'not_determinable'
                                             ELSE 'meets' END
            WHEN f.flow_class IS NOT NULL THEN f.flow_class
            ELSE 'no_standard' END AS condition,
       c.censored
FROM (
    SELECT DISTINCT ON (s.locality_id, u.site_id, u.parameter_id)
           s.locality_id, u.site_id, u.parameter_id, u.observation_id, u.observed_at, u.local_date, u.value, u.status
    FROM analysis.usable_observation u
    JOIN public.core_site s ON s.id = u.site_id
    ORDER BY s.locality_id, u.site_id, u.parameter_id, u.observed_at DESC, u.observation_id DESC
) l
CROSS JOIN LATERAL (
    SELECT count(*) AS n_standards, bool_or(v.exceeds) AS exceeds,
           bool_or(v.verdict = 'not_determinable') AS undecided,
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
) f ON true
LEFT JOIN analysis.censored_observation c ON c.observation_id = l.observation_id;
