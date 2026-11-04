from argparse import ArgumentTypeError
from decimal import Decimal

from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connections
from django.test import TestCase

from core.management.commands.add_locality import fips5, read_towns, save_localities
from core.models import Locality

# A made-up county (state code 99 does not exist) far from Allegany, so these tests
# can never collide with real data loaded into the dev database.
COUNTY = '99001'


def square(x0, y0, x1, y1):
    return GEOSGeometry(f'MULTIPOLYGON((({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0})))', srid=4326)


def towns():
    return [
        {'name': 'East', 'fips': '9900102000', 'boundary': square(-100, 40, -99.9, 40.1), 'land_area_km2': Decimal('10.0')},
        {'name': 'West', 'fips': '9900101000', 'boundary': square(-100.1, 40, -100, 40.1), 'land_area_km2': Decimal('20.0')},
    ]


class SaveLocalitiesTests(TestCase):
    databases = {'migrator'}

    @classmethod
    def setUpTestData(cls):
        # The migrator connection starts as envdb_owner, which RLS gives no policy (D41).
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')

    def localities(self):
        return Locality.objects.using('migrator').filter(fips__startswith=COUNTY)

    def test_creates_county_and_towns(self):
        counts = save_localities('migrator', COUNTY, 'Test County', towns())
        self.assertEqual(counts, {'county': [1, 0], 'town': [2, 0]})
        county = self.localities().get(fips=COUNTY)
        self.assertEqual((county.level, county.parent_id, county.land_area_km2), ('county', None, Decimal('30.0')))
        for town in self.localities().filter(level='town'):
            self.assertEqual(town.parent_id, county.id)

    def test_county_outline_is_a_multipolygon_covering_every_town(self):
        save_localities('migrator', COUNTY, 'Test County', towns())
        county = self.localities().get(fips=COUNTY)
        self.assertEqual((county.boundary.geom_type, county.boundary.srid), ('MultiPolygon', 4326))
        for town in self.localities().filter(level='town'):
            self.assertTrue(county.boundary.covers(town.boundary), town.name)

    def test_rerun_updates_in_place_and_creates_nothing(self):
        save_localities('migrator', COUNTY, 'Test County', towns())
        counts = save_localities('migrator', COUNTY, 'Test County', towns())
        self.assertEqual(counts, {'county': [0, 1], 'town': [0, 2]})
        self.assertEqual(self.localities().count(), 3)

    def test_rerun_picks_up_changed_values(self):
        save_localities('migrator', COUNTY, 'Test County', towns())
        changed = towns()
        changed[0]['name'] = 'East Renamed'
        changed[0]['land_area_km2'] = Decimal('12.5')
        save_localities('migrator', COUNTY, 'Test County', changed)
        east = self.localities().get(fips='9900102000')
        self.assertEqual((east.name, east.land_area_km2), ('East Renamed', Decimal('12.5')))

    def test_a_failure_part_way_leaves_nothing_behind(self):
        bad = towns() + [{'name': 'Bad', 'fips': 'not-digits', 'boundary': square(-99, 40, -98.9, 40.1),
                          'land_area_km2': Decimal('1.0')}]
        with self.assertRaises(IntegrityError):
            save_localities('migrator', COUNTY, 'Test County', bad)
        self.assertEqual(self.localities().count(), 0)


class CommandInputTests(TestCase):
    def test_county_fips_must_be_five_digits(self):
        self.assertEqual(fips5('36003'), '36003')
        for bad in ('3600', '360031', 'abcde', '36 03'):
            with self.subTest(bad=bad), self.assertRaises(ArgumentTypeError):
                fips5(bad)

    def test_unreadable_zip_is_a_clear_error(self):
        with self.assertRaises(CommandError):
            read_towns('/nonexistent/tiger.zip', 2025, '36003')

    def test_missing_file_is_a_clear_error(self):
        with self.assertRaisesMessage(CommandError, 'is not a file'):
            call_command('add_locality', COUNTY, name='Test County', file='/nonexistent/tiger.zip')

    def test_unknown_database_alias_is_a_clear_error(self):
        with self.assertRaisesMessage(CommandError, 'Unknown database alias'):
            call_command('add_locality', COUNTY, name='Test County', database='nope')
