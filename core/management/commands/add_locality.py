"""Load a county and its towns from Census TIGER/Line county subdivisions (US-21).

    manage.py add_locality 36003 --name "Allegany County"

Filters by FIPS code, never by name (D20): "Allegany" also names a town in Cattaraugus
County and "Allegheny" is a county in Pennsylvania. Safe to re-run: localities are matched
on their FIPS code and updated in place.
"""
import argparse
import hashlib
import tempfile
import urllib.error
import urllib.request
import zipfile
from decimal import Decimal
from pathlib import Path

from django.contrib.gis.gdal import DataSource, GDALException
from django.contrib.gis.geos import GeometryCollection, MultiPolygon
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from core.models import Locality

TIGER_URL = 'https://www2.census.gov/geo/tiger/TIGER{year}/COUSUB/tl_{year}_{state}_cousub.zip'


def fips5(value):
    """A county FIPS code: 2-digit state + 3-digit county, digits only."""
    if len(value) != 5 or not value.isdigit():
        raise argparse.ArgumentTypeError(f'{value!r} is not a 5-digit county FIPS code (state + county, e.g. 36003)')
    return value


def download(url, dest):
    """Save url to dest and return its SHA-256. The zip is never unpacked; it is read in place."""
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(url, timeout=60) as response, open(dest, 'wb') as out:
            while chunk := response.read(1 << 16):
                digest.update(chunk)
                out.write(chunk)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CommandError(f'Could not download {url}: {exc}') from exc
    if not zipfile.is_zipfile(dest):
        raise CommandError(f'{url} did not return a zip file.')
    return digest.hexdigest()


def read_towns(zip_path, year, county_fips):
    """Return [{'name', 'fips', 'boundary', 'land_area_km2'}, ...] for the county's active subdivisions.

    FUNCSTAT 'A' (active governmental unit) keeps towns and cities and drops reservations and
    other fictitious areas, e.g. Oil Springs in Allegany County (FUNCSTAT 'F').
    """
    state, county = county_fips[:2], county_fips[2:]
    shapefile = f'/vsizip/{zip_path}/tl_{year}_{state}_cousub.shp'
    try:
        layer = DataSource(shapefile)[0]
    except GDALException as exc:
        raise CommandError(f'Could not read {shapefile}: {exc}') from exc

    towns = []
    for feature in layer:
        if (feature.get('STATEFP'), feature.get('COUNTYFP'), feature.get('FUNCSTAT')) != (state, county, 'A'):
            continue
        name = feature.get('NAME')
        geom = feature.geom.clone()
        geom.transform(4326)  # TIGER ships NAD83 (EPSG:4269); the column is WGS84.
        boundary = geom.geos
        if boundary.geom_type == 'Polygon':
            boundary = MultiPolygon(boundary)
        boundary.srid = 4326
        if not boundary.valid:
            raise CommandError(f'The boundary of {name} is not a valid geometry; refusing to load it.')
        towns.append({
            'name': name,
            'fips': feature.get('GEOID'),
            'boundary': boundary,
            'land_area_km2': Decimal(feature.get('ALAND')).scaleb(-6).quantize(Decimal('0.1')),
        })
    if not towns:
        raise CommandError(f'No active county subdivisions found for FIPS {county_fips} in the {year} file.')
    return sorted(towns, key=lambda t: t['name'])


def save_localities(alias, county_fips, county_name, towns):
    """Upsert the county and its towns in one transaction. Returns {'county': (created, updated), ...}."""
    # The county outline is the union of its towns, so the two can never disagree.
    outline = GeometryCollection([t['boundary'] for t in towns], srid=4326).unary_union
    if outline.geom_type == 'Polygon':
        outline = MultiPolygon(outline)
    outline.srid = 4326

    counts = {'county': [0, 0], 'town': [0, 0]}

    def upsert(level, **fields):
        locality, created = Locality.objects.using(alias).update_or_create(
            fips=fields.pop('fips'), defaults={'level': level, **fields})
        counts[level][0 if created else 1] += 1
        return locality

    with transaction.atomic(using=alias):
        # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to the
        # login role envdb_migrator, whose permissive policy applies. Ends with the transaction.
        transaction.get_connection(alias).cursor().execute('SET LOCAL ROLE NONE')
        county = upsert('county', fips=county_fips, name=county_name, parent=None, boundary=outline,
                        land_area_km2=sum(t['land_area_km2'] for t in towns))
        for town in towns:
            upsert('town', fips=town['fips'], name=town['name'], parent=county,
                   boundary=town['boundary'], land_area_km2=town['land_area_km2'])
    return counts


class Command(BaseCommand):
    help = 'Load a county and its towns from Census TIGER/Line county subdivisions.'

    def add_arguments(self, parser):
        parser.add_argument('county_fips', type=fips5, help='5-digit state + county FIPS code, e.g. 36003.')
        parser.add_argument('--name', required=True, help='County name to store, e.g. "Allegany County".')
        parser.add_argument('--year', type=int, default=2025, help='TIGER/Line vintage (default 2025).')
        parser.add_argument('--file', help='Use this already-downloaded TIGER zip instead of downloading one.')
        parser.add_argument('--database', default='migrator', help='Database alias to write to (default: migrator).')

    def handle(self, *args, **options):
        if options['database'] not in connections.settings:
            raise CommandError(f"Unknown database alias {options['database']!r}.")

        if options['file']:
            zip_path = Path(options['file']).expanduser().resolve()
            if not zip_path.is_file():
                raise CommandError(f'{zip_path} is not a file.')
            with open(zip_path, 'rb') as fh:
                sha256 = hashlib.file_digest(fh, 'sha256').hexdigest()
            self.load(zip_path, sha256, options)
            return

        url = TIGER_URL.format(year=options['year'], state=options['county_fips'][:2])
        with tempfile.TemporaryDirectory(prefix='add_locality-') as tmp:
            zip_path = Path(tmp) / 'tiger.zip'
            self.stdout.write(f'Downloading {url}')
            sha256 = download(url, zip_path)
            self.load(zip_path, sha256, options)

    def load(self, zip_path, sha256, options):
        county_fips = options['county_fips']
        towns = read_towns(zip_path, options['year'], county_fips)
        counts = save_localities(options['database'], county_fips, options['name'], towns)
        self.stdout.write(f'Source file SHA-256: {sha256}')
        self.stdout.write(self.style.SUCCESS(
            f"{options['name']} ({county_fips}): county {counts['county'][0]} created, {counts['county'][1]} updated; "
            f"{len(towns)} towns, {counts['town'][0]} created, {counts['town'][1]} updated."))
