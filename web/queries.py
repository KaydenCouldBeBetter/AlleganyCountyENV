"""Map data for the public pages, as GeoJSON-ready dicts for {% json_script %}.

Every query runs as envdb_web inside the request's transaction, so row-level security applies.
"""
from django.db import connection
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse

from core.models import DataSource, Observation, Site, Watch

from .display import MAP_LAYERS, site_display_name

# Degrees, for ST_CoverageSimplify. Measured on the 29 Allegany towns (Nov 23, 2026): 77 KB of GeoJSON
# becomes 23 KB, no boundary moves more than 22 m, and neighbouring towns still share identical edges
# (zero overlap). Simplifying each town on its own instead left 0.3-0.5 km² of slivers between towns.
SIMPLIFY_TOLERANCE = 0.0005
# 5 decimal places of a degree is about 1 m: finer than any map zoom the pages use.
COORD_DECIMALS = 5


def sources_shown():
    """The data sources to credit, by name: all of them, except that Manual entry (0030) appears only once it supplies
    a site or a reading. Row-level security applies, so Public sees it only once one of its readings is validated (or
    it has a site)."""
    return DataSource.objects.filter(
        ~Q(name=DataSource.MANUAL)
        | Exists(Site.objects.filter(data_source=OuterRef('pk')))
        | Exists(Observation.objects.filter(data_source=OuterRef('pk')))).order_by('name')


def follow_button(target_value, **target):
    """What includes/follow.html needs (A-08): the target, and the user's watch of it if there is one. Row-level
    security leaves only your own watches."""
    return {'target': target_value, 'watch': Watch.objects.filter(**target).values_list('pk', flat=True).first()}


TOWN_OUTLINES_SQL = """
SELECT json_build_object(
    'type', 'FeatureCollection',
    'features', coalesce(json_agg(json_build_object(
        'type', 'Feature',
        'geometry', ST_AsGeoJSON(t.outline, %(decimals)s)::json,
        'properties', json_build_object('name', t.name, 'fips', t.fips)
    ) ORDER BY t.name), '[]'::json))
FROM (
    SELECT name, fips, ST_CoverageSimplify(boundary, %(tolerance)s) OVER () AS outline
    FROM core_locality
    WHERE level = 'town' AND parent_id = %(county_id)s
) AS t
"""


def town_outlines(county):
    """The county's towns as a simplified GeoJSON FeatureCollection, sorted by name.

    Properties: name, fips, url (the town's summary page).
    """
    with connection.cursor() as cursor:
        cursor.execute(TOWN_OUTLINES_SQL, {
            'county_id': county.pk, 'tolerance': SIMPLIFY_TOLERANCE, 'decimals': COORD_DECIMALS,
        })
        collection = cursor.fetchone()[0]  # psycopg returns json as Python objects
    for feature in collection['features']:
        props = feature['properties']
        props['url'] = reverse('web:town_detail', args=[props['fips']])
    return collection


def map_sites(county, ids=None):
    """Every site in the county's towns (or only those in `ids`) as a GeoJSON FeatureCollection of points, sorted by
    name.

    Properties: id, name (tidied for display, web.display), type (SiteType code, which picks the marker),
    kind (monitoring or pressure), url (the site's page), town, town_fips, and town_only: true on sites known only
    to their town (D67), whose point is a stand-in; they count in the town tables but are never drawn
    (web.views._on_map).
    """
    sites = (Site.objects.filter(locality__parent=county)
             .select_related('site_type', 'locality')
             .order_by('name', 'id'))
    if ids is not None:
        sites = sites.filter(pk__in=ids)
    # reverse() once, not per site (~13 µs each: ~60 ms for the county's ~4,400 sites); the id ends the URL.
    site_url = reverse('web:site_detail', args=[0]).removesuffix('0/')
    return {
        'type': 'FeatureCollection',
        'features': [{
            'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': [round(site.location.x, COORD_DECIMALS),
                                                          round(site.location.y, COORD_DECIMALS)]},
            'properties': {'id': site.pk, 'name': site_display_name(site.name), 'type': site.site_type.code,
                           'kind': site.site_type.kind, 'url': f'{site_url}{site.pk}/',
                           'town': site.locality.name, 'town_fips': site.locality.fips,
                           **({'town_only': True} if site.location_precision == 'town' else {})},
        } for site in sites],
    }


def town_table_sites(county):
    """Names, types and town FIPS for counts and search in the town list and CSV."""
    sites = (Site.objects.filter(locality__parent=county)
             .order_by('name', 'id')
             .values_list('name', 'site_type_id', 'site_type__kind', 'locality__fips'))
    return [{'name': site_display_name(name), 'type': site_type, 'kind': kind, 'town_fips': town_fips}
            for name, site_type, kind, town_fips in sites]


# --- P-03 town summary -------------------------------------------------------------------------------------

LIVE_DAYS = 3  # a series that reported within this many days (Eastern) counts as live (D62)


def town_pressures(town):
    """Pressure types with data anywhere in the town's county, in panel order: this town's count and density,
    and the county-wide density for comparison (analysis.town_pressure_density, zero rows included)."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT t.site_type_code, t.site_count, t.per_km2, c.per_km2
            FROM analysis.town_pressure_density t
            JOIN analysis.town_pressure_density c ON c.locality_id = %(county)s AND c.site_type_code = t.site_type_code
            WHERE t.locality_id = %(town)s AND c.site_count > 0""", {'town': town.pk, 'county': town.parent_id})
        found = {code: (count, per_km2, county) for code, count, per_km2, county in cursor.fetchall()}
    return [{'code': code, 'label': label, 'count': found[code][0], 'per_km2': found[code][1],
             'county_per_km2': found[code][2]}
            for code, label, _legend, group in MAP_LAYERS if group == 'pressure' and code in found]


STATUS_SQL = """
SELECT t.site_id, s.name, s.site_type_id, s.source_site_id, t.parameter_id, p.name, u.symbol, t.local_date, t.value,
       t.lower_limit, t.upper_limit, t.citation, t.p10, t.p90, t.baseline_first_year, t.baseline_last_year, t.condition,
       t.censored,
       s.water_class_id IS NULL,                                                         -- site not classified (D73)
       EXISTS (SELECT 1 FROM core_standard st WHERE st.parameter_id = t.parameter_id),   -- a standard in some class
       t.status                                                                           -- the reading's status (D46)
FROM analysis.town_latest_status t
JOIN core_site s ON s.id = t.site_id
JOIN core_parameter p ON p.id = t.parameter_id
JOIN core_unit u ON u.id = p.canonical_unit_id
WHERE t.locality_id = %(locality)s AND (%(site)s::bigint IS NULL OR t.site_id = %(site)s)
ORDER BY s.name, p.name
"""
STATUS_FIELDS = ('site_id', 'site_name', 'site_type', 'site_code', 'parameter_id', 'parameter', 'unit', 'date', 'value',
                 'lower_limit', 'upper_limit', 'citation', 'p10', 'p90', 'baseline_first_year', 'baseline_last_year',
                 'condition', 'censored', 'unclassified', 'has_standard', 'status')


def town_status(locality_id, site_id=None):
    """Latest usable reading per site and measure in a town (analysis.town_latest_status, which the caller's RLS
    limits: Public sees validated readings only), optionally for one site.

    Each row also has live (the series reported within LIVE_DAYS) and newer_hidden (the series has readings
    newer than the one shown, e.g. provisional ones Public cannot see), from public.series_last_reported (D62).
    """
    with connection.cursor() as cursor:
        cursor.execute(STATUS_SQL, {'locality': locality_id, 'site': site_id})
        rows = [dict(zip(STATUS_FIELDS, r, strict=True)) for r in cursor.fetchall()]
        if not rows:
            return []
        cursor.execute("SELECT site_id, parameter_id, last_reported, (now() AT TIME ZONE 'America/New_York')::date "
                       "FROM public.series_last_reported(%s::bigint[])", [sorted({r['site_id'] for r in rows})])
        last = {(s, p): (day, today) for s, p, day, today in cursor.fetchall()}
    for row in rows:
        row['site_name'] = site_display_name(row['site_name'])
        day, today = last.get((row['site_id'], row['parameter_id']), (None, None))
        row['last_reported'] = day
        row['live'] = day is not None and (today - day).days <= LIVE_DAYS
        row['newer_hidden'] = day is not None and day > row['date']
    return rows


COMPASS = ('north', 'northeast', 'east', 'southeast', 'south', 'southwest', 'west', 'northwest')


def town_nearest(town):
    """Monitoring sites in the town and, when there are none, the nearest one (analysis.nearest_monitoring_site:
    distance from the town's edge). Returns {sites_in_town, site_id, site_name, site_type, town_name, town_fips,
    locality_id, distance_km, direction}; the site keys are None if the county has no monitoring site at all."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT n.sites_in_town, n.site_id, s.name, s.site_type_id, l.name, l.fips, n.site_locality_id, n.distance_m,
                   degrees(ST_Azimuth(ST_Centroid(t.boundary)::geography, s.location::geography))
            FROM analysis.nearest_monitoring_site n
            JOIN core_locality t ON t.id = n.locality_id
            LEFT JOIN core_site s ON s.id = n.site_id
            LEFT JOIN core_locality l ON l.id = n.site_locality_id
            WHERE n.locality_id = %s""", [town.pk])
        row = cursor.fetchone()
    if row is None:
        return {'sites_in_town': 0, 'site_id': None}
    count, site_id, name, site_type, town_name, town_fips, locality_id, distance_m, bearing = row
    return {
        'sites_in_town': count, 'site_id': site_id, 'site_type': site_type, 'locality_id': locality_id,
        'site_name': site_display_name(name) if name else None, 'town_name': town_name, 'town_fips': town_fips,
        'distance_km': round(distance_m / 1000, 1) if distance_m is not None else None,
        'direction': COMPASS[round(bearing / 45) % 8] if bearing is not None else None,
    }
