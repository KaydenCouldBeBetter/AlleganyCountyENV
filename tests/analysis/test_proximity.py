"""Proximity, nearest sites and pressure density (US-01, US-02, US-09; A-03, A-05, P-03, P-06)."""
from decimal import Decimal

from .base import AnalysisTestCase, haversine_m

# Security fixtures: alfred_site at (-107.95, 42.25) and almond_site at (-107.85, 42.25), both stream gages.
# Town edges: Alfred -108.0..-107.9, Almond -107.9..-107.8, Wellsville -107.8..-107.7 (all 42.0..42.5).
GAGE = (-107.95, 42.25)
PRESSURES = {
    'w1':  ('oil_gas_well', -107.95, 42.26),       # Alfred, ~1.1 km north of the gage
    'w2':  ('oil_gas_well', -107.95, 42.28),       # Alfred, ~3.3 km
    'sp1': ('spill', -107.95, 42.30),              # Alfred, ~5.6 km
    'rm':  ('remediation_site', -107.95, 42.45),   # Alfred, ~22 km
    'w3':  ('oil_gas_well', -107.79, 42.25),       # Wellsville, ~0.8 km east of Almond's edge
    'w4':  ('oil_gas_well', -107.85, 42.10),       # inside Almond
}


class ProximityTests(AnalysisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cls.p = {k: cls.make_site(cur, k, t, lon, lat) for k, (t, lon, lat) in PRESSURES.items()}
        for loc, area in [(cls.alfred, 100), (cls.almond, 50), (cls.wellsville, 25), (cls.county, 175)]:
            cur.execute('UPDATE core_locality SET land_area_km2 = %s WHERE id = %s', [area, loc])

    def near(self, radius, types=None, who='public'):
        # The casts are how the app calls these: Python floats arrive as double precision.
        return self.rows(who, 'SELECT site_id, distance_m FROM analysis.pressures_near(%s, %s::numeric, %s::text[])',
                         [self.alfred_site, radius, types])

    def assertClose(self, got_m, expected_m, rel=0.01):
        self.assertAlmostEqual(got_m, expected_m, delta=expected_m * rel)

    def test_pressures_within_radius_nearest_first(self):
        rows = self.near(5)
        self.assertEqual([r[0] for r in rows], [self.p['w1'], self.p['w2']])
        for site, dist in rows:
            key = next(k for k, v in self.p.items() if v == site)
            _, lon, lat = PRESSURES[key]
            with self.subTest(site=key):
                self.assertClose(dist, haversine_m(*GAGE, lon, lat))   # US-09: within 1%

    def test_type_filter_and_wider_radius(self):
        self.assertEqual([r[0] for r in self.near(6)], [self.p['w1'], self.p['w2'], self.p['sp1']])
        self.assertEqual([r[0] for r in self.near(10, ['spill'])], [self.p['sp1']])
        self.assertEqual({r[0] for r in self.near(25)}, set(self.p.values()))

    def test_monitoring_sites_are_not_pressures(self):
        self.assertNotIn(self.almond_site, {r[0] for r in self.near(25)})

    def test_radius_must_be_half_to_25_km(self):
        for bad in (0.4, 25.1, None):
            with self.subTest(radius=bad), self.assertDbError('22023', 'radius'):
                self.near(bad)

    def test_town_proximity_is_measured_from_the_boundary(self):
        rows = self.rows('public', 'SELECT site_id, distance_m FROM analysis.pressures_near_town(%s, %s)',
                         [self.almond, 1])
        self.assertEqual([r[0] for r in rows], [self.p['w4'], self.p['w3']])
        self.assertEqual(rows[0][1], 0)                                       # inside the town
        self.assertClose(rows[1][1], haversine_m(-107.8, 42.25, -107.79, 42.25))

    def test_nearest_monitoring_sites(self):
        rows = self.rows('public', 'SELECT site_id, distance_m FROM analysis.nearest_monitoring_sites(%s)',
                         [self.p['w3']])
        self.assertEqual([r[0] for r in rows], [self.almond_site, self.alfred_site])
        self.assertClose(rows[0][1], haversine_m(-107.79, 42.25, -107.85, 42.25))
        self.assertEqual(len(self.rows('public', 'SELECT * FROM analysis.nearest_monitoring_sites(%s, 1)',
                                       [self.p['w3']])), 1)
        with self.assertDbError('22023'):
            self.rows('public', 'SELECT * FROM analysis.nearest_monitoring_sites(%s, 0)', [self.p['w3']])

    def test_nearest_monitoring_site_per_town(self):
        rows = {r[0]: r[1:] for r in self.rows(
            'public', 'SELECT locality_id, sites_in_town, site_id, distance_m FROM analysis.nearest_monitoring_site')}
        self.assertEqual(rows[self.alfred], (1, self.alfred_site, 0))
        # Wellsville has no monitoring site: the nearest is Almond's gage, measured from Wellsville's edge.
        count, site, dist = rows[self.wellsville]
        self.assertEqual((count, site), (0, self.almond_site))
        self.assertClose(dist, haversine_m(-107.8, 42.25, -107.85, 42.25))

    def test_pressure_density_per_town_and_county(self):
        got = {(r[0], r[1]): r[2:] for r in self.rows(
            'public', 'SELECT locality_id, site_type_code, site_count, per_km2 FROM analysis.town_pressure_density')}
        self.assertEqual(got[(self.alfred, 'oil_gas_well')], (2, Decimal('0.0200')))
        self.assertEqual(got[(self.alfred, 'spill')], (1, Decimal('0.0100')))
        self.assertEqual(got[(self.almond, 'oil_gas_well')], (1, Decimal('0.0200')))
        self.assertEqual(got[(self.wellsville, 'oil_gas_well')], (1, Decimal('0.0400')))
        self.assertEqual(got[(self.wellsville, 'spill')], (0, Decimal('0')))       # zeros are rows too
        self.assertEqual(got[(self.county, 'oil_gas_well')], (4, Decimal('0.0229')))
        self.assertEqual(got[(self.county, 'remediation_site')], (1, Decimal('0.0057')))
        self.assertEqual(len([k for k in got if k[0] in (self.alfred, self.almond, self.wellsville, self.county)]), 12)

    def test_same_answers_for_every_role(self):
        sql = 'SELECT locality_id, site_type_code, site_count FROM analysis.town_pressure_density ORDER BY 1, 2'
        public = self.rows('public', sql)
        for who in ('jordan', 'sam', 'kayden'):
            with self.subTest(user=who):
                self.assertEqual(self.rows(who, sql), public)
        self.assertEqual(self.rows('kayden', sql, role='envdb_readonly'), public)
        self.assertEqual(self.near(5, who='public'),
                         self.rows(None, 'SELECT site_id, distance_m FROM analysis.pressures_near(%s, 5, NULL)',
                                   [self.alfred_site], role='envdb_readonly'))


class TownOnlyLocationTests(AnalysisTestCase):
    """D67: a pressure known only to its town (DEC spills: a SWIS code) sits at a stand-in point inside the town.
    The worst case is tested: the stand-in lies right on the Alfred gage, so any distance from it would be 0 m."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cls.p = {k: cls.make_site(cur, k, t, lon, lat) for k, (t, lon, lat) in PRESSURES.items()}
        cls.town_spill = cls.make_site(cur, 'town-only spill', 'spill', *GAGE)
        cur.execute("UPDATE core_site SET location_precision = 'town' WHERE id = %s", [cls.town_spill])

    near = ProximityTests.near

    def test_no_distance_from_a_site_is_given_for_it(self):
        self.assertNotIn(self.town_spill, {r[0] for r in self.near(25)})

    def test_it_is_in_its_own_town_at_0_m(self):
        rows = self.rows('public', 'SELECT site_id, distance_m FROM analysis.pressures_near_town(%s, %s)',
                         [self.alfred, 0.5])
        self.assertIn((self.town_spill, 0), rows)

    def test_it_is_not_near_another_town_even_if_its_stand_in_point_is(self):
        """The gage is 5 km from Almond's edge; a 25 km radius would reach the stand-in point."""
        rows = self.rows('public', 'SELECT site_id FROM analysis.pressures_near_town(%s, %s)', [self.almond, 25])
        self.assertNotIn(self.town_spill, {r[0] for r in rows})

    def test_it_still_counts_in_its_towns_density(self):
        got = {(r[0], r[1]): r[2] for r in self.rows(
            'public', 'SELECT locality_id, site_type_code, site_count FROM analysis.town_pressure_density')}
        self.assertEqual(got[(self.alfred, 'spill')], 2)

    def test_only_exact_or_town_is_accepted(self):
        with self.assertDbError('23514'):
            self.cursor().execute("UPDATE core_site SET location_precision = 'road' WHERE id = %s", [self.town_spill])
