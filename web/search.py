"""Spotlight search (D44; design-system Spotlight README): towns and monitoring sites.

Case- and accent-insensitive. Ranked: the name starts with the query, then a word in the name starts with it,
then it appears anywhere; ties by name. Up to TOWN_LIMIT towns and SITE_LIMIT sites; the totals are reported
too ("Towns · 7"). Runs as envdb_web inside the request, like every page query.
"""
import unicodedata
from collections import Counter

from django.urls import reverse

from core.models import Locality, Site

from .display import MAP_LAYERS, site_display_name

TOWN_LIMIT = 5
SITE_LIMIT = 3
TYPE_NAMES = {code: legend for code, _label, legend, _group in MAP_LAYERS}


def fold(text):
    """Lowercase without accents, one character out per character in ('Évans' -> 'evans').

    Keeping the length lets a match position in the folded text mark the same letters in the original.
    """
    out = []
    for ch in text:
        base = ''.join(c for c in unicodedata.normalize('NFKD', ch) if not unicodedata.combining(c)).lower()
        out.append(base[:1] or ch)
    return ''.join(out)


def match(text, query):
    """(rank, start) of folded `query` in `text`, or None. rank 0: at the start; 1: at a word start; 2: elsewhere."""
    hay = fold(text)
    if hay.startswith(query):
        return 0, 0
    first = None
    i = hay.find(query)
    while i != -1:
        if not hay[i - 1].isalnum():
            return 1, i
        if first is None:
            first = (2, i)
        i = hay.find(query, i + 1)
    return first


def _site_code(site):
    """'USGS-04221000' -> 'USGS 04221000' (agency, then its site number)."""
    return site.source_site_id.replace('-', ' ', 1)


def search(county, q):
    """Ranked towns and monitoring sites in `county` for the query `q`.

    Returns {query, towns, sites, town_total, site_total, all_towns}. Each result has name, caption, url and
    match ([start, end] of the matched letters in name, or None when a site matched on its number).
    """
    query = fold(q.strip())
    towns = list(Locality.objects.filter(level='town', parent=county).order_by('name'))
    result = {'query': q.strip(), 'towns': [], 'sites': [], 'town_total': 0, 'site_total': 0, 'all_towns': len(towns)}
    if not query:
        return result

    sites = list(Site.objects.filter(locality__parent=county, site_type__kind='monitoring')
                 .select_related('site_type', 'locality'))
    per_town = Counter(s.locality_id for s in sites)

    town_hits = sorted(((m, t) for t in towns if (m := match(t.name, query))), key=lambda h: (h[0][0], h[1].name))
    site_hits = []
    for s in sites:
        name = site_display_name(s.name)
        m = match(name, query)
        if m is None and query in fold(_site_code(s)):
            m = (3, None)  # matched on the agency number: after every name match, nothing to underline
        if m:
            site_hits.append((m, name, s))
    site_hits.sort(key=lambda h: (h[0][0], h[1]))

    def span(m):
        return None if m[1] is None else [m[1], m[1] + len(query)]

    for m, town in town_hits[:TOWN_LIMIT]:
        n = per_town[town.pk]
        sites_text = 'no monitoring site' if n == 0 else f'{n} monitoring site{"s" if n != 1 else ""}'
        result['towns'].append({'kind': 'town', 'name': town.name, 'fips': town.fips, 'match': span(m),
                                'caption': f'Town · {sites_text}',
                                'url': reverse('web:town_detail', args=[town.fips])})
    for m, name, s in site_hits[:SITE_LIMIT]:
        # fips: the home map outlines the site's town while the result is highlighted (spotlight:highlight).
        result['sites'].append({'kind': 'site', 'id': s.pk, 'name': name, 'type': s.site_type.code, 'match': span(m),
                                'caption': f'{TYPE_NAMES.get(s.site_type.code, s.site_type.name)} · {_site_code(s)}',
                                'town': s.locality.name, 'fips': s.locality.fips,
                                'url': reverse('web:site_detail', args=[s.pk])})
    result['town_total'], result['site_total'] = len(town_hits), len(site_hits)
    return result


def towns_matching(county, q):
    """FIPS of the towns a table filter (?q=) keeps: the town's name, or one of its monitoring sites' names,
    contains the query. None when there is no query (keep every town)."""
    query = fold(q.strip())
    if not query:
        return None
    keep = {t.fips for t in Locality.objects.filter(level='town', parent=county) if query in fold(t.name)}
    for s in Site.objects.filter(locality__parent=county, site_type__kind='monitoring').select_related('locality'):
        if query in fold(site_display_name(s.name)):
            keep.add(s.locality.fips)
    return keep
