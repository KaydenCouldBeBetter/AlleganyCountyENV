"""Public pages. Every query runs as envdb_web inside DatabaseIdentityMiddleware's transaction,
so row-level security decides what each visitor sees (Public: validated readings only)."""
from collections import Counter

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from core.context_processors import ROLE_ORDER
from core.models import Locality, Site

from .display import MAP_LAYERS, format_number, join_words, site_display_name, status_display
from .queries import map_sites, town_nearest, town_outlines, town_pressures, town_status
from .search import search, towns_matching
from .sites import LABELS as SITE_LABELS
from .sites import (latest_flow, nearest_monitoring, pressure_facts, pressures_near, readings_table, site_header,
                    site_selection, source_retrieved)

LAYER_GROUPS = [('monitoring', 'Measured conditions'), ('pressure', 'Pressures')]
MAX_QUERY = 100  # characters; longer search text is cut, never folded or matched in full


def _home_county():
    return get_object_or_404(Locality, level='county', fips=settings.HOME_COUNTY_FIPS)


def _view_url(request, view):
    """The same page in the other view (?view=table), keeping every other parameter (layers, q)."""
    params = request.GET.copy()
    if view == 'table':
        params['view'] = 'table'
    else:
        params.pop('view', None)
    return f'?{params.urlencode()}' if params else request.path


def _without(request, key):
    """This page's URL without one parameter (e.g. the filter's ?q=), keeping the rest."""
    params = request.GET.copy()
    params.pop(key, None)
    return f'{request.path}?{params.urlencode()}' if params else request.path


def _parse_sort(raw, valid_keys):
    """Parse a ?sort= value into (key, direction).

    `valid_keys` is the list of recognised column codes ('name', 'monitoring',
    and any pressure layer codes present).  Returns ('name', 'asc') for any
    missing, empty or unknown value.
    """
    if not raw:
        return ('name', 'asc')
    if raw.startswith('-'):
        key = raw[1:]
        direction = 'desc'
    else:
        key = raw
        direction = 'asc'
    if key not in valid_keys:
        return ('name', 'asc')
    return (key, direction)


def _sort_url(request, sort_key, sort_dir):
    """A column header's sort link, keeping every other parameter."""
    params = request.GET.copy()
    if sort_key == 'name' and sort_dir == 'asc':
        params.pop('sort', None)
    else:
        params['sort'] = f'{"-" if sort_dir == "desc" else ""}{sort_key}'
    return f'{request.path}?{params.urlencode()}'


# D65: oil and gas wells (~2,700) get their own on-demand dot layer later. Until then they stay off the maps;
# the town tables and the pressures panel still count them.
OFF_MAP_TYPES = {'oil_gas_well'}


def _on_map(sites):
    """map_sites() without what is not drawn as a marker: the OFF_MAP_TYPES, and sites known only to their town
    (D67), whose point is a stand-in, not a place."""
    return {**sites, 'features': [f for f in sites['features'] if f['properties']['type'] not in OFF_MAP_TYPES
                                  and not f['properties'].get('town_only')]}


def _layers(props, requested):
    """One layer per site type that has sites, in panel order. `requested` is ?layers= (None: all on)."""
    per_type = Counter(p['type'] for p in props)
    visible = set(requested.split(',')) if requested is not None else None
    return [{'code': code, 'label': label, 'legend': legend, 'group': group, 'count': per_type[code],
             'on': visible is None or code in visible}
            for code, label, legend, group in MAP_LAYERS if per_type[code]]


def _town_table(county, props, layers, q, sort_raw, request):
    """Context for includes/town_table.html (P-01 table view, P-02 Towns list).

    Every site type counts, whatever ?layers= says: the table is the map's full equivalent. ?q= keeps the towns
    whose name, or one of whose monitoring sites' names, contains the query (web.search.towns_matching).
    """
    per_town = Counter((p['town_fips'], p['type']) for p in props)
    site_names = {}
    for p in props:
        if p['kind'] == 'monitoring':
            site_names.setdefault(p['town_fips'], []).append(p['name'])
    monitoring = [l for l in layers if l['group'] == 'monitoring']
    pressures = [l for l in layers if l['group'] == 'pressure']  # one column each, in panel order
    towns = list(county.children.filter(level='town').order_by('name'))
    keep = towns_matching(county, q)
    # Build valid sort keys: 'name', 'monitoring', and each pressure layer code.
    valid_keys = ['name', 'monitoring'] + [l['code'] for l in pressures]
    sort_key, sort_dir = _parse_sort(sort_raw, valid_keys)

    # Pre-compute aria-sort values per column.
    def _aria_for(key):
        if sort_key == key and sort_dir == 'desc':
            return 'descending'
        elif sort_key == key:
            return 'ascending'
        return ''
    for l in pressures:
        l['aria_sort'] = _aria_for(l['code'])
        l['sort_url'] = _sort_url(request, l['code'],
            'asc' if sort_key == l['code'] and sort_dir == 'desc' else 'desc')

    rows = [{
        'town': town,
        'monitoring': sum(per_town[(town.fips, l['code'])] for l in monitoring),
        'pressures': [per_town[(town.fips, l['code'])] for l in pressures],
        # Every row is sent; rows the filter drops are hidden, so the live filter (static/js/spotlight.js)
        # can bring them back. search_text is what both filters match: the town's name and its monitoring
        # sites' names, one per line so a query never matches across two names.
        'shown': keep is None or town.fips in keep,
        'search_text': '\n'.join([town.name, *site_names.get(town.fips, [])]),
    } for town in towns]

    # Apply sort: start from name order (stable), then sort by the chosen column.
    if sort_key == 'name':
        if sort_dir == 'desc':
            rows = list(reversed(rows))
    else:
        # Count column: sort by it, ties broken by name A-Z (stable reverse gives Z-A within ties).
        if sort_key in ('monitoring',):
            rows = sorted(rows, key=lambda r: r[sort_key], reverse=(sort_dir == 'desc'))
        else:
            # Pressure layer code: index into the pressures list at the layer's position.
            layer_idx = next(i for i, l in enumerate(pressures) if l['code'] == sort_key)
            rows = sorted(rows, key=lambda r: r['pressures'][layer_idx], reverse=(sort_dir == 'desc'))

    # Build sort label for the caption.
    if sort_key == 'name':
        if sort_dir == 'desc':
            sort_caption = 'sorted by name, Z to A'
        else:
            sort_caption = 'sorted by name'
    else:
        # Find the label for this column.
        if sort_key == 'monitoring':
            col_label = 'monitoring sites'
        else:
            col_label = next((l['label'] for l in pressures if l['code'] == sort_key), sort_key)
        if sort_dir == 'desc':
            sort_caption = f'sorted by {col_label.lower()}, most first'
        else:
            sort_caption = f'sorted by {col_label.lower()}, fewest first'

    # Compute header URLs: the sorted column flips direction, others start ascending.
    name_sort_dir = 'desc' if sort_key == 'name' and sort_dir == 'asc' else 'asc'
    monitoring_sort_dir = 'asc' if sort_key == 'monitoring' and sort_dir == 'desc' else 'desc'
    name_aria = _aria_for('name')
    monitoring_aria = _aria_for('monitoring')

    return {
        'q': q.strip(),
        'town_total': len(towns),
        'town_shown': sum(r['shown'] for r in rows),
        'pressure_layers': pressures,
        'monitoring_note': join_words(l['label'].lower() for l in monitoring),
        'sort_key': sort_key,
        'sort_dir': sort_dir,
        'sort_caption': sort_caption,
        'town_rows': rows,
        'name_sort_url': _sort_url(request, 'name', name_sort_dir),
        'monitoring_sort_url': _sort_url(request, 'monitoring', monitoring_sort_dir),
        'name_aria': name_aria,
        'monitoring_aria': monitoring_aria,
    }


def home(request):
    """P-01 Home with map, or the equivalent table of towns (?view=table, filtered by ?q=).

    ?layers=code,code lists the visible layers (absent: all on; unknown codes ignored). Only site types
    with sites in the county get a layer at all.
    """
    county = _home_county()
    view = 'table' if request.GET.get('view') == 'table' else 'map'
    sites = map_sites(county)
    if view == 'map':
        sites = _on_map(sites)
    props = [f['properties'] for f in sites['features']]
    layers = _layers(props, request.GET.get('layers'))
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
        # ?town=<fips> (P-03 "Open on the full map"): fit to and outline that town; only a real town's FIPS is used.
        town = request.GET.get('town', '')
        fips = {f['properties']['fips'] for f in context['towns_geojson']['features']}
        context['focus_fips'] = town if town in fips else ''
    else:
        context.update(_town_table(county, props, layers, request.GET.get('q', '')[:MAX_QUERY],
                                   request.GET.get('sort', ''), request))
        context['clear_url'] = _without(request, 'q')
        context['spot_hidden'] = [(k, v) for k, v in request.GET.items() if k != 'q']  # keep view=table, layers
    return render(request, 'pages/home.html', context)


def search_results(request):
    """Spotlight results as JSON (/search/?q=), for static/js/spotlight.js. Same county as the home map."""
    response = JsonResponse(search(_home_county(), request.GET.get('q', '')[:MAX_QUERY]))
    response['Cache-Control'] = 'no-store'  # results change with every import
    return response


def town_list(request):
    """P-02 Towns list: the rich table of towns, filtered by ?q= (also the no-JS target of the home search)."""
    county = _home_county()
    props = [f['properties'] for f in map_sites(county)['features']]
    context = {'county': county, 'clear_url': _without(request, 'q'),
               'spot_hidden': [(k, v) for k, v in request.GET.items() if k != 'q'],
               **_town_table(county, props, _layers(props, None), request.GET.get('q', '')[:MAX_QUERY],
                             request.GET.get('sort', ''), request)}
    return render(request, 'towns/list.html', context)


def _status_rows(rows):
    """web.queries.town_status rows with their wording (value with < or >, compared with, badge), for
    includes/status_table.html. Shared by the town page and the site page so both word a reading alike."""
    for row in rows:
        row.update(status_display(row))
        row['code'] = row['site_code'].replace('-', ' ', 1)  # 'USGS-04221000' -> 'USGS 04221000'
    return rows


def town_detail(request, fips):
    """P-03 Town summary. Only towns: the county's FIPS (or anything else) is a 404.

    Latest readings are the town's own sites', or, for a town without one, the nearest site's (no-site state).
    """
    town = get_object_or_404(Locality.objects.select_related('parent'), level='town', fips=fips)
    county = town.parent
    nearest = town_nearest(town)
    if nearest['sites_in_town']:
        status = town_status(town.pk)
    elif nearest['site_id']:
        status = town_status(nearest['locality_id'], nearest['site_id'])
    else:
        status = []
    status = _status_rows(status)
    pressures = town_pressures(town)
    for p in pressures:
        for key in ('per_km2', 'county_per_km2'):
            p[f'{key}_text'] = format_number(round(p[key], 2)) if p[key] is not None else None
    sites = _on_map(map_sites(county))
    props = [f['properties'] for f in sites['features']]
    return render(request, 'towns/detail.html', {
        'town': town,
        'nearest': nearest,
        'pressures': pressures,
        'status_rows': status,
        'any_live': any(r['live'] for r in status),
        'any_newer': any(r['newer_hidden'] for r in status),
        'towns_geojson': town_outlines(county),
        'sites_geojson': sites,
        'layers_json': _layers(props, None),
    })


def _may_include_provisional(user):
    """Analysts, Stewards and Admins may ask for provisional readings (US-10, D46); Public may not. An inactive user
    counts as Public, as app_role() does. Convenience only: RLS still hides provisional rows from Public (D14)."""
    return (user.is_authenticated and user.is_active
            and user.groups.filter(name__in=ROLE_ORDER).exists())


def include_provisional(request):
    """D46/D52: provisional readings are used only when the URL says ?provisional=1 and the user may ask for them.
    Never saved: the next visit without the parameter is off. Sets the transaction-local app.include_provisional,
    which analysis.usable_observation reads, so every query on the page agrees. Always set, 'on' or empty, like
    app.user_id in the identity middleware: never rely on it being unset. Returns (may_ask, on)."""
    may_ask = _may_include_provisional(request.user)
    on = may_ask and request.GET.get('provisional') == '1'
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.include_provisional', %s, true)", ['on' if on else ''])
    return may_ask, on


def site_detail(request, pk):
    """P-04 / P-05 Site detail for a monitoring site: water-quality site, stream gage or groundwater well.

    Every site is public (RLS read_all on core_site); an unknown id is a 404. Pressure sites get their own page
    (P-06, sites/pressure_detail.html) in a later step; until then they are a 404 too.
    """
    site = get_object_or_404(Site.objects.select_related('site_type', 'locality__parent', 'water_class', 'data_source'),
                             pk=pk)
    if site.site_type.kind != 'monitoring':
        return _pressure_detail(request, site)
    # Before any reading is queried, so Latest results, counts, table and chart all agree (D46/D52).
    may_toggle, provisional = include_provisional(request)
    # "Latest results" (Kayden, Nov 25): the town page's status rows, for this site only.
    latest = _status_rows(town_status(site.locality_id, site.pk))
    header = site_header(site)
    selection = site_selection(site, header['measures'], request.GET)       # ?measure= &period= (D79)
    return render(request, 'sites/detail.html', {
        'site': site,
        'town': site.locality,
        'header': header,
        'selection': selection,
        'table': readings_table(site, selection, request.GET) if selection else None,   # ?page=
        'near': pressures_near(site),
        'latest_rows': latest,
        'flow': latest_flow(latest),                                       # P-05 "Latest daily flow"
        'may_toggle': may_toggle,                                          # "Include provisional data" (D46)
        'provisional': provisional,
        'any_live': any(r['live'] for r in latest),
        'any_newer': any(r['newer_hidden'] for r in latest),
    })


def _pressure_detail(request, site):
    """P-06 Pressure site: an oil and gas well, a cleanup site or a spill (sites/pressure_detail.html).

    The map is the town map (static/js/county-map.js) focused on the site's town, with the site and its nearest
    monitoring sites. One well marker is drawn here although wells stay off the full maps (D65: that is about 2,700
    markers). A spill known only to its town has no marker and no distances (D67).
    """
    nearest = nearest_monitoring(site)
    ids = [n['site_id'] for n in nearest] + ([] if site.location_precision == 'town' else [site.pk])
    sites = map_sites(site.locality.parent, ids=ids)
    props = [f['properties'] for f in sites['features']]
    return render(request, 'sites/pressure_detail.html', {
        'site': site,
        'town': site.locality,
        'type_label': SITE_LABELS.get(site.site_type_id, site.site_type.name),
        'name': site_display_name(site.name),
        'retrieved': source_retrieved(site),
        'details': pressure_facts(site),
        'nearest': nearest,
        'towns_geojson': town_outlines(site.locality.parent),
        'sites_geojson': sites,
        'layers_json': _layers(props, None),
    })


def methods(request):
    """G-11 Methods and disclaimer."""
    return render(request, 'pages/methods.html')
