"""NFR A2 (a table for every map), point by point: what the town page and the pressure-site pages draw, against
what their lists say and against the database.

Fixture county 99001 (tests/security/base.py): Alfred, Almond and Wellsville side by side, west to east.
Alfred gets sites of every kind, one of each pressure type known only to its town (D67), and one gage with no
readings; Wellsville gets only a well, which no map draws (D65).
"""
import html as html_lib
import json
import re

from django.db import connections

from web.display import site_display_name

from .base import DB, PageTestCase
from .test_town import status_rows

ALFRED, ALMOND, WELLSVILLE = '9900101000', '9900102000', '9900103000'
DRAWN_PRESSURES = ('remediation_site', 'spill')    # oil_gas_well is never drawn on a town map (D65)


def map_features(page):
    found = re.search(r'<script id="map-sites" type="application/json">(.*?)</script>', page, re.S)
    return json.loads(found.group(1))['features']


def link_ids(fragment):
    """Site ids of every /sites/<id>/ link in the HTML fragment, in order."""
    return [int(i) for i in re.findall(r'href="/sites/(\d+)/"', fragment)]


def between(page, start, end):
    """The part of the page from the first `start` to the next `end` after it."""
    begin = page.index(start)
    return page[begin:page.index(end, begin)]


class MapMatchesListTests(PageTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')

        def place(name, site_type, lon, lat, precision='exact'):
            cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, "
                        "water_class_citation, location, location_precision) "
                        "VALUES (%s, %s, %s, %s, '', ST_SetSRID(ST_MakePoint(%s, %s), 4326), %s) RETURNING id",
                        [name, site_type, cls.source, name, lon, lat, precision])
            return cur.fetchone()[0]

        cls.dry_gage = place('Dry gage', 'stream_gage', -107.97, 42.40)               # a monitoring site, no readings
        cls.dry_wells_gage = place('Wellsville dry gage', 'stream_gage', -107.75, 42.40)   # the town's only site
        cls.cleanup_a = place('Cleanup A', 'remediation_site', -107.98, 42.10)
        cls.cleanup_b = place('Cleanup B', 'remediation_site', -107.92, 42.45)        # no detail row
        cls.cleanup_town = place('Cleanup Town', 'remediation_site', -107.95, 42.20, precision='town')
        cls.spill_x = place('Spill X', 'spill', -107.96, 42.20)
        cls.spill_town = place('Spill Town', 'spill', -107.93, 42.30, precision='town')
        cls.well_one = place('Well one', 'oil_gas_well', -107.94, 42.25)
        cls.well_east = place('Well east', 'oil_gas_well', -107.75, 42.25)
        for site in (cls.cleanup_a, cls.cleanup_town):
            cur.execute("INSERT INTO core_remediationdetail (site_id, site_type_code, dec_site_number, program, "
                        "classification, status) VALUES (%s, 'remediation_site', %s, 'HW', '04', '')", [site, f'9{site}'])
        for site, number in ((cls.spill_x, '9900002'), (cls.spill_town, '9900003')):
            cur.execute("INSERT INTO core_spilldetail (site_id, site_type_code, spill_number, spill_date, "
                         "material_spilled, quantity_gallons, closed_date) "
                         "VALUES (%s, 'spill', %s, '2016-10-12', 'hydraulic oil', 1, NULL)", [site, number])

    # --- what the database holds, read independently of the pages ---

    def stored(self, **where):
        """{id: dict} of the fixture sites: name as shown, type, kind, town fips, point, precision."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT s.id, s.name, s.site_type_id, t.kind, l.fips, ST_X(s.location), ST_Y(s.location), "
                    "s.location_precision FROM core_site s JOIN core_sitetype t ON t.code = s.site_type_id "
                    "JOIN core_locality l ON l.id = s.locality_id WHERE l.fips LIKE '99%%'")
        return {row[0]: {'name': site_display_name(row[1]), 'type': row[2], 'kind': row[3], 'town': row[4],
                         'x': row[5], 'y': row[6], 'precision': row[7]} for row in cur.fetchall()}

    def assertPoint(self, feature, site):
        """One map point is the stored site: its place, name, type and page."""
        with self.subTest(site=site['name']):
            self.assertAlmostEqual(feature['geometry']['coordinates'][0], site['x'], places=5)
            self.assertAlmostEqual(feature['geometry']['coordinates'][1], site['y'], places=5)
            self.assertEqual(feature['properties']['name'], site['name'])
            self.assertEqual(feature['properties']['type'], site['type'])
            self.assertEqual(feature['properties']['town_fips'], site['town'])
            self.assertEqual(feature['properties']['url'], f"/sites/{feature['properties']['id']}/")

    def drawn(self, stored, fips):
        """What a town page should draw for a town: every exact-point site in it except wells."""
        return {pk: s for pk, s in stored.items()
                if s['town'] == fips and s['precision'] == 'exact' and s['type'] != 'oil_gas_well'}

    # --- the town page ---

    def test_the_town_map_draws_exactly_the_towns_sites_where_they_are(self):
        stored = self.stored()
        for fips in (ALFRED, ALMOND, WELLSVILLE):
            with self.subTest(town=fips):
                features = map_features(self.get(f'/towns/{fips}/').content.decode())
                here = {f['properties']['id']: f for f in features if f['properties']['town_fips'] == fips}
                self.assertEqual(set(here), set(self.drawn(stored, fips)))
                for pk, feature in here.items():
                    self.assertPoint(feature, stored[pk])

    def test_the_map_draws_no_site_the_stored_data_says_has_no_place(self):
        stored = self.stored()
        for fips in (ALFRED, ALMOND, WELLSVILLE):
            features = map_features(self.get(f'/towns/{fips}/').content.decode())
            for feature in features:
                with self.subTest(town=fips, site=feature['properties']['name']):
                    self.assertEqual(stored[feature['properties']['id']]['precision'], 'exact')
                    self.assertNotEqual(feature['properties']['type'], 'oil_gas_well')

    def readings_page(self, fips):
        """(page, ids of the rows with a reading, ids of the rows saying there is none, ids of the monitoring points)."""
        page = self.get(f'/towns/{fips}/').content.decode()
        points = {i for i, s in self.drawn(self.stored(), fips).items() if s['kind'] == 'monitoring'}
        with_reading = {int(r['href'].strip('/').split('/')[-1]) for r in status_rows(page)}
        without = set(link_ids(''.join(re.findall(r'<tr class="site-no-reading">.*?</tr>', page, re.S))))
        return page, with_reading, without, points

    def test_every_monitoring_point_is_a_row_of_the_readings_table(self):
        """F13 (docs/phase-6-testing.md), fixed: a site with no validated readings is drawn and counted, so it is
        also a row, saying so."""
        for fips, no_readings in ((ALFRED, {self.dry_gage}), (ALMOND, set()), (WELLSVILLE, {self.dry_wells_gage})):
            with self.subTest(town=fips):
                _, with_reading, without, points = self.readings_page(fips)
                self.assertEqual(without, no_readings)
                self.assertEqual(with_reading, points - no_readings)
                self.assertEqual(with_reading | without, points)
                self.assertFalse(with_reading & without)             # no site twice

    def test_the_count_above_the_table_is_the_number_of_its_sites(self):
        for fips, sites in ((ALFRED, 2), (ALMOND, 1), (WELLSVILLE, 1)):
            with self.subTest(town=fips):
                page, with_reading, without, _ = self.readings_page(fips)
                self.assertIn(f'{sites} monitoring site{"s" if sites > 1 else ""} in this town.', page)
                self.assertEqual(len(with_reading | without), sites)

    def test_a_site_with_no_readings_says_so_in_words(self):
        page, *_ = self.readings_page(ALFRED)
        [row] = re.findall(r'<tr class="site-no-reading">(.*?)</tr>', page, re.S)
        shown = re.sub(r'\s+', ' ', html_lib.unescape(re.sub(r'<[^>]+>', ' ', row))).strip()
        self.assertEqual(shown, 'Dry gage No validated readings yet')
        self.assertIn(f'href="/sites/{self.dry_gage}/"', row)

    def test_a_town_whose_only_site_has_no_readings_still_has_the_table(self):
        page, with_reading, without, _ = self.readings_page(WELLSVILLE)
        self.assertEqual((with_reading, without), (set(), {self.dry_wells_gage}))
        self.assertIn('Latest monitoring status', page)
        self.assertNotIn('no monitoring site in the Town of Wellsville', page)

    def test_every_cleanup_point_in_a_town_is_a_row_in_its_cleanup_list_and_the_town_only_one_has_none(self):
        stored = self.stored()
        page = self.get(f'/towns/{ALFRED}/').content.decode()
        listed = link_ids(between(page, 'id="cleanup-title"', '</section>'))
        points = {i for i, s in self.drawn(stored, ALFRED).items() if s['type'] == 'remediation_site'}
        self.assertEqual(set(listed), points | {self.cleanup_town})      # the list has all three, the map two
        self.assertEqual(len(listed), 3)
        self.assertEqual(points, {self.cleanup_a, self.cleanup_b})
        self.assertIn('Location known only to the town', between(page, 'id="cleanup-title"', '</section>'))

    def test_each_pressure_count_is_the_points_drawn_plus_what_is_not(self):
        """The counts list is the whole town; the map is the part with a place (and no wells)."""
        stored = self.stored()
        counts = {  # label on the page: (site type, how many the database holds in Alfred, how many are drawn)
            'Oil and gas wells': ('oil_gas_well', 1, 0),
            'Spills': ('spill', 2, 1),
            'Cleanup sites': ('remediation_site', 3, 2),
        }
        for fips, expected in ((ALFRED, counts), (WELLSVILLE, {'Oil and gas wells': ('oil_gas_well', 1, 0),
                                                                'Spills': ('spill', 0, 0),
                                                                'Cleanup sites': ('remediation_site', 0, 0)})):
            page = self.get(f'/towns/{fips}/').content.decode()
            shown = {html_lib.unescape(label): int(n) for label, n in re.findall(
                r'<span>([^<]+)</span>(?:(?!</li>).)*?<b>(\d+)</b>', between(page, 'id="pressures-title"', '</section>'),
                re.S)}
            drawn = drawn_by_type(map_features(page), fips)
            for label, (code, held, on_map) in expected.items():
                with self.subTest(town=fips, label=label):
                    self.assertEqual(shown[label], held)
                    self.assertEqual(held, sum(1 for s in stored.values() if s['town'] == fips and s['type'] == code))
                    self.assertEqual(drawn.get(code, 0), on_map)

    # --- pressure-site pages ---

    def test_a_pressure_page_draws_itself_and_exactly_the_sites_in_its_table(self):
        stored = self.stored()
        for site in (self.well_one, self.cleanup_a, self.cleanup_b, self.spill_x, self.well_east):
            with self.subTest(site=stored[site]['name']):
                page = self.get(f'/sites/{site}/').content.decode()
                listed = link_ids(between(page, 'id="nearest-title"', '</section>'))
                features = {f['properties']['id']: f for f in map_features(page)}
                self.assertEqual(len(listed), 3)                         # NEAREST_SITES
                self.assertEqual(set(features), set(listed) | {site})
                for pk, feature in features.items():
                    self.assertPoint(feature, stored[pk])
                for pk in listed:
                    self.assertEqual(stored[pk]['kind'], 'monitoring')   # the listed are monitoring sites
                self.assertEqual(features[site]['properties']['kind'], 'pressure')

    def test_a_pressure_page_for_a_site_known_only_to_its_town_draws_and_lists_nothing(self):
        for site in (self.spill_town, self.cleanup_town):
            with self.subTest(site=site):
                page = self.get(f'/sites/{site}/').content.decode()
                self.assertEqual(map_features(page), [])
                self.assertEqual(link_ids(between(page, 'id="nearest-title"', '</section>')), [])


def drawn_by_type(features, fips):
    """{site type: how many of the map's points are in this town}."""
    counts = {}
    for f in features:
        if f['properties']['town_fips'] == fips:
            counts[f['properties']['type']] = counts.get(f['properties']['type'], 0) + 1
    return counts
