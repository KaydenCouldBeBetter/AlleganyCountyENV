"""SWIS -> town FIPS crosswalk (core/importers/swis.py, D67). No database: the table's shape and lookups."""
from django.test import SimpleTestCase

from core.importers.swis import TOWNS_BY_SWIS, swis_county_code, town_fips

SCIO = '3600365772'


class CrosswalkShapeTests(SimpleTestCase):
    def test_allegany_has_its_29_towns_each_once(self):
        towns = TOWNS_BY_SWIS['36003']
        self.assertEqual(len(towns), 29)
        self.assertEqual(len(set(towns.values())), 29)

    def test_codes_are_town_level_swis_and_fips_of_the_same_county(self):
        for county, towns in TOWNS_BY_SWIS.items():
            prefixes = {code[:2] for code in towns}
            with self.subTest(county=county):
                self.assertEqual(len(prefixes), 1)
                for code, fips in towns.items():
                    self.assertRegex(code, r'^\d{4}$')
                    self.assertFalse(code.endswith('00'), 'a code ending in 00 is the county, not a town')
                    self.assertRegex(fips, rf'^{county}\d{{5}}$')


class LookupTests(SimpleTestCase):
    def test_town_and_village_codes_give_the_town(self):
        """Villages share their town's first four digits (a Village of Scio code would be 0266xx)."""
        for code in ['0266', '026600', '026601']:
            with self.subTest(code=code):
                self.assertEqual(town_fips('36003', code), SCIO)

    def test_codes_that_name_no_town_give_none(self):
        for code in ['0200', '020000', '0366', '', None, '02']:
            with self.subTest(code=code):
                self.assertIsNone(town_fips('36003', code))

    def test_a_county_without_a_table_gives_none(self):
        self.assertIsNone(town_fips('36101', '0266'))
        self.assertIsNone(swis_county_code('36101'))

    def test_swis_county_code(self):
        self.assertEqual(swis_county_code('36003'), '02')
