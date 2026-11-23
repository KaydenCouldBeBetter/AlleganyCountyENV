"""Public pages. Every query runs as envdb_web inside DatabaseIdentityMiddleware's transaction,
so row-level security decides what each visitor sees (Public: validated readings only)."""
from django.shortcuts import get_object_or_404, render

from core.models import Locality


def home(request):
    """P-01 Home with map."""
    return render(request, 'pages/home.html')


def town_list(request):
    """P-02 Towns list."""
    towns = Locality.objects.filter(level='town').order_by('name')
    return render(request, 'towns/list.html', {'towns': towns})


def town_detail(request, fips):
    """P-03 Town summary. Only towns: the county's FIPS (or anything else) is a 404."""
    town = get_object_or_404(Locality.objects.select_related('parent'), level='town', fips=fips)
    return render(request, 'towns/detail.html', {'town': town})


def methods(request):
    """G-11 Methods and disclaimer."""
    return render(request, 'pages/methods.html')
