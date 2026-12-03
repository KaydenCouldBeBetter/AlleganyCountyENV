"""Analyze queries (A-02 to A-05; docs/session-9-analyst-plan.md, section 3). Same rules as web/sites.py: plain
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
        return dict(zip(SUMMARY_FIELDS, cursor.fetchone(), strict=True))


def exceedance_rows(towns, parameter, start, end, limit=None, offset=0):
    """The exceedances themselves, newest first (all of them when `limit` is None, as for the export)."""
    with connection.cursor() as cursor:
        cursor.execute(ROWS_SQL, {**_filters(towns, parameter, start, end), 'limit': limit, 'offset': offset})
        return [dict(zip(ROW_FIELDS, row, strict=True)) for row in cursor.fetchall()]


def standard_measures():
    """[{id, name, unit}] for every measure some standard is written for."""
    with connection.cursor() as cursor:
        cursor.execute(MEASURES_SQL)
        return [{'id': pk, 'name': name, 'unit': unit} for pk, name, unit in cursor.fetchall()]


# --- A-03 Proximity ----------------------------------------------------------------------------------------------
# Every pressure within the radius, nearest first, with what the table says about it (DEC's codes, labelled by the
# page). analysis.pressures_near / pressures_near_town (0018) do the distances on geography and check the radius
# (0.5 to 25 km, else SQLSTATE 22023). A site known only to its town (D67) is never near a site, and counts for its
# own town only, at 0 m.
PRESSURES_SQL = """
SELECT n.site_id, n.site_type_code, s.name, s.source_site_id, s.data_source_id, s.location_precision,
       ST_Y(s.location), ST_X(s.location), l.name, l.fips, n.distance_m,
       w.api_well_number, w.well_type, w.well_status, sp.spill_number, sp.spill_date, sp.closed_date,
       sp.material_spilled, r.dec_site_number, r.classification
FROM analysis.{function}(%(origin)s, %(km)s::numeric, %(types)s::text[]) n
JOIN public.core_site s ON s.id = n.site_id
JOIN public.core_locality l ON l.id = n.locality_id
LEFT JOIN public.core_welldetail w ON w.site_id = n.site_id
LEFT JOIN public.core_spilldetail sp ON sp.site_id = n.site_id
LEFT JOIN public.core_remediationdetail r ON r.site_id = n.site_id
ORDER BY n.distance_m, n.site_id
"""
PRESSURE_FIELDS = ('site_id', 'type', 'name', 'source_site_id', 'data_source_id', 'precision', 'latitude',
                   'longitude', 'town', 'fips', 'distance_m', 'api_number', 'well_type', 'well_status', 'spill_number',
                   'spill_date', 'closed_date', 'material', 'dec_site_number', 'site_class')

# The area searched, for the map: a circle around the site, or the town grown by the radius, both on geography so
# the ring is the same distance as the search. Simplified a little (about 10 m), which no map at this scale shows.
RING_SQL = """
SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Buffer({column}::geography, %(m)s)::geometry, 0.0001), 5)::json
FROM public.{table} WHERE id = %(origin)s
"""


def pressures_near(origin_kind, origin_id, km, types):
    """[{...PRESSURE_FIELDS}] within `km` of a monitoring site (origin_kind 'site') or a town's boundary ('town'),
    nearest first. `types` is a list of pressure site-type codes. Raises the database's DataError (SQLSTATE 22023) for
    a radius outside 0.5–25 km: the page checks first, this is the last line."""
    function = 'pressures_near' if origin_kind == 'site' else 'pressures_near_town'
    with connection.cursor() as cursor:
        cursor.execute(PRESSURES_SQL.format(function=function), {'origin': origin_id, 'km': km, 'types': list(types)})
        return [dict(zip(PRESSURE_FIELDS, row, strict=True)) for row in cursor.fetchall()]


def search_ring(origin_kind, origin_id, km):
    """The searched area as a GeoJSON geometry (dict)."""
    column, table = ('location', 'core_site') if origin_kind == 'site' else ('boundary', 'core_locality')
    with connection.cursor() as cursor:
        cursor.execute(RING_SQL.format(column=column, table=table), {'origin': origin_id, 'm': float(km) * 1000})
        row = cursor.fetchone()
        return row[0] if row else None


def sources_retrieved(source_ids):
    """{data source id: local date of its last succeeded import} (public.source_last_retrieved, 0025, D81)."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT data_source_id, last_retrieved FROM public.source_last_retrieved(%s::bigint[])',
                       [sorted(source_ids)])
        return dict(cursor.fetchall())


# --- A-04 Trends -------------------------------------------------------------------------------------------------
TREND_MIN_YEARS = 3   # Kayden, Nov 30: only site and measure pairs with at least 3 years of readings are offered

# The pairs worth a trend, read as the caller (so Public counts validated years only): years with any usable reading.
TREND_PAIRS_SQL = """
SELECT a.site_id, a.parameter_id, s.name, s.site_type_id, l.name, p.code, p.name, un.symbol,
       min(a.year), max(a.year), array_agg(a.year ORDER BY a.year)
FROM analysis.annual_summary a
JOIN public.core_site s ON s.id = a.site_id
JOIN public.core_locality l ON l.id = s.locality_id
JOIN public.core_parameter p ON p.id = a.parameter_id
JOIN public.core_unit un ON un.id = p.canonical_unit_id
WHERE l.parent_id = %(county)s
GROUP BY a.site_id, a.parameter_id, s.name, s.site_type_id, l.name, p.code, p.name, un.symbol
HAVING count(*) >= %(min_years)s
ORDER BY s.name, p.name
"""
TREND_PAIR_FIELDS = ('site_id', 'parameter_id', 'site_name', 'site_type', 'town', 'measure_code', 'measure', 'unit',
                     'first_year', 'last_year', 'years')

TREND_SQL = """
SELECT period_a_mean, period_a_buckets, period_b_mean, period_b_buckets, change_pct, slope_per_decade, trend_buckets
FROM analysis.trend(%(site)s, %(parameter)s, %(a_from)s, %(a_to)s, %(b_from)s, %(b_to)s, %(by)s)
"""
TREND_FIELDS = ('a_mean', 'a_buckets', 'b_mean', 'b_buckets', 'change_pct', 'slope_per_decade', 'trend_buckets')

# The monthly or yearly means the trend is drawn through, exactly as analysis.trend groups them (the same readings,
# the same buckets, from the earlier period's start to the later period's end). x is the year as a number, with months
# as twelfths (2021.5 = July 2021), as trend() uses for its slope.
SERIES_SQL = """
SELECT date_trunc(%(by)s, u.local_date::timestamp)::date AS bucket, avg(u.value), count(*),
       count(*) FILTER (WHERE u.status = 'provisional')
FROM analysis.usable_observation u
WHERE u.site_id = %(site)s AND u.parameter_id = %(parameter)s AND u.local_date BETWEEN %(start)s AND %(end)s
GROUP BY 1 ORDER BY 1
"""

# Share of days in each flow class, per period (streamflow only; P-05's classes, D33).
FLOW_SHARES_SQL = """
SELECT CASE WHEN f.local_date BETWEEN %(a_from)s AND %(a_to)s THEN 'a' ELSE 'b' END,
       count(*) FILTER (WHERE f.flow_class = 'lower_than_usual'), count(*) FILTER (WHERE f.flow_class = 'normal'),
       count(*) FILTER (WHERE f.flow_class = 'higher_than_usual'), count(*) FILTER (WHERE f.flow_class <> 'no_baseline'),
       count(*) FILTER (WHERE f.flow_class = 'no_baseline')
FROM analysis.flow_condition f
WHERE f.site_id = %(site)s AND f.parameter_id = %(parameter)s
  AND (f.local_date BETWEEN %(a_from)s AND %(a_to)s OR f.local_date BETWEEN %(b_from)s AND %(b_to)s)
GROUP BY 1
"""


def trend_pairs(county):
    """[{...TREND_PAIR_FIELDS}] for the county: each site and measure with readings in TREND_MIN_YEARS years or more."""
    with connection.cursor() as cursor:
        cursor.execute(TREND_PAIRS_SQL, {'county': county.pk, 'min_years': TREND_MIN_YEARS})
        return [dict(zip(TREND_PAIR_FIELDS, row, strict=True)) for row in cursor.fetchall()]


def site_trend_measures(site_id):
    """Ids of the measures at one site with readings in TREND_MIN_YEARS years or more: the ones A-04 offers."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT parameter_id FROM analysis.annual_summary WHERE site_id = %s '
                       'GROUP BY parameter_id HAVING count(*) >= %s', [site_id, TREND_MIN_YEARS])
        return {row[0] for row in cursor.fetchall()}


def trend_summary(site, parameter, a_from, a_to, b_from, b_to, by):
    """analysis.trend: both period means, their bucket counts, the % change and the slope per decade."""
    with connection.cursor() as cursor:
        cursor.execute(TREND_SQL, {'site': site, 'parameter': parameter, 'a_from': a_from, 'a_to': a_to,
                                   'b_from': b_from, 'b_to': b_to, 'by': by})
        return dict(zip(TREND_FIELDS, cursor.fetchone(), strict=True))


def trend_series(site, parameter, start, end, by):
    """[{bucket, x, mean, readings, provisional}] from `start` to `end`, oldest first."""
    with connection.cursor() as cursor:
        cursor.execute(SERIES_SQL, {'site': site, 'parameter': parameter, 'start': start, 'end': end, 'by': by})
        return [{'bucket': b, 'x': b.year + (b.month - 1) / 12, 'mean': mean, 'readings': n, 'provisional': prov}
                for b, mean, n, prov in cursor.fetchall()]


def flow_class_shares(site, parameter, a_from, a_to, b_from, b_to):
    """{'a' or 'b': (lower, normal, higher, days with a class, days without one)} for a gage's streamflow."""
    with connection.cursor() as cursor:
        cursor.execute(FLOW_SHARES_SQL, {'site': site, 'parameter': parameter, 'a_from': a_from, 'a_to': a_to,
                                         'b_from': b_from, 'b_to': b_to})
        return {period: rest for period, *rest in cursor.fetchall()}


# --- A-05 Compare towns ------------------------------------------------------------------------------------------
# The measure codes (as SavedComparison.measure keeps them) and the pressure site type each one counts.
COMPARE_PRESSURES = {'oil_gas_wells': 'oil_gas_well', 'spills': 'spill', 'cleanup_sites': 'remediation_site'}

# Pressures from analysis.town_pressure_density, which counts sites known only to their town (D67), and monitoring
# sites from the site table, for every town of the county.
COMPARE_SQL = """
SELECT t.id, t.land_area_km2, d.site_type_code, d.site_count,
       (SELECT count(*) FROM public.core_site s JOIN public.core_sitetype st ON st.code = s.site_type_id
        WHERE s.locality_id = t.id AND st.kind = 'monitoring')
FROM public.core_locality t
LEFT JOIN analysis.town_pressure_density d ON d.locality_id = t.id
WHERE t.parent_id = %(county)s AND t.level = 'town'
"""

# Every source behind the numbers: the sites counted (the monitoring sites and, for a pressure measure, its sites).
COMPARE_SOURCES_SQL = """
SELECT DISTINCT s.data_source_id
FROM public.core_site s
JOIN public.core_sitetype st ON st.code = s.site_type_id
JOIN public.core_locality t ON t.id = s.locality_id
WHERE t.parent_id = %(county)s AND (st.kind = 'monitoring' OR st.code = %(type)s)
"""


def compare_counts(county, towns, start, end):
    """([a row per town in `towns`, in that order], the county's row). Each row: town, area (km²), the count of each
    pressure measure, monitoring_sites, and exceedances between `start` and `end`, which are exceedance_summary's, so
    they match A-02 for the same filters. The county row adds up all its towns."""
    found = {}
    with connection.cursor() as cursor:
        cursor.execute(COMPARE_SQL, {'county': county.pk})
        for town_id, area, type_code, count, monitoring in cursor.fetchall():
            row = found.setdefault(town_id, {'area': area, 'monitoring_sites': monitoring,
                                             **{code: 0 for code in COMPARE_PRESSURES}})
            for code, site_type in COMPARE_PRESSURES.items():
                if site_type == type_code:
                    row[code] = count
    rows = [{'town': town, **found[town.pk],
             'exceedances': exceedance_summary([town.pk], None, start, end)['exceedances']} for town in towns]
    total = {'town': county, 'area': county.land_area_km2,
             'exceedances': exceedance_summary(list(found), None, start, end)['exceedances']}
    for key in (*COMPARE_PRESSURES, 'monitoring_sites'):
        total[key] = sum(row[key] for row in found.values())
    return rows, total


def compare_source_ids(county, measure):
    """Ids of the data sources behind the site counts for `measure`."""
    with connection.cursor() as cursor:
        cursor.execute(COMPARE_SOURCES_SQL, {'county': county.pk, 'type': COMPARE_PRESSURES.get(measure)})
        return {row[0] for row in cursor.fetchall()}
