"""Map data for the public pages, as GeoJSON-ready dicts for {% json_script %}.

Every query runs as envdb_web inside the request's transaction, so row-level security applies.
"""
from django.db import connection
from django.urls import reverse

from core.models import Site

from .display import site_display_name

# Degrees, for ST_CoverageSimplify. Measured on the 29 Allegany towns (Nov 23, 2026): 77 KB of GeoJSON
# becomes 23 KB, no boundary moves more than 22 m, and neighbouring towns still share identical edges
# (zero overlap). Simplifying each town on its own instead left 0.3-0.5 km² of slivers between towns.
SIMPLIFY_TOLERANCE = 0.0005
# 5 decimal places of a degree is about 1 m: finer than any map zoom the pages use.
COORD_DECIMALS = 5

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


def map_sites(county):
    """Every site in the county's towns as a GeoJSON FeatureCollection of points, sorted by name.

    Properties: id, name (tidied for display, web.display), type (SiteType code, which picks the marker),
    kind (monitoring or pressure), town, town_fips.
    """
    sites = (Site.objects.filter(locality__parent=county)
             .select_related('site_type', 'locality')
             .order_by('name', 'id'))
    return {
        'type': 'FeatureCollection',
        'features': [{
            'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': [round(site.location.x, COORD_DECIMALS),
                                                          round(site.location.y, COORD_DECIMALS)]},
            'properties': {'id': site.pk, 'name': site_display_name(site.name), 'type': site.site_type.code,
                           'kind': site.site_type.kind, 'town': site.locality.name, 'town_fips': site.locality.fips},
        } for site in sites],
    }
