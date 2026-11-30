"""Analyze (A-01 to A-04): tools for signed-in Analysts, Stewards and Admins (docs/session-9-analyst-plan.md).

Every view is wrapped in analyst_required. Like the public pages, every query runs as envdb_web inside
DatabaseIdentityMiddleware's transaction, so row-level security decides what each user sees.
"""
from datetime import date, datetime
from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.models import DataSource, ExportLog, Locality

from . import analyze, export as csv_export
from .display import STATUS_BADGES, censored_value, format_number, join_words, site_display_name
from .sites import EASTERN, pager
from .views import include_provisional, may_analyze

# The tabs, in the mockup's order (A-01). Compare towns (A-05) joins them when it is built.
TOOLS = [
    ('web:analyze', 'Overview'),
    ('web:analyze_exceedances', 'Exceedances'),
    ('web:analyze_proximity', 'Proximity'),
    ('web:analyze_trends', 'Trends'),
]

# The hub's cards (A-01): tool key (as in core_exportlog.tool), URL name, title, description.
CARDS = [
    ('exceedances', 'web:analyze_exceedances', 'Exceedances',
     'Find readings above (or below) their standards, by town, site, measure and date.'),
    ('proximity', 'web:analyze_proximity', 'Proximity',
     'List oil and gas wells, spills and cleanup sites within a distance of a site or town.'),
    ('trends', 'web:analyze_trends', 'Trends',
     'Compare monthly or yearly averages between two periods and see the change per decade.'),
]
LAST_RUN_KEY = 'analyze_last_run'
RECENT_EXPORTS = 5
MAX_TOWNS = 5  # A-02: "Up to 5 towns"
FIRST_DAY = date(2016, 1, 1)  # observations are kept from 2016 (requirements section 2); no exceedance is newer than 2024
PAGE_SIZE = 50
SYSTEM = 'Allegany County Environmental Data System'
SCREENING = ('Screening comparisons with New York’s water quality standards (6 NYCRR Part 703), by each site’s water '
             'class; not findings of a violation.')
# A-07: the columns of each export. Provenance comes last on every tool.
PROVENANCE_COLUMNS = ['source', 'source_record_id', 'import_run', 'retrieved']
EXCEEDANCE_COLUMNS = ['date', 'site', 'site_id_at_source', 'town', 'town_fips', 'measure', 'measure_code', 'statistic',
                      'readings_in_mean', 'value_flag', 'value', 'unit', 'comparator', 'limit', 'water_class',
                      'citation', 'difference', 'ratio', 'data_status', *PROVENANCE_COLUMNS]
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
        errors.append(('pick-town', 'Towns', 'choose towns from the list'))
    chosen = [towns[f] for f in asked if f in towns]
    if len(chosen) > MAX_TOWNS:
        errors.append(('pick-town', 'Towns', f'choose up to {MAX_TOWNS} towns (you chose {len(chosen)})'))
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
                   {'cards': _cards(request), 'exports': _recent_exports(request.user)})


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
                       'columns': ', '.join(EXCEEDANCE_COLUMNS[:-len(PROVENANCE_COLUMNS)]),
                       'hidden': export_hidden(request.GET)},
            'summary': summary, 'pager': pages, 'sources': [s.name for s in sources],
            'rows': [exceedance_display(r, filters['today']) for r in rows],
            'active': _active_filters(request, filters, provisional, county),
        })
    return _render(request, 'analyze/exceedances.html', 'web:analyze_exceedances', context)


@analyst_required
def proximity(request):
    """A-03 Proximity."""
    return _render(request, 'analyze/proximity.html', 'web:analyze_proximity')


@analyst_required
def trends(request):
    """A-04 Trends."""
    return _render(request, 'analyze/trends.html', 'web:analyze_trends')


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
            'count': analyze.exceedance_summary(*args)['exceedances'], 'columns': EXCEEDANCE_COLUMNS, 'rows': rows}


EXPORTS = {'exceedances': exceedance_export}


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
    spec = EXPORTS[tool](request, params)
    if spec is None:
        back = reverse(f'web:analyze_{tool}')
        return redirect(f'{back}?{params.urlencode()}' if params else back)
    if request.method == 'GET':
        back = reverse(spec['url_name'])
        return _render(request, 'analyze/export_confirm.html', spec['url_name'], {
            'export': {'action': request.path, 'count': spec['count'], 'noun': spec['noun'], 'label': spec['label'],
                       'provisional': spec['provisional'], 'hidden': export_hidden(params),
                       'columns': ', '.join(spec['columns'][:-len(PROVENANCE_COLUMNS)]),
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
