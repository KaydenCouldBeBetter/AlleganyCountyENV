"""Analyze (A-01 to A-04): tools for signed-in Analysts, Stewards and Admins (docs/session-9-analyst-plan.md).

Every view is wrapped in analyst_required. Like the public pages, every query runs as envdb_web inside
DatabaseIdentityMiddleware's transaction, so row-level security decides what each user sees.
"""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from .views import may_analyze

# The tabs, in the mockup's order (A-01). Compare towns (A-05) joins them when it is built.
TOOLS = [
    ('web:analyze', 'Overview'),
    ('web:analyze_exceedances', 'Exceedances'),
    ('web:analyze_proximity', 'Proximity'),
    ('web:analyze_trends', 'Trends'),
]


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


def _render(request, template, tool, context=None):
    return render(request, template, {'tools': TOOLS, 'tool': tool, **(context or {})})


@analyst_required
def index(request):
    """A-01 Analyze hub."""
    return _render(request, 'analyze/index.html', 'web:analyze')


@analyst_required
def exceedances(request):
    """A-02 Exceedances."""
    return _render(request, 'analyze/exceedances.html', 'web:analyze_exceedances')


@analyst_required
def proximity(request):
    """A-03 Proximity."""
    return _render(request, 'analyze/proximity.html', 'web:analyze_proximity')


@analyst_required
def trends(request):
    """A-04 Trends."""
    return _render(request, 'analyze/trends.html', 'web:analyze_trends')
