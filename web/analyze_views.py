"""Analyze (A-01 to A-04): tools for signed-in Analysts, Stewards and Admins (docs/session-9-analyst-plan.md).

Every view is wrapped in analyst_required. Like the public pages, every query runs as envdb_web inside
DatabaseIdentityMiddleware's transaction, so row-level security decides what each user sees.
"""
from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from core.models import ExportLog, Locality

from .sites import EASTERN
from .views import may_analyze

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


def _render(request, template, tool, context=None):
    return render(request, template, {'tools': TOOLS, 'tool': tool, **(context or {})})


@analyst_required
def index(request):
    """A-01 Analyze hub: a card per tool with its last run, and the user's recent exports."""
    return _render(request, 'analyze/index.html', 'web:analyze',
                   {'cards': _cards(request), 'exports': _recent_exports(request.user)})


@analyst_required
def exceedances(request):
    """A-02 Exceedances. So far only the town picker (step 3); the results come in steps 4 and 5."""
    towns = town_pick(_home_county(), set(request.GET.getlist('town')))
    return _render(request, 'analyze/exceedances.html', 'web:analyze_exceedances', {'towns': towns})


@analyst_required
def proximity(request):
    """A-03 Proximity."""
    return _render(request, 'analyze/proximity.html', 'web:analyze_proximity')


@analyst_required
def trends(request):
    """A-04 Trends."""
    return _render(request, 'analyze/trends.html', 'web:analyze_trends')
