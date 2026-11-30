"""Analyze queries (A-02 to A-04; docs/session-9-analyst-plan.md, section 3). Same rules as web/sites.py: plain
parameterized SQL, run as envdb_web inside the request's transaction, so row-level security decides what each user
sees. Readings come through the analysis views (docs/analysis.md), which use provisional readings only when
web.views.include_provisional has switched them on for an Analyst and above (D46/D52)."""
from django.db import connection

# --- A-02 Exceedances --------------------------------------------------------------------------------------------
# Which rows a filter keeps, shared by the rows, the totals and the export so they always agree: the towns, the
# measure (or every measure), and a comparison period that overlaps the dates (a reading or a daily mean is one day;
# an annual mean is its calendar year).
EXCEEDANCE_FILTER = """
      v.locality_id = ANY(%(towns)s)
  AND (%(parameter)s::bigint IS NULL OR v.parameter_id = %(parameter)s::bigint)
  AND v.period_end >= %(start)s AND v.period_start <= %(end)s
"""

# The tiles. "Readings checked" counts distinct readings or means, not (reading, standard) pairs, so a pH reading
# checked against both ends of its range counts once (docs/analysis.md: the A-02 count).
SUMMARY_SQL = f"""
SELECT count(DISTINCT (v.compare_statistic, v.site_id, v.parameter_id, v.period_start, v.observation_id)),
       count(*) FILTER (WHERE v.exceeds),
       count(DISTINCT v.site_id) FILTER (WHERE v.exceeds),
       count(DISTINCT v.parameter_id) FILTER (WHERE v.exceeds),
       count(*) FILTER (WHERE v.exceeds AND v.status = 'provisional')
FROM analysis.obs_vs_standard v
WHERE {EXCEEDANCE_FILTER}
"""
SUMMARY_FIELDS = ('checked', 'exceedances', 'sites', 'measures', 'provisional')

# The rows, newest first. The standard's water class is the one the standard is written for (NULL: all classes).
# other_limit is the other end of a two-sided standard (pH 6.5–8.5): the standard for the same measure, statistic,
# class and averaging period with the other comparator, in force on the same day, so the table can say "Range".
ROWS_SQL = f"""
SELECT v.compare_statistic, v.observation_id, v.site_id, s.name, s.source_site_id, s.site_type_id,
       s.data_source_id, l.name, l.fips, p.code, p.name, u.symbol, v.period_start, v.period_end, v.value,
       v.n_readings, v.status, v.comparator, v.limit_value, other.limit_value, v.citation, wc.code, v.difference,
       v.ratio, v.censored, o.data_source_id, o.source_record_id, o.import_run_id
FROM analysis.exceedance v
JOIN public.core_site s ON s.id = v.site_id
JOIN public.core_locality l ON l.id = v.locality_id
JOIN public.core_parameter p ON p.id = v.parameter_id
JOIN public.core_unit u ON u.id = p.canonical_unit_id
LEFT JOIN public.core_waterclass wc ON wc.id = v.standard_water_class_id
LEFT JOIN public.core_observation o ON o.id = v.observation_id
LEFT JOIN LATERAL (
    SELECT st.limit_value FROM public.core_standard st
    WHERE st.parameter_id = v.parameter_id AND st.compare_statistic = v.compare_statistic
      AND st.water_class_id IS NOT DISTINCT FROM v.standard_water_class_id
      AND st.averaging_period = v.averaging_period AND st.comparator <> v.comparator
      AND v.period_end BETWEEN st.effective_from AND coalesce(st.effective_to, 'infinity')
    LIMIT 1
) other ON true
WHERE {EXCEEDANCE_FILTER}
ORDER BY v.period_end DESC, v.observed_at DESC, s.name, p.name, v.comparator, v.compare_statistic
LIMIT %(limit)s OFFSET %(offset)s
"""
ROW_FIELDS = ('statistic', 'observation_id', 'site_id', 'site_name', 'source_site_id', 'site_type',
              'site_data_source_id', 'town', 'fips', 'measure_code', 'measure', 'unit', 'period_start', 'period_end',
              'value', 'n_readings', 'status', 'comparator', 'limit', 'other_limit', 'citation', 'water_class',
              'difference', 'ratio', 'censored', 'data_source_id', 'source_record_id', 'import_run_id')

# The measures a standard is written for, for the Measure filter.
MEASURES_SQL = """
SELECT p.id, p.name, u.symbol
FROM public.core_parameter p JOIN public.core_unit u ON u.id = p.canonical_unit_id
WHERE EXISTS (SELECT 1 FROM public.core_standard st WHERE st.parameter_id = p.id)
ORDER BY p.name
"""


def _filters(towns, parameter, start, end):
    return {'towns': list(towns), 'parameter': parameter, 'start': start, 'end': end}


def exceedance_summary(towns, parameter, start, end):
    """Totals for the tiles: readings checked, exceedances, sites and measures with one, and how many are
    provisional. `towns` are locality ids; `parameter` an id or None for every measure; dates are local, inclusive."""
    with connection.cursor() as cursor:
        cursor.execute(SUMMARY_SQL, _filters(towns, parameter, start, end))
        return dict(zip(SUMMARY_FIELDS, cursor.fetchone()))


def exceedance_rows(towns, parameter, start, end, limit=None, offset=0):
    """The exceedances themselves, newest first (all of them when `limit` is None, as for the export)."""
    with connection.cursor() as cursor:
        cursor.execute(ROWS_SQL, {**_filters(towns, parameter, start, end), 'limit': limit, 'offset': offset})
        return [dict(zip(ROW_FIELDS, row)) for row in cursor.fetchall()]


def standard_measures():
    """[{id, name, unit}] for every measure some standard is written for."""
    with connection.cursor() as cursor:
        cursor.execute(MEASURES_SQL)
        return [{'id': pk, 'name': name, 'unit': unit} for pk, name, unit in cursor.fetchall()]
