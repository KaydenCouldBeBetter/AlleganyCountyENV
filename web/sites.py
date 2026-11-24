"""Site pages (P-04, P-05; docs/session-7-site-pages-plan.md). Every query runs as envdb_web inside the request's
transaction, so row-level security applies. Readings are counted through analysis.usable_observation, so a page
counts exactly what it shows: validated readings, plus provisional ones only when an Analyst turns them on (D46)."""
from django.db import connection

from .display import MAP_LAYERS, format_number, site_display_name
from .queries import LIVE_DAYS

LABELS = {code: legend for code, _panel, legend, _group in MAP_LAYERS}             # 'stream_gage' -> 'Stream gage'
PLURALS = {code: panel.lower() for code, panel, _legend, _group in MAP_LAYERS}    # 'spill' -> 'spills'
NEAR_KM = 2   # "Pressures within 2 km" (P-04)


def site_code(site):
    """The agency's own site number for the header ('USGS 04221000'), only where it reads as one. Other providers'
    ids are long internal keys ('CHESAPEAKEMONITORINGCOOP-CMC.CSI.…'); they are shown in full under About."""
    agency, _, number = site.source_site_id.partition('-')
    return f'{agency} {number}' if agency == 'USGS' and number.isdigit() else ''


def coordinates(point):
    """Point(-77.9364, 42.1178) -> '42.1178° N, 77.9364° W'."""
    lat, lon = point.y, point.x
    return f'{abs(lat):.4f}° {"N" if lat >= 0 else "S"}, {abs(lon):.4f}° {"E" if lon >= 0 else "W"}'


def site_measures(site):
    """The measures this site has usable readings for, by name: [{code, name, unit, count, first, last}]."""
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT p.code, p.name, un.symbol, count(*), min(u.local_date), max(u.local_date)
            FROM analysis.usable_observation u
            JOIN core_parameter p ON p.id = u.parameter_id
            JOIN core_unit un ON un.id = p.canonical_unit_id
            WHERE u.site_id = %s
            GROUP BY p.code, p.name, un.symbol
            ORDER BY p.name""", [site.pk])
        return [dict(zip(('code', 'name', 'unit', 'count', 'first', 'last'), row)) for row in cursor.fetchall()]


def site_header(site):
    """Everything the header and 'About this site' show: type, code, tidied name, retrieval date of the source
    (public.source_last_retrieved, 0025), Live (public.series_last_reported, D62), measures and reading counts."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT last_retrieved FROM public.source_last_retrieved(%s::bigint[])', [[site.data_source_id]])
        retrieved = cursor.fetchone()
        cursor.execute("SELECT max(last_reported), (now() AT TIME ZONE 'America/New_York')::date "
                       'FROM public.series_last_reported(%s::bigint[])', [[site.pk]])
        last_reported, today = cursor.fetchone()
    measures = site_measures(site)
    return {
        'type_label': LABELS.get(site.site_type_id, site.site_type.name),
        'code': site_code(site),
        'name': site_display_name(site.name),
        'retrieved': retrieved[0] if retrieved else None,
        'live': last_reported is not None and (today - last_reported).days <= LIVE_DAYS,
        'coordinates': coordinates(site.location),
        'measures': measures,
        'readings': sum(m['count'] for m in measures),
        'readings_text': format_number(sum(m['count'] for m in measures)),
        'first_year': min((m['first'] for m in measures), default=None),
        'last_year': max((m['last'] for m in measures), default=None),
    }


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
