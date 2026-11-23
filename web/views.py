"""Public pages. Every query runs as envdb_web inside DatabaseIdentityMiddleware's transaction,
so row-level security decides what each visitor sees (Public: validated readings only)."""
from collections import Counter

from django.conf import settings
from django.shortcuts import get_object_or_404, render

from core.models import Locality

from .display import MAP_LAYERS
from .queries import map_sites, town_outlines

LAYER_GROUPS = [('monitoring', 'Measured conditions'), ('pressure', 'Pressures')]


def _view_url(request, view):
    """The same page in the other view (?view=table), keeping every other parameter (layers, q)."""
    params = request.GET.copy()
    if view == 'table':
        params['view'] = 'table'
    else:
        params.pop('view', None)
    return f'?{params.urlencode()}' if params else request.path


def home(request):
    """P-01 Home with map, or the equivalent table of towns (?view=table).

    ?layers=code,code lists the visible layers (absent: all on; unknown codes ignored). Only site types
    with sites in the county get a layer at all.
    """
    county = get_object_or_404(Locality, level='county', fips=settings.HOME_COUNTY_FIPS)
    view = 'table' if request.GET.get('view') == 'table' else 'map'
    sites = map_sites(county)
    props = [f['properties'] for f in sites['features']]

    per_type = Counter(p['type'] for p in props)
    requested = request.GET.get('layers')
    visible = set(requested.split(',')) if requested is not None else None
    layers = [{'code': code, 'label': label, 'legend': legend, 'group': group, 'count': per_type[code],
               'on': visible is None or code in visible}
              for code, label, legend, group in MAP_LAYERS if per_type[code]]
    layer_groups = [(title, [l for l in layers if l['group'] == group]) for group, title in LAYER_GROUPS]

    context = {
        'county': county,
        'view': view,
        'map_url': _view_url(request, 'map'),
        'table_url': _view_url(request, 'table'),
        'layer_groups': [(title, group_layers) for title, group_layers in layer_groups if group_layers],
        'layers_json': layers,
    }
    if view == 'map':
        context['towns_geojson'] = town_outlines(county)
        context['sites_geojson'] = sites
    else:
        per_town = Counter((p['town_fips'], p['kind']) for p in props)
        context['town_rows'] = [{'town': town, 'monitoring': per_town[(town.fips, 'monitoring')],
                                 'pressure': per_town[(town.fips, 'pressure')]}
                                for town in county.children.filter(level='town').order_by('name')]
        context['has_pressures'] = any(l['group'] == 'pressure' for l in layers)
    return render(request, 'pages/home.html', context)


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
