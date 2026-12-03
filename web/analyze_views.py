"""Analyze (A-01 to A-05): tools for signed-in Analysts, Stewards and Admins (docs/session-9-analyst-plan.md).

Every view is wrapped in analyst_required. Like the public pages, every query runs as envdb_web inside
DatabaseIdentityMiddleware's transaction, so row-level security decides what each user sees.
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import DataError, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.importers.dec_remediation import SITE_CLASSES
from core.importers.dec_wells import WELL_STATUSES, WELL_TYPES
from core.models import DataSource, ExportLog, Locality, SavedComparison, Site

from . import analyze, export as csv_export
from .display import STATUS_BADGES, censored_value, format_number, join_words, site_display_name
from .queries import map_sites, town_outlines
from .sites import EASTERN, LABELS, dec_label, pager
from .views import _layers, include_provisional, may_analyze

# The tabs, in the mockup's order (A-01).
TOOLS = [
    ('web:analyze', 'Overview'),
    ('web:analyze_exceedances', 'Exceedances'),
    ('web:analyze_proximity', 'Proximity'),
    ('web:analyze_trends', 'Trends'),
    ('web:analyze_compare', 'Compare towns'),
]

# The hub's cards (A-01): tool key (as in core_exportlog.tool), URL name, title, description.
CARDS = [
    ('exceedances', 'web:analyze_exceedances', 'Exceedances',
     'Find readings above (or below) their standards, by town, site, measure and date.'),
    ('proximity', 'web:analyze_proximity', 'Proximity',
     'List oil and gas wells, spills and cleanup sites within a distance of a site or town.'),
    ('trends', 'web:analyze_trends', 'Trends',
     'Compare monthly or yearly averages between two periods and see the change per decade.'),
    ('compare', 'web:analyze_compare', 'Compare towns',
     'Put 2 to 5 towns side by side, as counts or per km² of land.'),
]
LAST_RUN_KEY = 'analyze_last_run'
RECENT_EXPORTS = 5
MAX_TOWNS = 5  # A-02: "Up to 5 towns"
MIN_COMPARE = 2  # A-05
# A-05: measure code (SavedComparison.measure) and its name; the pressures' codes are web.analyze.COMPARE_PRESSURES.
COMPARE_MEASURES = [('oil_gas_wells', 'Oil and gas wells'), ('spills', 'Spills'), ('cleanup_sites', 'Cleanup sites'),
                    ('monitoring_sites', 'Monitoring sites'), ('exceedances', 'Exceedances')]
COMPARE_BASES = [('raw', 'Raw counts'), ('per_km2', 'Per km²')]
COMPARE_COLUMNS = ['town', 'town_fips', 'land_area_km2', 'measure', 'count', 'per_km2', 'monitoring_sites',
                   'exceedances', 'exceedances_from', 'exceedances_to']
COMPARE_PROVENANCE = ['source', 'retrieved']
TOTALS_PROVENANCE = ('every source behind the figures and the date each was last retrieved (a total has no single '
                     'record)')
FIRST_DAY = date(2016, 1, 1)  # observations are kept from 2016 (requirements section 2); no exceedance is newer than 2024
PAGE_SIZE = 50
SYSTEM = 'Allegany County Environmental Data System'
SCREENING = ('Screening comparisons with New York’s water quality standards (6 NYCRR Part 703), by each site’s water '
             'class; not findings of a violation.')
# A-07: the columns of each export. Provenance comes last on every tool.
PROVENANCE_COLUMNS = ['source', 'source_record_id', 'import_run', 'retrieved']
READING_PROVENANCE = ('source, source record ID, import run and the date it was retrieved, for every reading (a daily '
                      'or annual mean has no single record)')
SITE_PROVENANCE = 'source, the site’s ID at the source, and the date the source was last retrieved'

EXCEEDANCE_COLUMNS = ['date', 'site', 'site_id_at_source', 'town', 'town_fips', 'measure', 'measure_code', 'statistic',
                      'readings_in_mean', 'value_flag', 'value', 'unit', 'comparator', 'limit', 'water_class',
                      'citation', 'difference', 'ratio', 'data_status']
# Pressure sites have no import run of their own: their provenance is the source, its id there, and the source's
# last retrieval (0025).
PROXIMITY_COLUMNS = ['pressure', 'pressure_type', 'details', 'town', 'town_fips', 'distance_km', 'latitude',
                     'longitude', 'location_precision']
PROXIMITY_PROVENANCE = ['source', 'source_record_id', 'retrieved']
# A mean has no single record: its provenance is the site's source and that source's last retrieval (0025).
TREND_COLUMNS = ['period', 'mean', 'unit', 'readings', 'provisional_readings', 'in_period']
TREND_PROVENANCE = ['source', 'retrieved']
MEAN_PROVENANCE = 'the site’s source and the date it was last retrieved (a mean has no single record)'

# A-03 Proximity
PRESSURE_TYPES = [('oil_gas_well', 'Oil and gas wells', 'wells'), ('spill', 'Spills', 'spills'),
                  ('remediation_site', 'Cleanup sites', 'cleanup sites')]
MIN_KM, MAX_KM, DEFAULT_KM = Decimal('0.5'), Decimal('25'), Decimal('5')
MAX_MARKERS = 500   # beyond this the map says so and the table carries the list (D65: ~2,700 wells is too many)
MINUS = '\u2212'


def analyst_required(view):
    """Signed out: to sign in, then back to this URL with its filters. Signed in without a role: 403 (403.html).

    Uses may_analyze, the rule that also decides who may switch provisional data on. Convenience only: the
    database still decides what each query returns.
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not may_analyze(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper


def remember_run(request, tool, label, count):
    """Keep a tool's latest run for the hub's "Last run" line (Q2): in the session, so it is gone at sign-out and
    nothing new is stored in the database. `label` describes the filters in words ("Wellsville and Scio,
    2016–2026"); the query string is kept so the line links back to the same result."""
    runs = request.session.get(LAST_RUN_KEY, {})
    runs[tool] = {'label': label, 'count': count, 'query': request.GET.urlencode()}
    request.session[LAST_RUN_KEY] = runs


def _results(count):
    return 'no results' if count == 0 else f'{count:,} result{"" if count == 1 else "s"}'


def _cards(request):
    runs = request.session.get(LAST_RUN_KEY, {})
    cards = []
    for key, name, title, description in CARDS:
        run, url = runs.get(key), reverse(name)
        cards.append({
            'key': key, 'url': url, 'title': title, 'description': description,
            'last_run': f'{run["label"]} · {_results(run["count"])}' if run else None,
            'last_run_url': f'{url}?{run["query"]}' if run and run['query'] else url,
        })
    return cards


def _recent_exports(user):
    """The user's latest exports. Row-level security already limits a non-Admin to their own rows, but lets an
    Admin read everyone's (0009), so the filter on user is needed for "Your recent exports"."""
    rows = ExportLog.objects.filter(user_id=user.pk).order_by('-exported_at')[:RECENT_EXPORTS]
    # Formatted here: the template's date filter would turn it back into the server's time zone (UTC).
    return [{'when': row.exported_at.astimezone(EASTERN).strftime('%Y-%m-%d %H:%M'), 'tool': row.get_tool_display(),
             'filters': (row.filters or {}).get('label', ''), 'rows': row.row_count} for row in rows]


def _home_county():
    return get_object_or_404(Locality, level='county', fips=settings.HOME_COUNTY_FIPS)


def town_pick(county, selected):
    """The A-02 town picker (includes/spotlight_pick.html): the county's towns by name, `selected` (FIPS) checked."""
    towns = Locality.objects.filter(level='town', parent=county).order_by('name')
    return {
        'id': 'pick-town', 'name': 'town', 'label': 'Towns', 'multiple': True, 'max': MAX_TOWNS,
        'noun': 'town', 'nouns': 'towns',
        'help': f'Up to {MAX_TOWNS} towns. None chosen means the whole county.',
        'js_help': f'Type a town name, then press Enter. Up to {MAX_TOWNS} towns; none means the whole county.',
        'groups': [('', [{'value': t.fips, 'label': t.name, 'caption': 'Town', 'selected': t.fips in selected}
                         for t in towns])],
    }


def _today():
    return datetime.now(EASTERN).date()


def _without(request, *keys):
    """This page's URL without some parameters (and without ?page=, since the results change)."""
    params = request.GET.copy()
    for key in (*keys, 'page'):
        params.pop(key, None)
    return f'{request.path}?{params.urlencode()}' if params else request.path


def _with(request, key, value):
    """This page's URL with one parameter set (and without ?page=)."""
    params = request.GET.copy()
    params.pop('page', None)
    params[key] = value
    return f'{request.path}?{params.urlencode()}'


def _date(params, key, default, label, anchor, errors):
    text = params.get(key, '').strip()
    if not text:
        return default
    try:
        return date.fromisoformat(text)
    except ValueError:
        errors.append((anchor, label, 'enter a date as YYYY-MM-DD'))
        return default


def period_text(start, end, today):
    """'2016–2026' for whole years (the last may run to today), '2024' for one, else '2016-03-01 to 2024-07-11'."""
    if start.month == 1 and start.day == 1 and end in (date(end.year, 12, 31), today):
        return str(start.year) if start.year == end.year else f'{start.year}–{end.year}'
    return f'{start.isoformat()} to {end.isoformat()}'


def _signed(value):
    """+18 or −0.4 (a real minus sign), trailing zeros dropped."""
    return f'{MINUS if value < 0 else "+"}{format_number(abs(value))}'


def exceedance_display(row, today):
    """Wording for one web.analyze.exceedance_rows row in the A-02 table."""
    unit = row['unit']
    if row['other_limit'] is not None:
        lo, hi = sorted((row['limit'], row['other_limit']))
        standard = f'Range {format_number(lo)}–{format_number(hi)} {unit}'
    else:
        standard = f'{"Max" if row["comparator"] == "max" else "Min"} {format_number(row["limit"])} {unit}'
    if row['difference'] is None:
        by_how_much = 'Not worked out: the value is a bound'   # D76: a distance from a bound is not a distance
    elif row['other_limit'] is not None:
        by_how_much = f'{_signed(row["difference"])} {unit} {"above" if row["comparator"] == "max" else "below"} range'
    else:
        by_how_much = f'{_signed(row["difference"])} {unit}'
        if row['ratio'] is not None:
            by_how_much += f' ({format_number(round(row["ratio"], 2))}×)'
    n = row['n_readings']
    readings = f'{n:,} reading{"" if n == 1 else "s"}'
    if row['statistic'] == 'annual_mean':
        when = str(row['period_start'].year)
        mean = f'Annual mean of {readings}{" so far this year" if row["period_end"] > today else ""}'
    elif row['statistic'] == 'daily_mean':
        when, mean = row['period_end'].isoformat(), f'Daily mean of {readings}'
    else:
        when, mean = row['period_end'].isoformat(), ''
    status, status_text, status_icon = STATUS_BADGES.get(row['status'], STATUS_BADGES['provisional'])
    return {
        'when': when, 'site_id': row['site_id'], 'site': site_display_name(row['site_name']), 'town': row['town'],
        'site_type': row['site_type'], 'measure': row['measure'],
        'value': f'{censored_value(row["value"], row["censored"])} {unit}', 'mean': mean,
        'standard': standard, 'citation': row['citation'] + (f' · Class {row["water_class"]}' if row['water_class'] else ''),
        'by_how_much': by_how_much, 'status': status, 'status_text': status_text, 'status_icon': status_icon,
    }


def exceedance_filters(params, county):
    """The A-02 filters from `params` (the URL, or an export's POST), checked. Returns (filters, errors); errors are
    (anchor, label, message)."""
    errors = []
    towns = {t.fips: t for t in Locality.objects.filter(level='town', parent=county).order_by('name')}
    asked = list(dict.fromkeys(params.getlist('town')))             # in order, each once
    if any(fips not in towns for fips in asked):
        errors.append(('pick-town-field', 'Towns', 'choose towns from the list'))
    chosen = [towns[f] for f in asked if f in towns]
    if len(chosen) > MAX_TOWNS:
        errors.append(('pick-town-field', 'Towns', f'choose up to {MAX_TOWNS} towns (you chose {len(chosen)})'))
    measures = analyze.standard_measures()
    measure, text = None, params.get('measure', '')
    if text:
        measure = next((m for m in measures if str(m['id']) == text), None)
        if measure is None:
            errors.append(('measure', 'Measure', 'choose a measure from the list'))
    today = _today()
    start = _date(params, 'from', FIRST_DAY, 'From', 'from', errors)
    end = _date(params, 'to', today, 'To', 'to', errors)
    if start > end:
        errors.append(('from', 'From', 'the start must be on or before the end'))
    chosen.sort(key=lambda t: t.name)
    return {
        'towns': chosen, 'town_ids': [t.pk for t in (chosen or towns.values())],
        'town_text': join_words([t.name for t in chosen]) if chosen else f'all of {county.name}',
        'measures': measures, 'measure': measure, 'start': start, 'end': end, 'today': today,
        'period_text': period_text(start, end, today),
    }, errors


def exceedance_label(filters):
    """The filters in words, for the hub's "Last run" and the export log: "Chloride · Alfred and Almond, 2016–2026"."""
    towns = filters['town_text']
    return (f'{filters["measure"]["name"]} · ' if filters['measure'] else '') + \
        f'{towns[0].upper()}{towns[1:]}, {filters["period_text"]}'


def _exceedance_args(filters):
    return (filters['town_ids'], filters['measure']['id'] if filters['measure'] else None,
            filters['start'], filters['end'])


def _active_filters(request, filters, provisional, county):
    chips = [{'label': 'Towns', 'value': ', '.join(t.name for t in filters['towns']) or f'All of {county.name}',
              'remove': _without(request, 'town') if filters['towns'] else None}]
    if filters['measure']:
        chips.append({'label': 'Measure', 'value': filters['measure']['name'], 'remove': _without(request, 'measure')})
    chips.append({'label': 'Period', 'value': filters['period_text'],
                  'remove': _without(request, 'from', 'to') if request.GET.get('from') or request.GET.get('to') else None})
    if provisional:
        chips.append({'label': 'Data', 'value': 'incl. provisional', 'remove': _without(request, 'provisional')})
    return chips


def _render(request, template, tool, context=None):
    return render(request, template, {'tools': TOOLS, 'tool': tool, **(context or {})})


@analyst_required
def index(request):
    """A-01 Analyze hub: a card per tool with its last run, and the user's recent exports."""
    return _render(request, 'analyze/index.html', 'web:analyze',
                   {'cards': _cards(request), 'exports': _recent_exports(request.user),
                    'saved': SavedComparison.objects.count()})   # row-level security: your own


@analyst_required
def exceedances(request):
    """A-02 Exceedances: readings beyond their standards in up to 5 towns (none: the whole county), with the totals
    the database view gives (US-08). A GET form, so a result can be bookmarked; provisional data only with
    ?provisional=1 for Analysts and above (D46)."""
    county = _home_county()
    may_toggle, provisional = include_provisional(request)   # before any reading is read (D46/D52)
    filters, errors = exceedance_filters(request.GET, county)
    context = {
        'county': county, 'filters': filters, 'errors': errors, 'may_toggle': may_toggle, 'provisional': provisional,
        'towns': town_pick(county, {t.fips for t in filters['towns']} | set(request.GET.getlist('town'))),
        'from_value': request.GET.get('from') or filters['start'].isoformat(),
        'to_value': request.GET.get('to') or filters['end'].isoformat(),
    }
    if not errors:
        args = _exceedance_args(filters)
        summary = analyze.exceedance_summary(*args)
        pages = pager(request.GET, summary['exceedances'], PAGE_SIZE)
        rows = analyze.exceedance_rows(*args, limit=PAGE_SIZE, offset=pages['first'])
        sources = DataSource.objects.filter(pk__in={r['site_data_source_id'] for r in rows}).order_by('name')
        remember_run(request, 'exceedances', exceedance_label(filters), summary['exceedances'])
        context.update({
            'export': {'url': export_url(request, 'exceedances'), 'count': summary['exceedances'],
                       'action': reverse('web:analyze_export', args=['exceedances']),
                       'noun': 'exceedance', 'label': exceedance_label(filters), 'provisional': provisional,
                       'columns': ', '.join(EXCEEDANCE_COLUMNS), 'provenance_text': READING_PROVENANCE,
                       'hidden': export_hidden(request.GET)},
            'summary': summary, 'pager': pages, 'sources': [s.name for s in sources],
            'rows': [exceedance_display(r, filters['today']) for r in rows],
            'active': _active_filters(request, filters, provisional, county),
        })
    return _render(request, 'analyze/exceedances.html', 'web:analyze_exceedances', context)


def _km_text(km):
    return format_number(km)


def _proximity_radius(text, errors):
    if not text:
        return DEFAULT_KM
    try:
        km = Decimal(text)
        if not km.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        errors.append(('km', 'Radius', 'enter a distance in km, such as 5'))
        return None
    if not MIN_KM <= km <= MAX_KM:
        message = (f'{_km_text(km)} km is outside the allowed range. Enter a distance '
                   f'from {_km_text(MIN_KM)} to {_km_text(MAX_KM)} km.')
        errors.append(('km', 'Radius', message))
    return km


def proximity_filters(params, county):
    """The A-03 filters from `params`, checked: where to measure from (a monitoring site or a town), the radius and
    the pressure types. Returns (filters, errors). filters['origin'] is None until a site or town is chosen."""
    errors = []
    kind = 'town' if params.get('from') == 'town' else 'site'
    sites = list(Site.objects.filter(locality__parent=county, site_type__kind='monitoring', location_precision='exact')
                 .select_related('locality', 'site_type').order_by('locality__name', 'name', 'id'))
    towns = list(Locality.objects.filter(level='town', parent=county).order_by('name'))
    selected = params.get(kind)
    origin = None
    if selected and kind == 'site':
        origin = next((site for site in sites if str(site.pk) == selected), None)
        if origin is None:
            errors.append(('pick-site-field', 'Monitoring site', 'choose a site from the list'))
    elif selected:
        origin = next((town for town in towns if town.fips == selected), None)
        if origin is None:
            errors.append(('pick-origin-town-field', 'Town', 'choose a town from the list'))
    km = _proximity_radius(params.get('km', '').strip(), errors)
    codes = [code for code, _label, _short in PRESSURE_TYPES]
    if 'km' in params:   # the form was sent: the boxes say which types; on a first visit, all of them
        selected_types = params.getlist('type')
        types = [code for code in codes if code in selected_types]
        if not types:
            errors.append(('type-oil_gas_well', 'Pressures to include', 'choose at least one kind of pressure'))
    else:
        types = codes
    if origin is None:
        place = ''
    elif kind == 'site':
        place = site_display_name(origin.name)
    else:
        place = f'the Town of {origin.name}'
    short = {code: words for code, _label, words in PRESSURE_TYPES}
    type_text = 'all pressures' if len(types) == len(codes) else join_words([short[c] for c in types])
    return {
        'kind': kind, 'origin': origin, 'sites': sites, 'towns': towns, 'km': km, 'types': types,
        'label': f'{_km_text(km)} km around {place} · {type_text}' if origin is not None and km else '',
    }, errors


def site_pick(filters):
    """A-03's monitoring-site picker: one choice, grouped by town."""
    groups, chosen = {}, filters['origin'] if filters['kind'] == 'site' else None
    for x in filters['sites']:
        groups.setdefault(x.locality.name, []).append({
            'value': x.pk, 'label': site_display_name(x.name), 'selected': chosen is not None and x.pk == chosen.pk,
            'caption': f'{LABELS.get(x.site_type_id, x.site_type.name)} · Town of {x.locality.name}'})
    return {'id': 'pick-site', 'name': 'site', 'label': 'Monitoring site', 'multiple': False, 'max': 1,
            'noun': 'site', 'nouns': 'sites', 'empty_label': 'Choose a monitoring site', 'help': '',
            'js_help': 'Type a site name, then press Enter.', 'groups': list(groups.items())}


def origin_town_pick(filters):
    """A-03's town picker: one choice."""
    chosen = filters['origin'] if filters['kind'] == 'town' else None
    return {'id': 'pick-origin-town', 'name': 'town', 'label': 'Town', 'multiple': False, 'max': 1,
            'noun': 'town', 'nouns': 'towns', 'empty_label': 'Choose a town', 'help': '',
            'js_help': 'Type a town name, then press Enter. Distances are from the town’s boundary (inside it: 0 km).',
            'groups': [('', [{'value': t.fips, 'label': t.name, 'caption': 'Town',
                              'selected': chosen is not None and t.pk == chosen.pk} for t in filters['towns']])]}


def pressure_display(row):
    """Wording for one web.analyze.pressures_near row: name, its type and status in DEC's words, and the distance."""
    kind = row['type']
    if kind == 'oil_gas_well' and row['api_number']:
        name = f'Well {row["api_number"]}'
        details = f'{dec_label(row["well_type"], WELL_TYPES)} · {dec_label(row["well_status"], WELL_STATUSES).lower()}'
    elif kind == 'spill' and row['spill_number']:
        name = f'Spill {row["spill_number"]}'
        closed = f'closed {row["closed_date"].year}' if row['closed_date'] else 'not closed by DEC'
        details = f'{row["material"] or "Material not reported"} · {closed}'
    elif kind == 'remediation_site' and row['dec_site_number']:
        name = site_display_name(row['name'])
        details = f'Cleanup site · {dec_label(row["site_class"], SITE_CLASSES)}'
    else:   # a pressure site without its detail row (e.g. added by hand)
        name, details = site_display_name(row['name']), 'Details not on record'
    town_only = row['precision'] == 'town'
    return {
        'site_id': row['site_id'], 'type': kind, 'type_label': LABELS.get(kind, kind), 'name': name,
        'details': details, 'town': row['town'], 'town_only': town_only,
        'distance': 'In the town' if town_only else f'{row["distance_m"] / 1000:.1f}',
    }


def _find_pressures(filters):
    """The pressures, or a form error when the database refuses the radius (its own check, 22023): the page's check
    should have caught it first, but the database is the last word and the page must not fail."""
    try:
        with transaction.atomic():   # a savepoint, so the refusal does not end the request's transaction
            return analyze.pressures_near(filters['kind'], filters['origin'].pk, filters['km'], filters['types']), None
    except DataError as error:
        if getattr(error.__cause__, 'sqlstate', None) != '22023':
            raise
        return None, ('km', 'Radius', f'enter a distance from {_km_text(MIN_KM)} to {_km_text(MAX_KM)} km')


@analyst_required
def proximity(request):
    """A-03 Proximity: pressures within a distance of a monitoring site or a town (US-09), nearest first, as a table
    and a map. Distances are PostGIS geography distances (analysis.pressures_near / pressures_near_town)."""
    county = _home_county()
    filters, errors = proximity_filters(request.GET, county)
    table_only = request.GET.get('view') == 'table'
    context = {'filters': filters, 'errors': errors, 'site_pick': site_pick(filters),
               'town_pick': origin_town_pick(filters), 'pressure_types': PRESSURE_TYPES, 'table_only': table_only,
               'km_value': request.GET.get('km', _km_text(DEFAULT_KM)), 'min_km': MIN_KM, 'max_km': MAX_KM,
               'map_url': _without(request, 'view'), 'table_url': _with(request, 'view', 'table')}
    if errors or filters['origin'] is None:
        return _render(request, 'analyze/proximity.html', 'web:analyze_proximity', context)
    found, error = _find_pressures(filters)
    if error:
        context['errors'] = [error]
        return _render(request, 'analyze/proximity.html', 'web:analyze_proximity', context)
    counts = {code: 0 for code in filters['types']}
    for row in found:
        counts[row['type']] += 1
    pages = pager(request.GET, len(found), PAGE_SIZE)
    remember_run(request, 'proximity', filters['label'], len(found))
    context.update({
        'found': len(found), 'counts': [(label, counts[code]) for code, label, _ in PRESSURE_TYPES if code in counts],
        'rows': [pressure_display(r) for r in found[pages['first']:pages['last']]], 'pager': pages,
        'sources': [x.name for x in DataSource.objects.filter(pk__in={r['data_source_id'] for r in found})
                    .order_by('name')],
        'export': {'url': export_url(request, 'proximity'), 'action': reverse('web:analyze_export', args=['proximity']),
                   'count': len(found), 'noun': 'pressure', 'label': filters['label'], 'provisional': False,
                   'columns': ', '.join(PROXIMITY_COLUMNS), 'provenance_text': SITE_PROVENANCE,
                   'hidden': export_hidden(request.GET)},
    })
    if not table_only and found:
        exact = [r['site_id'] for r in found if r['precision'] == 'exact']
        context['too_many'] = len(exact) > MAX_MARKERS
        ids = ([] if context['too_many'] else exact) + ([filters['origin'].pk] if filters['kind'] == 'site' else [])
        sites = map_sites(county, ids=ids)
        context.update({
            'map': True, 'towns_geojson': town_outlines(county), 'sites_geojson': sites,
            'layers_json': _layers([f['properties'] for f in sites['features']], None),
            'ring': analyze.search_ring(filters['kind'], filters['origin'].pk, filters['km']),
            'focus': filters['origin'].locality.fips if filters['kind'] == 'site' else filters['origin'].fips,
        })
    return _render(request, 'analyze/proximity.html', 'web:analyze_proximity', context)


def _year(params, key, label, errors, lowest, highest):
    text = params.get(key, '').strip()
    try:
        year = int(text)
    except ValueError:
        errors.append((key, label, 'enter a year, such as 2021'))
        return None
    if not lowest <= year <= highest:
        errors.append((key, label, f'enter a year from {lowest} to {highest}'))
        return None
    return year


def default_periods(years, today):
    """The series' complete years (this year is still running) split into two halves: (a_from, a_to, b_from, b_to).
    With fewer than two complete years, every year is used."""
    complete = [y for y in years if y < today.year]
    if len(complete) < 2:
        complete = list(years)
    half = len(complete) // 2
    return complete[0], complete[half - 1], complete[half], complete[-1]


def trend_filters(params, county):
    """The A-04 filters, checked: the series (site and measure), two periods (whole years) and month or year."""
    errors = []
    pairs = analyze.trend_pairs(county)
    pair, text = None, params.get('series', '')
    if text:
        pair = next((x for x in pairs if f'{x["site_id"]}-{x["parameter_id"]}' == text), None)
        if pair is None:
            errors.append(('pick-series-field', 'Site and measure', 'choose one from the list'))
    by = params.get('by') if params.get('by') in ('month', 'year') else 'year'
    today = _today()
    periods = None
    if pair is not None:
        defaults = default_periods(pair['years'], today)
        keys = [('a_from', 'Period A from'), ('a_to', 'Period A to'), ('b_from', 'Period B from'), ('b_to', 'Period B to')]
        if any(params.get(key) for key, _ in keys):
            periods = [_year(params, key, label, errors, FIRST_DAY.year, today.year) for key, label in keys]
        else:
            periods = list(defaults)
        if None not in periods:
            if periods[0] > periods[1]:
                errors.append(('a_from', 'Period A', 'the start must be on or before the end'))
            if periods[2] > periods[3]:
                errors.append(('b_from', 'Period B', 'the start must be on or before the end'))
    return {'pairs': pairs, 'pair': pair, 'by': by, 'periods': periods, 'today': today}, errors


def series_pick(filters):
    """A-04's picker: one site and measure, grouped by site, only those with enough years (Kayden, Nov 30)."""
    groups, chosen = {}, filters['pair']
    for x in filters['pairs']:
        site = site_display_name(x['site_name'])
        groups.setdefault(site, []).append({
            'value': f'{x["site_id"]}-{x["parameter_id"]}', 'label': f'{site} · {x["measure"]} ({x["unit"]})',
            'caption': f'Town of {x["town"]} · {x["first_year"]}–{x["last_year"]}, {len(x["years"])} years',
            'selected': chosen is not None and x is chosen})
    return {'id': 'pick-series', 'name': 'series', 'label': 'Monitoring site and measure', 'multiple': False, 'max': 1,
            'noun': 'site or measure', 'nouns': 'series', 'empty_label': 'Choose a site and measure',
            'help': 'Only sites with 3 or more years of readings are listed.',
            'js_help': 'Type a site or measure name, then press Enter. Only sites with 3 or more years of readings are listed.',
            'groups': list(groups.items())}


def _period_values(params, periods):
    """What the four year boxes show: what was typed, else the periods in use (the defaults on a first visit)."""
    keys = ('a_from', 'a_to', 'b_from', 'b_to')
    shown = dict(zip(keys, periods or ('', '', '', '')))
    return {key: params.get(key) or shown[key] for key in keys}


def _period_dates(periods):
    a1, a2, b1, b2 = periods
    return date(a1, 1, 1), date(a2, 12, 31), date(b1, 1, 1), date(b2, 12, 31)


def least_squares(points):
    """(slope, intercept) of the least-squares line through [(x, y)]: the line analysis.trend's slope describes."""
    n = len(points)
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x, _ in points)
    slope = sum((x - mx) * (y - my) for x, y in points) / sxx
    return slope, my - slope * mx


def trend_label(filters):
    pair, (a1, a2, b1, b2) = filters['pair'], filters['periods']
    span = lambda y1, y2: str(y1) if y1 == y2 else f'{y1}–{y2}'
    return (f'{site_display_name(pair["site_name"])} · {pair["measure"]} · {span(a1, a2)} vs {span(b1, b2)}, '
            f'by {filters["by"]}')


def _slope_text(value):
    """A slope to about 3 significant figures, signed: −152.007 -> '−152', 0.8512 -> '+0.851', 12.345 -> '+12.3'."""
    size = abs(value)
    places = 0 if size >= 100 else 1 if size >= 10 else 2 if size >= 1 else 3
    rounded = round(Decimal(str(size)), places)
    if not rounded:
        return '0'   # flat to this precision: no sign
    return f'{MINUS if value < 0 else "+"}{format_number(rounded)}'


def _signed_pct(value):
    return f'{MINUS if value < 0 else "+"}{format_number(abs(round(value, 1)))}%'


def trend_results(filters):
    """Everything A-04 shows for valid filters: the tiles, the series and its line, and the flow-class shares."""
    pair, by = filters['pair'], filters['by']
    a_from, a_to, b_from, b_to = _period_dates(filters['periods'])
    summary = analyze.trend_summary(pair['site_id'], pair['parameter_id'], a_from, a_to, b_from, b_to, by)
    start, end = min(a_from, b_from), max(a_to, b_to)
    series = analyze.trend_series(pair['site_id'], pair['parameter_id'], start, end, by)
    for point in series:
        point['period'] = 'a' if a_from <= point['bucket'] <= a_to else 'b' if b_from <= point['bucket'] <= b_to else ''
        point['label'] = point['bucket'].strftime('%Y-%m') if by == 'month' else str(point['bucket'].year)
    line = None
    if summary['slope_per_decade'] is not None and len(series) >= 2:
        slope, intercept = least_squares([(p['x'], float(p['mean'])) for p in series])
        x0, x1 = series[0]['x'], series[-1]['x']
        line = [[x0, slope * x0 + intercept], [x1, slope * x1 + intercept]]
    shares, unclassed = None, 0
    if pair['measure_code'] == 'streamflow':
        found = analyze.flow_class_shares(pair['site_id'], pair['parameter_id'], a_from, a_to, b_from, b_to)
        shares = []
        for key, name in (('a', 'A'), ('b', 'B')):
            if key in found:
                lower, normal, higher, days, without = found[key]
                unclassed += without
                shares.append((name, *(f'{100 * n / days:.1f}%' if days else '—' for n in (lower, normal, higher))))
    return {'summary': summary, 'series': series, 'line': line, 'shares': shares,
            'unclassed': unclassed,
            'change': None if summary['change_pct'] is None else _signed_pct(summary['change_pct']),
            'slope': None if summary['slope_per_decade'] is None else _slope_text(summary['slope_per_decade'])}


@analyst_required
def trends(request):
    """A-04 Trends: two periods at one site compared, and the change per decade (US-07), from analysis.trend; the
    monthly or yearly means drawn with the least-squares line; and for streamflow, the share of days in each flow
    class (P-05's classes). Provisional data only with ?provisional=1 for Analysts and above (D46)."""
    county = _home_county()
    may_toggle, provisional = include_provisional(request)
    filters, errors = trend_filters(request.GET, county)
    context = {'filters': filters, 'errors': errors, 'may_toggle': may_toggle, 'provisional': provisional,
               'series_pick': series_pick(filters), 'first_year': FIRST_DAY.year,
               'period_values': _period_values(request.GET, filters['periods'])}
    if errors or filters['pair'] is None:
        return _render(request, 'analyze/trends.html', 'web:analyze_trends', context)
    try:
        with transaction.atomic():   # the database checks the periods too (22023); a savepoint keeps the request going
            results = trend_results(filters)
    except DataError as error:
        if getattr(error.__cause__, 'sqlstate', None) != '22023':
            raise
        context['errors'] = [('a_from', 'Periods', 'each period needs a start on or before its end')]
        return _render(request, 'analyze/trends.html', 'web:analyze_trends', context)
    pair = filters['pair']
    remember_run(request, 'trends', trend_label(filters), len(results['series']))
    a1, a2, b1, b2 = filters['periods']
    context.update(results)
    context.update({
        'pair': pair, 'site_name': site_display_name(pair['site_name']),
        'a_text': str(a1) if a1 == a2 else f'{a1}–{a2}', 'b_text': str(b1) if b1 == b2 else f'{b1}–{b2}',
        'provisional_count': sum(p['provisional'] for p in results['series']),
        'source': pair_source(pair),
        'chart_summary': (f'{filters["by"].capitalize()}ly mean {pair["measure"].lower()} at '
                          f'{site_display_name(pair["site_name"])}, {results["series"][0]["label"]} to '
                          f'{results["series"][-1]["label"]}'
                          + (f'; trend {results["slope"]} {pair["unit"]} per decade' if results['slope'] else '')
                          + '. The table below lists every mean.') if results['series'] else '',
        'chart': {'unit': pair['unit'], 'label': f'{pair["measure"]} ({pair["unit"]})', 'by': filters['by'],
                  'points': [[p['x'], float(p['mean']), p['period'], 1 if p['provisional'] else 0] for p in results['series']],
                  'line': results['line']} if results['series'] else None,
        'export': {'url': export_url(request, 'trends'), 'action': reverse('web:analyze_export', args=['trends']),
                   'count': len(results['series']), 'noun': f'{filters["by"]}ly mean', 'label': trend_label(filters),
                   'provisional': provisional, 'columns': ', '.join(TREND_COLUMNS), 'provenance_text': MEAN_PROVENANCE,
                   'hidden': export_hidden(request.GET)},
    })
    return _render(request, 'analyze/trends.html', 'web:analyze_trends', context)


def pair_source(pair):
    site = Site.objects.select_related('data_source').get(pk=pair['site_id'])
    return site.data_source


# --- A-05 Compare towns ----------------------------------------------------------------------------------------------
def compare_filters(params, county):
    """The A-05 filters from `params`, checked: (filters, errors). Towns keep the order they were asked for (D127). The
    dates apply to exceedances; for any other measure they are ignored and the period is 2016 to today (D128)."""
    errors = []
    towns = {t.fips: t for t in Locality.objects.filter(level='town', parent=county)}
    asked = list(dict.fromkeys(params.getlist('town')))
    if any(fips not in towns for fips in asked):
        errors.append(('pick-town-field', 'Towns', 'choose towns from the list'))
    chosen = [towns[f] for f in asked if f in towns]
    if len(chosen) > MAX_TOWNS:
        errors.append(('pick-town-field', 'Towns', f'choose up to {MAX_TOWNS} towns (you chose {len(chosen)})'))
    measure = params.get('measure') or COMPARE_MEASURES[0][0]
    if measure not in dict(COMPARE_MEASURES):
        errors.append(('measure', 'Measure', 'choose a measure from the list'))
        measure = COMPARE_MEASURES[0][0]
    basis = params.get('basis') or 'raw'
    if basis not in dict(COMPARE_BASES):
        errors.append(('basis', 'Values', 'choose raw counts or per km²'))
        basis = 'raw'
    today = _today()
    start, end = FIRST_DAY, today
    if measure == 'exceedances':
        start = _date(params, 'from', FIRST_DAY, 'From', 'from', errors)
        end = _date(params, 'to', today, 'To', 'to', errors)
        if start > end:
            errors.append(('from', 'From', 'the start must be on or before the end'))
    if asked and len(chosen) < MIN_COMPARE and not any(a == 'pick-town-field' for a, _l, _m in errors):
        errors.append(('pick-town-field', 'Towns',
                       f'Pick at least {MIN_COMPARE} towns to compare. You have {len(chosen)}.'))
    name = dict(COMPARE_MEASURES)[measure]
    label = f'{name} · {join_words([t.name for t in chosen])}' if chosen else name
    if measure == 'exceedances':
        label += f', {period_text(start, end, today)}'
    return {'towns': chosen, 'measure': measure, 'measure_name': name, 'basis': basis, 'start': start, 'end': end,
            'today': today, 'period_text': period_text(start, end, today), 'label': label}, errors


def compare_pick(county, asked):
    """The town picker for A-05: the towns asked for first, in that order, then the rest by name, so the form submits
    the order picked."""
    towns = {t.fips: t for t in Locality.objects.filter(level='town', parent=county).order_by('name')}
    first = [towns[f] for f in dict.fromkeys(asked) if f in towns]
    rest = [t for t in towns.values() if t not in first]
    return {
        'id': 'pick-town', 'name': 'town', 'label': 'Towns to compare', 'multiple': True, 'max': MAX_TOWNS,
        'noun': 'town', 'nouns': 'towns', 'ordered': True,
        'help': f'Pick {MIN_COMPARE} to {MAX_TOWNS} towns.',
        'js_help': f'Type a town name, then press Enter. Pick {MIN_COMPARE} to {MAX_TOWNS} towns.',
        'groups': [('', [{'value': t.fips, 'label': t.name, 'caption': 'Town', 'selected': t in first}
                         for t in [*first, *rest]])],
    }


def _per_km2(count, area):
    return (Decimal(count) / area).quantize(Decimal('0.0001')) if area else None


def _density_text(value):
    """Two decimals; something above zero never reads as 0.00 (D129)."""
    if value is None:
        return '—'
    text = f'{value:,.2f}'
    return '<0.01' if value > 0 and text == '0.00' else text


def compare_table(filters, county):
    """The A-05 table and chart: the measure's count and density, then the other columns, town by town and county."""
    measure = filters['measure']
    rows, total = analyze.compare_counts(county, filters['towns'], filters['start'], filters['end'])
    extra = [key for key in ('monitoring_sites', 'exceedances') if key != measure]
    headings = {'monitoring_sites': 'Monitoring sites', 'exceedances': f'Exceedances {filters["period_text"]}'}

    def shown(row):
        return {'town': row['town'], 'count': f'{row[measure]:,}',
                'density': _density_text(_per_km2(row[measure], row['area'])),
                'extra': [f'{row[key]:,}' for key in extra]}

    per_km2 = filters['basis'] == 'per_km2'
    values = [float(_per_km2(r[measure], r['area']) or 0) if per_km2 else r[measure] for r in rows]
    label = filters['measure_name'] + (' per km²' if per_km2 else '')
    if measure == 'exceedances':
        label += f', {filters["period_text"]}'
    return {'rows': [shown(r) for r in rows], 'total': shown(total), 'extra_headings': [headings[k] for k in extra],
            'chart': {'label': label, 'towns': [r['town'].name for r in rows], 'values': values, 'whole': not per_km2}}


def compare_sources(county, filters):
    """The data sources behind the figures, Census (the land areas) among them, by name."""
    ids = analyze.compare_source_ids(county, filters['measure'])
    ids |= {r['data_source_id'] or r['site_data_source_id'] for r in analyze.exceedance_rows(
        list(Locality.objects.filter(level='town', parent=county).values_list('pk', flat=True)), None,
        filters['start'], filters['end'])}
    return list(DataSource.objects.filter(Q(pk__in=ids) | Q(name__startswith='Census TIGER')).order_by('name'))


@analyst_required
def compare(request):
    """A-05 Compare towns: 2 to 5 towns side by side on one measure, with the county (US-06). A GET form; provisional
    readings count towards exceedances only with ?provisional=1 (D46)."""
    county = _home_county()
    may_toggle, provisional = include_provisional(request)   # before any reading is read (D46/D52)
    filters, errors = compare_filters(request.GET, county)
    context = {
        'county': county, 'filters': filters, 'errors': errors, 'may_toggle': may_toggle, 'provisional': provisional,
        'towns': compare_pick(county, request.GET.getlist('town')), 'measures': COMPARE_MEASURES,
        'bases': COMPARE_BASES,
        'from_value': request.GET.get('from') or FIRST_DAY.isoformat(),
        'to_value': request.GET.get('to') or filters['today'].isoformat(),
    }
    if not errors and filters['towns']:
        kept = [(k, v) for k, v in export_hidden(request.GET) if k != 'provisional']   # never saved (D46)
        context['save'] = {'url': f'{reverse("web:saved_new")}?{urlencode(kept)}', 'hidden': kept,
                           'label': filters['label'], 'max': SavedComparison._meta.get_field('name').max_length}
        remember_run(request, 'compare', filters['label'], len(filters['towns']))
        context.update(compare_table(filters, county))
        context.update({
            'sources': [s.name for s in compare_sources(county, filters)],
            'export': {'url': export_url(request, 'compare'), 'count': len(filters['towns']) + 1,
                       'action': reverse('web:analyze_export', args=['compare']), 'noun': 'row',
                       'label': filters['label'], 'provisional': provisional,
                       'columns': ', '.join(COMPARE_COLUMNS), 'provenance_text': TOTALS_PROVENANCE,
                       'hidden': export_hidden(request.GET)},
        })
    return _render(request, 'analyze/compare.html', 'web:analyze_compare', context)


def compare_export(request, params):
    """A-05's export: a row per town, in the order picked, and one for the county (D130)."""
    county = _home_county()
    _may, provisional = include_provisional(request, params)
    filters, errors = compare_filters(params, county)
    if errors or not filters['towns']:
        return None

    def rows():
        found, total = analyze.compare_counts(county, filters['towns'], filters['start'], filters['end'])
        sources = compare_sources(county, filters)
        retrieved = analyze.sources_retrieved(s.pk for s in sources)
        names = '; '.join(s.name for s in sources)
        dates = '; '.join(f'{s.name}: {retrieved[s.pk].isoformat() if s.pk in retrieved else "not recorded"}'
                          for s in sources)
        measure = filters['measure']
        out = [[r['town'].name if r is not total else f'{county.name} (all towns)', r['town'].fips, r['area'],
                filters['measure_name'], r[measure], _per_km2(r[measure], r['area']), r['monitoring_sites'],
                r['exceedances'], filters['start'], filters['end'], names, dates] for r in [*found, total]]
        header = _export_header('town comparison', filters['label'], provisional, datetime.now(EASTERN), sources)
        header += ['per_km2 divides each count by the town’s land area (Census). Counts of pressures include sites '
                   'known only to their town.', SCREENING]
        return header, out

    return {'tool': 'compare', 'title': 'Compare towns', 'noun': 'row', 'url_name': 'web:analyze_compare',
            'label': filters['label'], 'provisional': provisional, 'count': len(filters['towns']) + 1,
            'columns': COMPARE_COLUMNS + COMPARE_PROVENANCE, 'data_columns': COMPARE_COLUMNS,
            'provenance_text': TOTALS_PROVENANCE, 'rows': rows}


# --- A-07 CSV export -------------------------------------------------------------------------------------------------
def export_url(request, tool):
    """The no-JS confirmation page for this tool's export, with the page's filters (not its page number)."""
    params = request.GET.copy()
    params.pop('page', None)
    url = reverse('web:analyze_export', args=[tool])
    return f'{url}?{params.urlencode()}' if params else url


def export_hidden(params):
    """The filters as (name, value) pairs, for the hidden inputs of the export's POST form."""
    return [(key, value) for key in params for value in params.getlist(key)
            if key not in ('page', 'csrfmiddlewaretoken')]


def _export_header(title, label, provisional, now, sources):
    lines = [f'{SYSTEM}: {title}', f'Filters: {label}',
             'Data: validated and provisional readings (provisional rows say so in data_status; they may change)'
             if provisional else 'Data: validated readings only',
             f'Exported: {now:%Y-%m-%d %H:%M} (America/New_York)']
    return lines + [f'Source: {source.name}. {source.attribution}' for source in sources]


def exceedance_export(request, params):
    """A-02's export: every row the filters give (not only the page shown), as on the page. None if the filters are
    not valid (the export page then sends the user back to the form)."""
    county = _home_county()
    _may, provisional = include_provisional(request, params)
    filters, errors = exceedance_filters(params, county)
    if errors:
        return None
    args = _exceedance_args(filters)

    def rows():
        found = analyze.exceedance_rows(*args)
        sources = {s.pk: s for s in DataSource.objects.filter(
            pk__in={r['data_source_id'] or r['site_data_source_id'] for r in found})}
        retrieved = csv_export.import_run_dates(r['import_run_id'] for r in found)
        out = []
        for r in found:
            source = sources[r['data_source_id'] or r['site_data_source_id']]
            out.append([
                str(r['period_start'].year) if r['statistic'] == 'annual_mean' else r['period_end'],
                site_display_name(r['site_name']), r['source_site_id'], r['town'], r['fips'], r['measure'],
                r['measure_code'], r['statistic'], r['n_readings'], r['censored'], r['value'], r['unit'],
                r['comparator'], r['limit'], r['water_class'], r['citation'], r['difference'], r['ratio'], r['status'],
                source.name, r['source_record_id'], r['import_run_id'], retrieved.get(r['import_run_id']),
            ])
        header = _export_header('exceedances', exceedance_label(filters), provisional, datetime.now(EASTERN),
                                sorted(sources.values(), key=lambda s: s.name)) + [SCREENING]
        return header, out

    return {'tool': 'exceedances', 'title': 'Exceedances', 'noun': 'exceedance', 'url_name': 'web:analyze_exceedances',
            'label': exceedance_label(filters), 'provisional': provisional,
            'count': analyze.exceedance_summary(*args)['exceedances'], 'columns': EXCEEDANCE_COLUMNS + PROVENANCE_COLUMNS,
            'data_columns': EXCEEDANCE_COLUMNS, 'provenance_text': READING_PROVENANCE, 'rows': rows}


def proximity_export(request, params):
    """A-03's export: every pressure found (not only the page shown). None if the filters are not valid or no site
    or town is chosen yet."""
    county = _home_county()
    include_provisional(request, params)   # no readings here, but keep the setting explicit, as on every page
    filters, errors = proximity_filters(params, county)
    if errors or filters['origin'] is None:
        return None
    found, error = _find_pressures(filters)
    if error:
        return None

    def rows():
        sources = {x.pk: x for x in DataSource.objects.filter(pk__in={r['data_source_id'] for r in found})}
        retrieved = analyze.sources_retrieved(sources)
        out = []
        for r in found:
            shown = pressure_display(r)
            town_only = r['precision'] == 'town'
            out.append([
                shown['name'], shown['type_label'], shown['details'], r['town'], r['fips'],
                None if town_only else Decimal(r['distance_m'] / 1000).quantize(Decimal('0.001')),
                None if town_only else Decimal(r['latitude']).quantize(Decimal('0.00001')),
                None if town_only else Decimal(r['longitude']).quantize(Decimal('0.00001')),
                'known only to the town' if town_only else 'exact',
                sources[r['data_source_id']].name, r['source_site_id'], retrieved.get(r['data_source_id']),
            ])
        header = _export_header('proximity', filters['label'], False, datetime.now(EASTERN),
                                sorted(sources.values(), key=lambda x: x.name))
        header.append('Distances: PostGIS geography (straight line on the earth’s surface), from the site, or from the '
                      'town’s boundary (inside it: 0). A spill known only to its town counts for that town alone, at 0, '
                      'with no distance or coordinates. Nearness is not evidence of an effect.')
        return header, out

    return {'tool': 'proximity', 'title': 'Proximity', 'noun': 'pressure', 'url_name': 'web:analyze_proximity',
            'label': filters['label'], 'provisional': False, 'count': len(found),
            'columns': PROXIMITY_COLUMNS + PROXIMITY_PROVENANCE, 'data_columns': PROXIMITY_COLUMNS,
            'provenance_text': SITE_PROVENANCE, 'rows': rows}


def trend_export(request, params):
    """A-04's export: the monthly or yearly means, with the summary in the file header."""
    county = _home_county()
    _may, provisional = include_provisional(request, params)
    filters, errors = trend_filters(params, county)
    if errors or filters['pair'] is None:
        return None
    try:
        with transaction.atomic():
            results = trend_results(filters)
    except DataError:
        return None
    pair, summary, unit = filters['pair'], results['summary'], filters['pair']['unit']
    source = pair_source(pair)

    def rows():
        retrieved = analyze.sources_retrieved([source.pk]).get(source.pk)
        out = [[p['label'], p['mean'].quantize(Decimal('0.000001')), unit, p['readings'], p['provisional'],
                {'a': 'A', 'b': 'B'}.get(p['period'], ''), source.name, retrieved] for p in results['series']]
        a1, a2, b1, b2 = filters['periods']
        header = _export_header('trends', trend_label(filters), provisional, datetime.now(EASTERN), [source])
        header += [
            f'Period A ({a1}–{a2}) mean: {format_number(summary["a_mean"])} {unit} over {summary["a_buckets"]} '
            f'{filters["by"]}s' if summary['a_mean'] is not None else f'Period A ({a1}–{a2}): no readings',
            f'Period B ({b1}–{b2}) mean: {format_number(summary["b_mean"])} {unit} over {summary["b_buckets"]} '
            f'{filters["by"]}s' if summary['b_mean'] is not None else f'Period B ({b1}–{b2}): no readings',
            f'Change between periods: {results["change"] or "not worked out"}',
            f'Trend: {results["slope"] or "not worked out"} {unit} per decade (least-squares slope through the '
            f'{filters["by"]}ly means × 10; a summary, not a forecast)',
        ]
        return header, out

    return {'tool': 'trends', 'title': 'Trends', 'noun': f'{filters["by"]}ly mean', 'url_name': 'web:analyze_trends',
            'label': trend_label(filters), 'provisional': provisional, 'count': len(results['series']),
            'columns': TREND_COLUMNS + TREND_PROVENANCE, 'data_columns': TREND_COLUMNS,
            'provenance_text': MEAN_PROVENANCE, 'rows': rows}


EXPORTS = {'exceedances': exceedance_export, 'proximity': proximity_export, 'trends': trend_export,
           'compare': compare_export}


@require_http_methods(['GET', 'POST'])
@analyst_required
def export(request, tool):
    """A-07. GET: the confirmation page (what the dialog says, for browsers without JavaScript). POST: the file, with
    its core_exportlog row written first in the same transaction; a GET never downloads or logs anything."""
    if tool not in EXPORTS:
        raise Http404
    params = (request.POST if request.method == 'POST' else request.GET).copy()
    for key in ('csrfmiddlewaretoken', 'page'):
        params.pop(key, None)
    # The filters are logged as JSON, which can't hold a NUL (%00): no form of ours sends one.
    if any('\x00' in text for key in params for text in (key, *params.getlist(key))):
        return redirect(f'web:analyze_{tool}')
    spec = EXPORTS[tool](request, params)
    if spec is None:
        back = reverse(f'web:analyze_{tool}')
        return redirect(f'{back}?{params.urlencode()}' if params else back)
    if request.method == 'GET':
        back = reverse(spec['url_name'])
        return _render(request, 'analyze/export_confirm.html', spec['url_name'], {
            'export': {'action': request.path, 'count': spec['count'], 'noun': spec['noun'], 'label': spec['label'],
                       'provisional': spec['provisional'], 'hidden': export_hidden(params),
                       'columns': ', '.join(spec['data_columns']), 'provenance_text': spec['provenance_text'],
                       'back': f'{back}?{params.urlencode()}' if params else back},
            'title': spec['title']})
    header, rows = spec['rows']()
    content = csv_export.build_csv(header, spec['columns'], rows)
    csv_export.log_export(request.user, tool, {'label': spec['label'], 'provisional': spec['provisional'],
                                               'params': {key: params.getlist(key) for key in params}},
                          len(rows), content)
    response = HttpResponse(content, content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="allegany-{tool}-{_today().isoformat()}.csv"'
    response['Cache-Control'] = 'no-store'
    return response
