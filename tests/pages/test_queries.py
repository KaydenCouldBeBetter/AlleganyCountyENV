"""Map data for the public pages (web/queries.py), run as envdb_web like a Public request."""
from django.db import connections

from core.models import Locality
from tests.security.base import square
from web.queries import map_sites, town_outlines

from .base import DB, PageTestCase


class MapQueryTests(PageTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        # A second made-up county (FIPS 99003) with one town and one site, which must never leak into 99001's map,
        # and an empty county (99005) with no towns at all.
        cur.execute(f"INSERT INTO core_locality (name, level, fips, boundary) VALUES ('Other County','county','99003',{square(-106.0, 42.0, -105.9, 42.5)}) RETURNING id")
        other = cur.fetchone()[0]
        cur.execute("INSERT INTO core_locality (name, level, fips, parent_id, boundary) "
                    f"VALUES ('Elsewhere','town','9900301000',%s,{square(-106.0, 42.0, -105.9, 42.5)})", [other])
        cls.insert_site(cur, 'Elsewhere gage', 'E1', -105.95, 42.25)
        cur.execute(f"INSERT INTO core_locality (name, level, fips, boundary) VALUES ('Empty County','county','99005',{square(-104.0, 42.0, -103.9, 42.5)}) RETURNING id")
        cls.empty_county = cur.fetchone()[0]

    def as_public(self):
        self.act_as(None)  # envdb_web, no user: exactly a Public request

    def test_town_outlines_are_this_countys_towns_sorted_with_links(self):
        self.as_public()
        features = town_outlines(Locality.objects.get(pk=self.county))['features']
        self.assertEqual([f['properties'] for f in features], [
            {'name': 'Alfred', 'fips': '9900101000', 'url': '/towns/9900101000/'},
            {'name': 'Almond', 'fips': '9900102000', 'url': '/towns/9900102000/'},
            {'name': 'Wellsville', 'fips': '9900103000', 'url': '/towns/9900103000/'},
        ])
        for f in features:
            self.assertIn(f['geometry']['type'], ('Polygon', 'MultiPolygon'))

    def test_map_sites_are_this_countys_sites_with_type_town_and_page(self):
        self.as_public()
        features = map_sites(Locality.objects.get(pk=self.county))['features']
        self.assertEqual([f['properties']['name'] for f in features], ['Alfred gage', 'Almond gage'])
        alfred = features[0]
        self.assertEqual(alfred['geometry'], {'type': 'Point', 'coordinates': [-107.95, 42.25]})
        self.assertEqual(alfred['properties'], {'id': self.alfred_site, 'name': 'Alfred gage', 'type': 'stream_gage',
                                                'kind': 'monitoring', 'url': f'/sites/{self.alfred_site}/',
                                                'town': 'Alfred', 'town_fips': '9900101000'})

    def test_coordinates_are_rounded_to_five_decimals(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("UPDATE core_site SET location = ST_SetSRID(ST_MakePoint(-107.951234567, 42.251234567), 4326) WHERE id = %s",
                    [self.alfred_site])
        self.as_public()
        point = map_sites(Locality.objects.get(pk=self.county))['features'][0]['geometry']['coordinates']
        self.assertEqual(point, [-107.95123, 42.25123])

    def test_all_caps_names_are_tidied_for_display_but_not_in_the_database(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("UPDATE core_site SET name = 'ALFRED CREEK AT ALFRED NY' WHERE id = %s", [self.alfred_site])
        self.as_public()
        names = [f['properties']['name'] for f in map_sites(Locality.objects.get(pk=self.county))['features']]
        self.assertIn('Alfred Creek at Alfred NY', names)
        self.assertEqual(self.scalar(None, 'SELECT name FROM core_site WHERE id = %s', [self.alfred_site]),
                         'ALFRED CREEK AT ALFRED NY')

    def test_empty_county_gives_empty_collections(self):
        self.as_public()
        empty = Locality.objects.get(pk=self.empty_county)
        self.assertEqual(town_outlines(empty), {'type': 'FeatureCollection', 'features': []})
        self.assertEqual(map_sites(empty), {'type': 'FeatureCollection', 'features': []})
