"""Site pages (P-04, P-05, P-06; docs/session-7-site-pages-plan.md). Every query runs as envdb_web inside the
request's transaction, so row-level security applies. Readings are counted through analysis.usable_observation, so a
page counts exactly what it shows: validated readings, plus provisional ones only when an Analyst turns them on
(D46)."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import ObjectDoesNotExist
from django.db import connection

from core.importers.dec_remediation import PROGRAM_TYPES, SITE_CLASSES
from core.importers.dec_wells import WELL_STATUSES, WELL_TYPES
from core.models import Site

from .analyze import sources_retrieved
from .display import MAP_LAYERS, format_number, in_sentence, reading_display, site_display_name
from .queries import LIVE_DAYS, town_status

LABELS = {code: legend for code, _panel, legend, _group in MAP_LAYERS}             # 'stream_gage' -> 'Stream gage'
PLURALS = {code: panel.lower() for code, panel, _legend, _group in MAP_LAYERS}    # 'spill' -> 'spills'
NEAR_KM = 2   # "Pressures within 2 km" (P-04)


def agency_code(source_site_id):
    """The agency's own site number ('USGS-04221000' -> 'USGS 04221000'), only where it reads as one. Other
    providers' ids are long internal keys ('CHESAPEAKEMONITORINGCOOP-CMC.CSI.…'); those give ''."""
    agency, _, number = source_site_id.partition('-')
    return f'{agency} {number}' if agency == 'USGS' and number.isdigit() else ''


def site_code(site):
    """agency_code for a site, for the header; the full id is shown under About."""
    return agency_code(site.source_site_id)


def coordinates(point):
    """Point(-77.9364, 42.1178) -> '42.1178° N, 77.9364° W'."""
    lat, lon = point.y, point.x
    return f'{abs(lat):.4f}° {"N" if lat >= 0 else "S"}, {abs(lon):.4f}° {"E" if lon >= 0 else "W"}'


def site_measures(site):
    """The measures this site has usable readings for, by name: [{id, code, name, unit, count, first, last,
    has_standard}]; has_standard is true when the measure has a standard in any class (D83)."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT p.id, p.code, p.name, un.symbol, count(*), min(u.local_date), max(u.local_date),
                   EXISTS (SELECT 1 FROM core_standard st WHERE st.parameter_id = p.id)
            FROM analysis.usable_observation u
            JOIN core_parameter p ON p.id = u.parameter_id
            JOIN core_unit un ON un.id = p.canonical_unit_id
            WHERE u.site_id = %s
            GROUP BY p.id, p.code, p.name, un.symbol
            ORDER BY p.name""", [site.pk])
        fields = ('id', 'code', 'name', 'unit', 'count', 'first', 'last', 'has_standard')
        return [dict(zip(fields, row, strict=True)) for row in cursor.fetchall()]


def source_retrieved(site):
    """The local date the site's source was last imported successfully (public.source_last_retrieved, 0025, D81),
    or None."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT last_retrieved FROM public.source_last_retrieved(%s::bigint[])', [[site.data_source_id]])
        row = cursor.fetchone()
    return row[0] if row else None


def site_header(site):
    """Everything the header and 'About this site' show: type, code, tidied name, retrieval date of the source
    (public.source_last_retrieved, 0025), Live (public.series_last_reported, D62), measures and reading counts."""
    retrieved = source_retrieved(site)
    with connection.cursor() as cursor:
        cursor.execute("SELECT max(last_reported), (now() AT TIME ZONE 'America/New_York')::date "
                       'FROM public.series_last_reported(%s::bigint[])', [[site.pk]])
        last_reported, today = cursor.fetchone()
    measures = site_measures(site)
    return {
        'type_label': LABELS.get(site.site_type_id, site.site_type.name),
        'code': site_code(site),
        'name': site_display_name(site.name),
        'retrieved': retrieved,
        'live': last_reported is not None and (today - last_reported).days <= LIVE_DAYS,
        'coordinates': coordinates(site.location),
        'measures': measures,
        'readings': sum(m['count'] for m in measures),
        'readings_text': format_number(sum(m['count'] for m in measures)),
        'first_year': min((m['first'] for m in measures), default=None),
        'last_year': max((m['last'] for m in measures), default=None),
    }


# --- Measure and period (D79; docs/session-7-site-pages-plan.md step 3) -----------------------------------------

EASTERN = ZoneInfo('America/New_York')
FIRST_DAY = date(2016, 1, 1)   # observations 2016–present (D18)
PERIODS = [('12m', 'Last 12 months'), ('5y', 'Last 5 years'), ('all', 'Since 2016')]
DAILY_MIN_READINGS = 30        # a daily series has at least this many readings,
DAILY_MIN_SHARE = 0.5          # on at least this share of the days from its first reading to its last


def years_before(day, years):
    """The same calendar day `years` earlier; Feb 29 becomes Feb 28 in a year without one."""
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def is_daily(measure):
    """True for a measure read (nearly) every day, such as USGS daily values; False for sampled measures, read a few
    times a year. Judged from the readings, not the site type: Ag-261 (daily) and the WQP wells (sampled) are both
    groundwater wells."""
    span = (measure['last'] - measure['first']).days + 1
    return measure['count'] >= DAILY_MIN_READINGS and measure['count'] >= DAILY_MIN_SHARE * span


def exceedance_dates(site):
    """{parameter code: local date of the latest reading beyond a standard} for this site, as the caller may see
    (analysis.exceedance runs under RLS: Public counts validated readings only)."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT p.code, max(e.period_end)
            FROM analysis.exceedance e JOIN core_parameter p ON p.id = e.parameter_id
            WHERE e.site_id = %s
            GROUP BY p.code""", [site.pk])
        return dict(cursor.fetchall())


def default_measure(measures, exceeded):
    """The measure with the most recent exceedance, else the one with the most readings (then by name)."""
    with_exceedance = [m for m in measures if m['code'] in exceeded]
    if with_exceedance:
        return max(with_exceedance, key=lambda m: exceeded[m['code']])
    return min(measures, key=lambda m: (-m['count'], m['name']))


def site_selection(site, measures, params, today=None):
    """The measure and period the page shows, from ?measure=<code>&period=<12m|5y|all>. Unknown or missing values
    fall back to the defaults, so an old link still opens. Returns None when the site has no readings to show.

    {measures: [... with 'selected'], periods: [{code, label, selected}], measure, period, period_label, daily,
     start, end} — start and end are local dates, both inclusive."""
    if not measures:
        return None
    by_code = {m['code']: m for m in measures}
    measure = by_code.get(params.get('measure')) or default_measure(measures, exceedance_dates(site))
    daily = is_daily(measure)
    labels = dict(PERIODS)
    period = params.get('period') if params.get('period') in labels else ('12m' if daily else 'all')
    end = today or datetime.now(EASTERN).date()
    start = {'12m': years_before(end, 1), '5y': years_before(end, 5), 'all': FIRST_DAY}[period]
    return {
        'measures': [{**m, 'selected': m is measure} for m in measures],
        'periods': [{'code': code, 'label': label, 'selected': code == period} for code, label in PERIODS],
        'measure': measure, 'period': period, 'period_label': labels[period], 'daily': daily,
        'start': start, 'end': end,
    }


# --- Readings and standards for one measure and period (step 3d) ------------------------------------------------

# Every usable reading in the period, with the verdict town_latest_status would give it (0023): judged against each
# per-reading standard and the daily-mean standard for its local day; a certain exceedance wins, then "can't
# compare", else "meets"; no standard at all gives NULL. Verdicts and flags are gathered once for the period and
# joined, not looked up per reading, so a 10-year daily series stays one pass. Annual means are left out: a year in
# progress would mislead (docs/analysis.md section 5).
READINGS_SQL = """
WITH r AS (
    SELECT u.observation_id, u.observed_at, u.local_date, u.value, u.status
    FROM analysis.usable_observation u
    WHERE u.site_id = %(site)s AND u.parameter_id = %(parameter)s AND u.local_date BETWEEN %(start)s AND %(end)s
), v AS (
    SELECT o.compare_statistic, o.observation_id, o.period_end, o.exceeds, o.verdict
    FROM analysis.obs_vs_standard o
    WHERE o.site_id = %(site)s AND o.parameter_id = %(parameter)s AND o.compare_statistic IN ('value', 'daily_mean')
      AND o.period_end BETWEEN %(start)s AND %(end)s
), judged AS (
    SELECT r.observation_id, count(v.compare_statistic) AS n_standards, bool_or(v.exceeds) AS exceeds,
           bool_or(v.verdict = 'not_determinable') AS undecided
    FROM r JOIN v ON (v.compare_statistic = 'value' AND v.observation_id = r.observation_id)
                  OR (v.compare_statistic = 'daily_mean' AND v.period_end = r.local_date)
    GROUP BY r.observation_id
), flags AS (
    SELECT oq.observation_id, array_agg(q.code ORDER BY q.code) AS codes
    FROM public.core_observationqualifier oq JOIN public.core_qualifier q ON q.id = oq.qualifier_id
    WHERE oq.observation_id IN (SELECT observation_id FROM r)
    GROUP BY oq.observation_id
)
SELECT r.observation_id, (r.observed_at AT TIME ZONE 'America/New_York') AS local_time, r.local_date, r.value,
       r.status, c.censored, coalesce(f.codes, '{}'),
       CASE WHEN j.n_standards > 0 THEN CASE WHEN j.exceeds THEN 'exceeds'
                                             WHEN j.undecided THEN 'not_determinable'
                                             ELSE 'meets' END END
FROM r
LEFT JOIN judged j ON j.observation_id = r.observation_id
LEFT JOIN analysis.censored_observation c ON c.observation_id = r.observation_id
LEFT JOIN flags f ON f.observation_id = r.observation_id
ORDER BY r.observed_at, r.observation_id
"""
READING_FIELDS = ('observation_id', 'local_time', 'local_date', 'value', 'status', 'censored', 'flags', 'verdict')


def site_readings(site, measure, start, end):
    """Readings of `measure` (a site_measures row) from `start` to `end` (local dates, inclusive), oldest first, as
    the caller may use them (analysis.usable_observation: validated, plus provisional only when an Analyst turned the
    toggle on, D46/D52; RLS still decides). verdict is exceeds, meets, not_determinable, or None (no standard)."""
    with connection.cursor() as cursor:
        cursor.execute(READINGS_SQL, {'site': site.pk, 'parameter': measure['id'], 'start': start, 'end': end})
        return [dict(zip(READING_FIELDS, row, strict=True)) for row in cursor.fetchall()]


# The standards that applied at this site during the period, for the chart's lines and legend: same parameter, per
# reading or daily mean, in force on some day of the period, for the site's class, or for all classes unless a
# class-specific one has the same comparator and averaging period (D49). A site without a class gets only the
# all-classes standards (none are seeded: D74).
STANDARDS_SQL = """
SELECT st.comparator, st.limit_value, st.compare_statistic, st.averaging_period, st.citation,
       st.effective_from, st.effective_to
FROM public.core_standard st
WHERE st.parameter_id = %(parameter)s AND st.compare_statistic IN ('value', 'daily_mean')
  AND st.effective_from <= %(end)s AND coalesce(st.effective_to, 'infinity'::date) >= %(start)s
  AND (st.water_class_id = %(class)s
       OR (st.water_class_id IS NULL AND NOT EXISTS (
           SELECT 1 FROM public.core_standard x
           WHERE x.parameter_id = st.parameter_id AND x.comparator = st.comparator
             AND x.averaging_period = st.averaging_period AND x.water_class_id = %(class)s)))
ORDER BY st.comparator DESC, st.compare_statistic DESC, st.effective_from
"""
STANDARD_FIELDS = ('comparator', 'limit_value', 'compare_statistic', 'averaging_period', 'citation',
                   'effective_from', 'effective_to')


def site_standards(site, measure, start, end):
    """Standards for `measure` at this site in force on any day from `start` to `end`: min before max, per reading
    before daily mean, oldest first."""
    with connection.cursor() as cursor:
        cursor.execute(STANDARDS_SQL, {'parameter': measure['id'], 'class': site.water_class_id,
                                       'start': start, 'end': end})
        return [dict(zip(STANDARD_FIELDS, row, strict=True)) for row in cursor.fetchall()]


# --- Stream gage (P-05, step 4) ---------------------------------------------------------------------------------

FLOW_CLASSES = ('lower_than_usual', 'normal', 'higher_than_usual', 'no_baseline')   # analysis.flow_condition
FLOW_WORDS = {'lower_than_usual': 'Lower than usual', 'normal': 'Normal', 'higher_than_usual': 'Higher than usual'}


def part_of_month(day):
    """date(2026, 9, 30) -> 'late September' (days 1–10 early, 11–20 mid, 21 on late), as P-05 words it."""
    return f'{"early" if day.day <= 10 else "mid" if day.day <= 20 else "late"} {day:%B}'


def latest_flow(latest_rows):
    """The P-05 'Latest daily flow' box, from the Latest results row judged against the gage's typical range (only
    streamflow has one: analysis.flow_baseline). None when the site has no such row.
    Returns {row, class_text, condition, p10, p90, first_year, last_year}."""
    row = next((r for r in latest_rows if r['condition'] in FLOW_CLASSES), None)
    if row is None:
        return None
    if row['condition'] == 'no_baseline':
        class_text = 'No typical range yet'
    else:
        class_text = f'{FLOW_WORDS[row["condition"]]} for {part_of_month(row["date"])}'
    return {'row': row, 'class_text': class_text, 'condition': row['condition'],
            'p10': format_number(row['p10']), 'p90': format_number(row['p90']),
            'first_year': row['baseline_first_year'], 'last_year': row['baseline_last_year']}


def flow_classes(site, measure, start, end):
    """{local date: (flow class, p10, p90)} for the measure's days in the period (analysis.flow_condition, streamflow
    only; the band is built from validated readings, the same for everyone, D51). Empty for any other measure."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT local_date, flow_class, p10, p90 FROM analysis.flow_condition
            WHERE site_id = %s AND parameter_id = %s AND local_date BETWEEN %s AND %s""",
                       [site.pk, measure['id'], start, end])
        return {day: (flow_class, p10, p90) for day, flow_class, p10, p90 in cursor.fetchall()}


# --- The readings table (step 3e) --------------------------------------------------------------------------------

PAGE_SIZE = 400        # rows per page: a year of daily values fits on one (plan section 2)
CHART_MIN_READINGS = 3  # fewer readings in the period: a sentence instead of a chart (Kayden, Nov 25)
NUMBER_WORDS = {1: 'one', 2: 'two'}


def qualifier_meanings():
    """{flag code: meaning} from core_qualifier (reference data, readable by everyone)."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT code, meaning FROM core_qualifier')
        return dict(cursor.fetchall())


def _page_url(params, page):
    query = params.copy()
    if page == 1:
        query.pop('page', None)
    else:
        query['page'] = page
    return f'?{query.urlencode()}' if query else '?'


def pager(params, total, page_size=None):
    """The page of a long table (?page=N; anything else is page 1) and the design system's Pager: first and last
    page, the current one and its neighbours, gaps between. Returns {page, first, last, total, pages, previous,
    next}; pages and the links are empty when everything fits on one page."""
    page_size = page_size or PAGE_SIZE
    count = max(1, -(-total // page_size))
    try:
        page = min(max(int(params.get('page', 1)), 1), count)
    except ValueError:
        page = 1
    shown = sorted({1, count, page - 1, page, page + 1} & set(range(1, count + 1)))
    pages, previous = [], 0
    for number in shown:
        if number - previous > 1:
            pages.append({'gap': True})
        pages.append({'number': number, 'url': _page_url(params, number), 'current': number == page})
        previous = number
    return {
        'page': page, 'first': (page - 1) * page_size, 'last': min(page * page_size, total), 'total': total,
        'pages': pages if count > 1 else [],
        'previous': _page_url(params, page - 1) if page > 1 else None,
        'next': _page_url(params, page + 1) if page < count else None,
    }


def readings_table(site, selection, params):
    """Everything the readings panel shows for the chosen measure and period: the rows of the current page, newest
    first, with their wording (web.display.reading_display); the pager; 'few' (1 or 2 readings: a sentence instead
    of a chart, with their dates); and the links of the empty state."""
    measure = {**selection['measure'], 'unclassified': site.water_class_id is None}
    readings = site_readings(site, measure, selection['start'], selection['end'])
    meanings = qualifier_meanings() if readings else {}
    # Stream gage (P-05): streamflow has no standard; each day is compared with the gage's typical range instead.
    classes = flow_classes(site, measure, selection['start'], selection['end']) if readings else {}
    for r in readings if classes else ():
        r['verdict'] = classes.get(r['local_date'], ('no_baseline',))[0]
    newest_first = readings[::-1]
    pages = pager(params, len(readings))
    rows = [reading_display(r, measure, selection['daily'], meanings)
            for r in newest_first[pages['first']:pages['last']]]
    count = len(readings)
    empty_links = []
    if not readings:
        if selection['period'] != 'all':
            query = params.copy()
            query['period'] = 'all'
            query.pop('page', None)
            empty_links.append({'url': f'?{query.urlencode()}', 'text': f'Show 2016–{selection["end"].year}'})
        empty_links.append({'url': '?', 'text': 'Back to the default view'})
    return {
        'measure_words': in_sentence(measure['name']),
        'unit': measure['unit'],
        'count': count,
        'count_text': format_number(count),
        'provisional_count': sum(1 for r in readings if r['status'] == 'provisional'),   # only with the toggle on
        'gage': bool(classes),
        'rows': rows,
        'pager': pages,
        'few': ({'words': NUMBER_WORDS[count], 'dates': [r['local_date'] for r in readings]}
                if 0 < count < CHART_MIN_READINGS else None),
        'empty_links': empty_links,
        'chart': (chart_data(site, measure, selection, readings, classes)
                  if count >= CHART_MIN_READINGS else None),
    }


# --- The chart (step 5b; static/js/site-chart.js draws it) -------------------------------------------------------

EPOCH = date(1970, 1, 1)
COMPARATOR_WORDS = {'min': 'at least', 'max': 'at most'}


def day_number(day):
    """Days since 1970-01-01: the chart's x axis is linear, so it needs no date adapter (Chart.js core only, D80)."""
    return (day - EPOCH).days


def _x(reading, daily):
    """A reading's position: its local day, or for a sampled reading its local time as a fraction of a day."""
    if daily:
        return day_number(reading['local_date'])
    t = reading['local_time']
    return round(day_number(t.date()) + (t.hour * 3600 + t.minute * 60 + t.second) / 86400, 4)


def standard_label(standard, unit):
    """'Standard: at least 7 mg/L (6 NYCRR 703.3 …)'; a daily-mean standard says 'daily average'."""
    every = 'daily average ' if standard['compare_statistic'] == 'daily_mean' else ''
    return (f'Standard: {every}{COMPARATOR_WORDS[standard["comparator"]]} '
            f'{format_number(standard["limit_value"])} {unit} ({standard["citation"]})')


def chart_data(site, measure, selection, readings, classes):
    """The chart's payload for {% json_script %}, its legend and its screen-reader summary.

    data: {daily, unit, label, min, max (x range), points: [[x, value, sign ('<', '>' or ''), beyond the standard
    (0/1), provisional (0/1)], …] oldest first, standards: [{label, limit, from, to}], band: [[x, p10, p90], …]}.
    Values are floats for JSON; the table keeps the exact numbers. legend: the entries actually present, in order."""
    daily, unit = selection['daily'], measure['unit']
    start, end = day_number(selection['start']), day_number(selection['end']) + 1
    points = [[_x(r, daily), float(r['value']), r['censored'] if r['censored'] in ('<', '>') else '',
               int(r['verdict'] == 'exceeds'), int(r['status'] == 'provisional')] for r in readings]
    standards = []
    for s in site_standards(site, measure, selection['start'], selection['end']):
        line_from = max(start, day_number(s['effective_from']))
        line_to = min(end, day_number(s['effective_to']) + 1) if s['effective_to'] else end
        standards.append({'label': standard_label(s, unit), 'limit': float(s['limit_value']),
                          'from': line_from, 'to': line_to})
    band = [[day_number(day), float(p10), float(p90)]
            for day, (_c, p10, p90) in sorted(classes.items()) if p10 is not None]

    legend = [{'kind': 'line' if daily else 'point', 'text': f'{measure["name"]}, {"daily" if daily else "each sample"}'}]
    beyond = sum(p[3] for p in points)
    if beyond:
        legend.append({'kind': 'beyond', 'text': 'Beyond the standard'})
    if any(p[2] == '<' for p in points):
        legend.append({'kind': 'below', 'text': 'Below detection limit (shown at the limit)'})
    if any(p[2] == '>' for p in points):
        legend.append({'kind': 'above', 'text': 'Above the value shown'})
    if any(p[4] for p in points):
        legend.append({'kind': 'provisional', 'text': 'Provisional (not yet checked)'})
    legend += [{'kind': 'standard', 'text': s['label']} for s in standards]
    if band:
        legend.append({'kind': 'band', 'text': 'Typical range for the time of year (p10–p90)'})

    first, last = readings[0]['local_date'].year, readings[-1]['local_date'].year
    summary = (f'{measure["name"]}, {format_number(len(readings))} readings '
               f'{first}{f"–{last}" if last != first else ""}')
    if standards:
        summary += f', {beyond} beyond the standard' if beyond else ', none beyond the standard'
    if band:
        counts = {c: sum(1 for r in readings if r['verdict'] == c) for c in ('lower_than_usual', 'higher_than_usual')}
        summary += (f', {counts["higher_than_usual"]} days higher and {counts["lower_than_usual"]} lower than usual')
    return {
        'data': {'daily': daily, 'unit': unit, 'label': f'{measure["name"]} ({unit})', 'min': start, 'max': end,
                 'points': points, 'standards': standards, 'band': band},
        'legend': legend,
        'summary': summary + '. The table lists every reading.',
    }


# --- Pressure sites (P-06, step 7) -------------------------------------------------------------------------------

NEAREST_SITES = 3   # "Nearest monitoring sites" (P-06)
# What each pressure type's page says it is and is not (D15: indicative, never causal; D66, D68 for the wording).
CAUTIONS = {
    'oil_gas_well': 'Well type and status are as reported by NYS DEC. A well on this list is a potential pressure, '
                    'not evidence of a problem.',
    'remediation_site': 'The program and site class are as reported by NYS DEC. A site that is closed or needs no '
                        'further action stays on this list as history; being listed is not evidence of a current '
                        'problem.',
    'spill': 'Spills are listed as reported to NYS DEC; DEC notes that an amount can include contaminated soil or '
             'water. A reported spill is a potential pressure, not evidence of a problem nearby.',
}


def town_cleanup_sites(town):
    """P-03's list of the town's cleanup sites, so they aren't only markers on a map (NFR A2): {rows, sources}, or None
    while the county has none loaded. DEC's codes in DEC's words, as P-06 gives them; no coordinates, and a site known
    only to its town says so (D67)."""
    sites = Site.objects.filter(site_type_id='remediation_site')
    if not sites.filter(locality__parent_id=town.parent_id).exists():
        return None
    rows, sources = [], {}
    for site in sites.filter(locality=town).select_related('remediationdetail', 'data_source').order_by('name', 'pk'):
        try:
            detail = site.remediationdetail
        except ObjectDoesNotExist:
            detail = None
        site_class = dec_label(detail and detail.classification, SITE_CLASSES)
        rows.append({
            'pk': site.pk, 'name': site_display_name(site.name),
            'code': detail.dec_site_number if detail else site.source_site_id,
            'program': dec_label(detail and detail.program, PROGRAM_TYPES),
            'site_class': f'{detail.classification}: {site_class}' if detail and detail.classification else site_class,
            'town_only': site.location_precision == 'town'})
        sources[site.data_source_id] = site.data_source
    retrieved = sources_retrieved(sources) if sources else {}
    return {'rows': rows, 'sources': [{'name': s.name, 'attribution': s.attribution, 'retrieved': retrieved.get(pk)}
                                      for pk, s in sources.items()]}


def town_sites_without_readings(town, shown_ids):
    """The town's monitoring sites that have no row in P-03's "Latest monitoring status" (`shown_ids` are the ones
    that do), so a site that is drawn on the map and counted ("2 monitoring sites in this town") is in the list too
    (NFR A2). It has no validated reading yet, or none this reader may see. Returns [{site_id, site_name, site_type,
    code}], by name."""
    sites = (Site.objects.filter(locality=town, site_type__kind='monitoring').exclude(pk__in=shown_ids)
             .order_by('name', 'pk'))
    return [{'site_id': s.pk, 'site_name': site_display_name(s.name), 'site_type': s.site_type_id,
             'code': agency_code(s.source_site_id)} for s in sites]


def dec_label(code, labels):
    """A DEC code in words from DEC's own dictionary: 'AC' -> 'Active'. A code the dictionary lacks is shown as
    written ('CO'), never guessed; an empty one as 'Not reported'."""
    if not code:
        return 'Not reported'
    return labels.get(code, f'Code {code} (not in DEC’s dictionary)')


def pressure_facts(site):
    """The P-06 facts for a pressure site, from its detail row: {code_label, code, facts: [(term, words)], caution,
    town_only}. Names and labels are DEC's; the well operator is not stored (D82), so it is not shown."""
    kind = site.site_type_id
    town_only = site.location_precision == 'town'
    location = ('Known only to the town: DEC gives a town code, not a place' if town_only
                else coordinates(site.location))
    detail_attr = {'oil_gas_well': 'welldetail', 'remediation_site': 'remediationdetail', 'spill': 'spilldetail'}
    try:
        d = getattr(site, detail_attr[kind])
    except (KeyError, ObjectDoesNotExist):
        # A pressure site without its detail row (e.g. added by hand, not imported): say so, never fail the page.
        return {'code_label': 'Site', 'code': site.source_site_id,
                'facts': [('Details', 'Not on record'), ('Location', location)],
                'caution': CAUTIONS.get(kind, ''), 'town_only': town_only}
    if kind == 'oil_gas_well':
        depth = f'{format_number(d.total_depth_ft)} ft' if d.total_depth_ft else 'Not reported'
        facts = [('Type', dec_label(d.well_type, WELL_TYPES)), ('Status', dec_label(d.well_status, WELL_STATUSES)),
                 ('Drilling started', d.spud_date.isoformat() if d.spud_date else 'Not reported'),
                 ('Depth', depth)]
        code_label, code = 'API', d.api_well_number
    elif kind == 'remediation_site':
        site_class = dec_label(d.classification, SITE_CLASSES)
        facts = [('Program', dec_label(d.program, PROGRAM_TYPES)),
                 ('Site class', f'{d.classification}: {site_class}' if d.classification else site_class)]
        code_label, code = 'DEC site', d.dec_site_number
    else:  # spill
        gallons = (f'{format_number(d.quantity_gallons)} gallon{"" if d.quantity_gallons == 1 else "s"}'
                   if d.quantity_gallons else 'Not reported in gallons')
        facts = [('Spill date', d.spill_date.isoformat() if d.spill_date else 'Not reported'),
                 ('Closed', d.closed_date.isoformat() if d.closed_date else 'Not closed by DEC'),
                 ('Materials', d.material_spilled or 'Not reported'), ('Amount', gallons)]
        code_label, code = 'Spill', d.spill_number
    return {'code_label': code_label, 'code': code, 'facts': facts + [('Location', location)],
            'caution': CAUTIONS[kind], 'town_only': town_only}


def status_phrase(rows):
    """One phrase for a monitoring site's latest status (P-06 'Latest status'), from its town_status rows."""
    exceeds = sum(1 for r in rows if r['condition'] == 'exceeds')
    if exceeds:
        return f'{exceeds} measure exceeds' if exceeds == 1 else f'{exceeds} measures exceed'
    flow = next((r['condition'] for r in rows if r['condition'] in FLOW_WORDS), None)
    if flow:
        return f'{FLOW_WORDS[flow]} flow'
    if any(r['condition'] == 'meets' for r in rows):
        return 'Meets standards'
    return 'No standard' if rows else 'No readings yet'


def nearest_monitoring(site):
    """The NEAREST_SITES nearest monitoring sites (analysis.nearest_monitoring_sites, geography distance) with their
    latest status. Empty for a site known only to its town: its point is a stand-in, so distances from it would be
    made up (D67). Returns [{site_id, name, type, type_label, code, town, distance_km, status}]."""
    if site.location_precision == 'town':
        return []
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT n.site_id, s.name, n.site_type_code, s.source_site_id, n.locality_id, l.name, n.distance_m
            FROM analysis.nearest_monitoring_sites(%s, %s) n
            JOIN core_site s ON s.id = n.site_id JOIN core_locality l ON l.id = n.locality_id
            ORDER BY n.distance_m, n.site_id""", [site.pk, NEAREST_SITES])
        rows = cursor.fetchall()
    nearest = []
    for site_id, name, type_code, source_id, locality_id, town, distance_m in rows:
        nearest.append({'site_id': site_id, 'name': site_display_name(name), 'type': type_code,
                        'type_label': LABELS.get(type_code, type_code), 'code': agency_code(source_id), 'town': town,
                        'distance_km': format_number(round(distance_m / 1000, 1)),
                        'status': status_phrase(town_status(locality_id, site_id))})
    return nearest


def pressures_near(site):
    """Pressures within NEAR_KM of the site, per type in panel order (analysis.pressures_near). Sites known only to
    their town have no real point, so the function leaves them out (D67); how many the town has is reported apart.
    Returns {km, counts: [{code, label, count}], town_only: n}."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT site_type_code, count(*) FROM analysis.pressures_near(%s, %s::numeric, NULL) GROUP BY 1',
                       [site.pk, NEAR_KM])
        found = dict(cursor.fetchall())
        cursor.execute("SELECT count(*) FROM core_site s JOIN core_sitetype t ON t.code = s.site_type_id "
                       "WHERE s.locality_id = %s AND s.location_precision = 'town' AND t.kind = 'pressure'",
                       [site.locality_id])
        town_only = cursor.fetchone()[0]
    counts = [{'code': code, 'label': PLURALS[code] if found[code] != 1 else LABELS[code].lower(), 'count': found[code]}
              for code, _panel, _legend, group in MAP_LAYERS if group == 'pressure' and found.get(code)]
    return {'km': NEAR_KM, 'counts': counts, 'town_only': town_only}
