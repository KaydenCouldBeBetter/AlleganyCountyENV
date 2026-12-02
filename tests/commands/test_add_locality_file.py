"""US-21: `add_locality --file` reads a TIGER-style shapefile from disk (docs/phase-6-testing.md).

core/tests/test_add_locality.py covers saving and the missing-file error. This reads a real (made-up, written
by tests/commands/tiger_file.py) shapefile through the command, the way an operator would with a downloaded zip:
which subdivisions are kept, the WGS84 conversion, the areas, the county outline, the SHA-256 and the re-run.
State code 99 does not exist, so nothing here can meet real data.
"""
import hashlib
import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import TestCase

from core.models import Locality

from .tiger_file import write_tiger_zip

COUNTY = '99001'
EAST, WEST = (-100, 40, -99.9, 40.1), (-100.1, 40, -100, 40.1)


def town(county, funcstat, name, geoid, aland, box):
    return {'state': '99', 'county': county, 'funcstat': funcstat, 'name': name, 'geoid': geoid, 'aland': aland,
            'box': box}


TOWNS = [
    town('001', 'A', 'East', '9900102000', 10_000_000, EAST),
    town('001', 'A', 'West', '9900101000', 20_000_000, WEST),
    town('001', 'F', 'Oil Springs', '9900103000', 5_000_000, (-99.9, 40, -99.8, 40.1)),     # not a government
    town('002', 'A', 'Elsewhere', '9900204000', 7_000_000, (-99, 40, -98.9, 40.1)),         # another county
]


def square(box):
    x0, y0, x1, y1 = box
    return GEOSGeometry(f'POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))', srid=4326)


class AddLocalityFromFileTests(TestCase):
    databases = {'migrator'}

    @classmethod
    def setUpTestData(cls):
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')   # the owner has no RLS policy (D41)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.zip = write_tiger_zip(Path(tmp.name) / 'tiger.zip', TOWNS)

    def run_command(self, county=COUNTY):
        out = StringIO()
        call_command('add_locality', county, name='Test County', file=str(self.zip), year=2025, database='migrator',
                     stdout=out)
        return out.getvalue()

    def saved(self):
        return Locality.objects.using('migrator').filter(fips__startswith='99')

    def test_keeps_active_towns_of_the_county_only(self):
        self.run_command()
        self.assertEqual(sorted(self.saved().values_list('fips', 'level', 'name')),
                         [(COUNTY, 'county', 'Test County'), ('9900101000', 'town', 'West'),
                          ('9900102000', 'town', 'East')])   # no Oil Springs (FUNCSTAT F), no Elsewhere (99002)

    def test_areas_come_from_aland_in_square_kilometres(self):
        self.run_command()
        self.assertEqual({t.name: t.land_area_km2 for t in self.saved().filter(level='town')},
                         {'East': Decimal('10.0'), 'West': Decimal('20.0')})
        self.assertEqual(self.saved().get(fips=COUNTY).land_area_km2, Decimal('30.0'))

    def test_boundaries_are_wgs84_multipolygons_where_the_file_put_them(self):
        self.run_command()
        for name, box in (('East', EAST), ('West', WEST)):
            with self.subTest(town=name):
                boundary = self.saved().get(name=name).boundary
                self.assertEqual((boundary.geom_type, boundary.srid), ('MultiPolygon', 4326))
                # NAD83 to WGS84 moves a point by about 1e-6 degrees (10 cm), and GDAL may wind the ring from
                # another corner, so compare the extent and the area, not the vertex list
                for got, want in zip(boundary.extent, box):
                    self.assertAlmostEqual(got, want, delta=1e-5)
                self.assertAlmostEqual(boundary.area, square(box).area, delta=1e-5)
        county = self.saved().get(fips=COUNTY).boundary
        for t in self.saved().filter(level='town'):
            self.assertTrue(county.covers(t.boundary), t.name)

    def test_says_which_file_it_read(self):
        digest = hashlib.sha256(self.zip.read_bytes()).hexdigest()
        self.assertIn(f'Source file SHA-256: {digest}', self.run_command())

    def test_a_rerun_updates_the_same_rows(self):
        self.run_command()
        ids = set(self.saved().values_list('id', flat=True))
        self.run_command()
        self.assertEqual(set(self.saved().values_list('id', flat=True)), ids)

    def test_a_county_with_no_active_towns_in_the_file_saves_nothing(self):
        with self.assertRaisesMessage(CommandError, 'No active county subdivisions found for FIPS 99003'):
            self.run_command('99003')
        self.assertFalse(self.saved().exists())
