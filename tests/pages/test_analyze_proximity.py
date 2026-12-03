"""A-03 Proximity (web.analyze_views.proximity, web.analyze.pressures_near; docs/session-9-analyst-plan.md, step 7).

Security fixtures: the Alfred gage at (-107.95, 42.25). Town edges: Alfred -108.0..-107.9, Almond -107.9..-107.8,
Wellsville -107.8..-107.7 (all 42.0..42.5). Pressures, as in tests/analysis/test_proximity.py, with DEC detail rows:
- w1: oil well 1.1 km north of the gage (Alfred), active; w2: 3.3 km (Alfred), plugged and abandoned;
- sp1: a spill with a point 5.6 km from the gage (Alfred); rm: a cleanup site 22 km away (Alfred), class 04;
- w3: a gas well in Wellsville 0.8 km east of Almond's edge; w4: a well inside Almond, with no detail row;
- spt: a spill known only to Almond (D67): listed for Almond at 0, never near a site, never drawn.
"""
import csv
import io
import json
import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client

from core.models import ExportLog
from tests.analysis.base import AnalysisTestCase
from tests.security.base import pass_second_step

from .base import DB, PageTestCase
from .test_analyze import FIPS

PRESSURES = {
    'w1': ('oil_gas_well', -107.95, 42.26), 'w2': ('oil_gas_well', -107.95, 42.28),
    'sp1': ('spill', -107.95, 42.30), 'rm': ('remediation_site', -107.95, 42.45),
    'w3': ('oil_gas_well', -107.79, 42.25), 'w4': ('oil_gas_well', -107.85, 42.10),
    'spt': ('spill', -107.85, 42.20),
}


def table_rows(html):
    body = re.search(r'<tbody>(.*?)</tbody>', html, re.S).group(1)
    return [[re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', cell)).strip() for cell in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)]
            for tr in re.findall(r'<tr>(.*?)</tr>', body, re.S)]


class ProximityPageTests(PageTestCase, AnalysisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cls.p = {k: cls.make_site(cur, k, t, lon, lat) for k, (t, lon, lat) in PRESSURES.items()}
        cur.execute("UPDATE core_site SET location_precision = 'town' WHERE id = %s", [cls.p['spt']])
        wells = [('w1', '31-003-00001-00-00', 'OD', 'AC'), ('w2', '31-003-00002-00-00', 'OD', 'PA'),
                 ('w3', '31-003-00003-00-00', 'GD', 'IN')]
        for key, api, kind, status in wells:
            cur.execute("INSERT INTO core_welldetail (site_id, site_type_code, api_well_number, well_type, well_status) "
                        "VALUES (%s, 'oil_gas_well', %s, %s, %s)", [cls.p[key], api, kind, status])
        for key, number, closed in [('sp1', '1904213', '2020-05-01'), ('spt', '1606851', None)]:
            cur.execute("INSERT INTO core_spilldetail (site_id, site_type_code, spill_number, material_spilled, "
                        "closed_date) VALUES (%s, 'spill', %s, 'Diesel', %s)", [cls.p[key], number, closed])
        cur.execute("INSERT INTO core_remediationdetail (site_id, site_type_code, dec_site_number, program, "
                    "classification, status) VALUES (%s, 'remediation_site', '902001', 'HW', '04', '')", [cls.p['rm']])

    def page(self, query='', who='jordan'):
        r = self.get(f'/analyze/proximity/{query}', who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    ALL_TYPES = '&type=oil_gas_well&type=spill&type=remediation_site'

    def site_query(self, km=5, extra=None):
        """A sent form: every box ticked unless `extra` says which (as the browser sends them)."""
        return f'?from=site&site={self.alfred_site}&km={km}{self.ALL_TYPES if extra is None else extra}'

    def test_first_visit_asks_where_to_measure_from(self):
        html = self.page()
        self.assertIn('<h3>Choose a monitoring site or a town</h3>', html)
        self.assertIn('value="5"', html)
        self.assertEqual(len(re.findall(r'name="type" value="[a-z_]+" id="type-[a-z_]+" checked', html)), 3)
        self.assertIn('id="from-site" checked', html)
        self.assertIn(f'<option value="{self.alfred_site}" data-caption="Stream gage · Town of Alfred">Alfred gage</option>',
                      html)

    def test_pressures_near_a_site_nearest_first(self):
        html = self.page(self.site_query())
        rows = table_rows(html)
        self.assertEqual([r[0] for r in rows], ['Well 31-003-00001-00-00 Oil development · active',
                                                'Well 31-003-00002-00-00 Oil development · plugged and abandoned'])
        self.assertIn('<b>2</b><span>pressures within 5 km</span>', html)
        self.assertIn('<b>2</b><span>oil and gas wells</span>', html)
        self.assertIn('<b>0</b><span>spills</span>', html)

    def test_distances_are_postgis_geography_to_a_tenth_of_a_km(self):
        """US-09: the page's distances are PostGIS's, so they equal ST_Distance on geography, rounded."""
        rows = table_rows(self.page(self.site_query(km=25)))
        expected = self.rows('public', """
            SELECT round((ST_Distance(p.location::geography, g.location::geography) / 1000)::numeric, 1)::text
            FROM core_site p, core_site g WHERE g.id = %s AND p.id = ANY(%s)
            ORDER BY ST_Distance(p.location::geography, g.location::geography)""",
                             [self.alfred_site, [self.p[k] for k in ('w1', 'w2', 'sp1', 'w3', 'w4', 'rm')]])
        self.assertEqual([r[2] for r in rows], [f'{d} km' for (d,) in expected])

    def test_type_filter(self):
        rows = table_rows(self.page(self.site_query(km=25, extra='&type=spill&type=remediation_site')))
        self.assertEqual([r[0] for r in rows], ['Spill 1904213 Diesel · closed 2020',
                                                'rm Cleanup site · Properly closed; requires continued site management'])

    def test_from_a_town_includes_spills_known_only_to_it(self):
        html = self.page(f'?from=town&town={FIPS["Almond"]}&km=1{self.ALL_TYPES}')
        rows = table_rows(html)
        self.assertEqual([(r[0], r[1], r[2]) for r in rows], [
            ('w4 Details not on record', 'Almond', '0.0 km'),
            ('Spill 1606851 Diesel · not closed by DEC', 'Almond', 'In the town Location known only to the town'),
            ('Well 31-003-00003-00-00 Gas development · inactive', 'Wellsville', '0.8 km')])
        # The town-only spill is listed but never drawn (D67); the ring is the town grown by 1 km.
        sites = json.loads(re.search(r'<script id="map-sites" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertNotIn(self.p['spt'], [f['properties']['id'] for f in sites['features']])
        self.assertEqual({f['properties']['id'] for f in sites['features']}, {self.p['w4'], self.p['w3']})
        ring = json.loads(re.search(r'<script id="map-ring" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(ring['type'], 'Polygon')

    def test_a_spill_known_only_to_its_town_is_never_near_a_site(self):
        rows = table_rows(self.page(self.site_query(km=25, extra='&type=spill')))
        self.assertEqual([r[0] for r in rows], ['Spill 1904213 Diesel · closed 2020'])

    def test_radius_outside_the_range_is_explained(self):
        html = self.page(self.site_query(km=40))
        self.assertIn('<li><a href="#km">Radius: 40 km is outside the allowed range. Enter a distance from 0.5 to 25 '
                      'km.</a></li>', html)
        self.assertIn('<h3>Fix the radius to see results</h3>', html)
        self.assertNotIn('<table', html)
        self.assertIn('Radius: enter a distance in km, such as 5', self.page(self.site_query(km='far')))
        self.assertIn('Radius: enter a distance in km, such as 5', self.page(self.site_query(km='NaN')))

    def test_the_database_is_the_last_check_on_the_radius(self):
        """If the page's own check let a radius through, the database's (22023) still refuses it, as a form error."""
        with mock.patch('web.analyze_views.MIN_KM', 0):
            html = self.page(self.site_query(km='0.2'))
        self.assertIn('Radius: enter a distance from 0 to 25 km', html)
        self.assertNotIn('<table', html)

    def test_no_type_chosen(self):
        html = self.page(f'?from=site&site={self.alfred_site}&km=5')
        self.assertIn('Pressures to include: choose at least one kind of pressure', html)

    def test_blank_radius_defaults_but_still_uses_the_submitted_types(self):
        html = self.page(self.site_query(km='', extra='&type=oil_gas_well'))
        self.assertIn('<b>2</b><span>pressures within 5 km</span>', html)
        self.assertNotIn('<span>spills</span>', html)
        html = self.page(self.site_query(km='', extra=''))
        self.assertIn('Pressures to include: choose at least one kind of pressure', html)

    def test_unknown_site_or_town(self):
        self.assertIn('Monitoring site: choose a site from the list', self.page('?from=site&site=999999&km=5&type=spill'))
        self.assertIn('Town: choose a town from the list', self.page('?from=town&town=0&km=5&type=spill'))
        # A pressure site is not a monitoring site, so it can't be measured from.
        self.assertIn('Monitoring site: choose a site from the list',
                      self.page(f'?from=site&site={self.p["w1"]}&km=5&type=spill'))

    def test_map_markers_and_table_only(self):
        html = self.page(self.site_query())
        sites = json.loads(re.search(r'<script id="map-sites" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertEqual({f['properties']['id'] for f in sites['features']},
                         {self.alfred_site, self.p['w1'], self.p['w2']})
        self.assertIn('/static/js/county-map.js', html)
        html = self.page(self.site_query() + '&view=table')
        self.assertNotIn('id="county-map"', html)
        self.assertIn('<a href="/analyze/proximity/?from=site', html)
        self.assertEqual(len(table_rows(html)), 2)

    def test_too_many_markers_leave_the_list_to_the_table(self):
        with mock.patch('web.analyze_views.MAX_MARKERS', 1):
            html = self.page(self.site_query())
        self.assertIn('Too many pressures to draw on the map; the table lists all 2.', html)
        sites = json.loads(re.search(r'<script id="map-sites" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertEqual([f['properties']['id'] for f in sites['features']], [self.alfred_site])

    def test_the_run_is_remembered(self):
        r = self.get(self.site_query(extra='&type=oil_gas_well&type=spill').replace('?', '/analyze/proximity/?'), 'jordan')
        run = r.wsgi_request.session['analyze_last_run']['proximity']
        self.assertEqual((run['label'], run['count']), ('5 km around Alfred gage · wells and spills', 2))

    def test_export(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client()
        user = get_user_model().objects.using(DB).get(pk=self.jordan)
        client.force_login(user)
        pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        r = client.post('/analyze/proximity/export/', {'from': 'town', 'town': FIPS['Almond'], 'km': '1',
                                                       'type': ['oil_gas_well', 'spill', 'remediation_site']})
        text = r.content.decode('utf-8-sig')
        lines = list(csv.reader(io.StringIO(text)))
        start = next(i for i, line in enumerate(lines) if line and line[0] == 'pressure')
        columns, rows = lines[start], [dict(zip(lines[start], row)) for row in lines[start + 1:]]
        self.assertEqual(columns[-3:], ['source', 'source_record_id', 'retrieved'])
        spill = next(x for x in rows if x['pressure'] == 'Spill 1606851')
        self.assertEqual((spill['distance_km'], spill['latitude'], spill['location_precision']),
                         ('', '', 'known only to the town'))
        well = next(x for x in rows if x['pressure'] == 'Well 31-003-00003-00-00')
        self.assertRegex(well['distance_km'], r'^0\.8\d\d$')
        self.assertEqual((well['latitude'], well['longitude'], well['source']), ('42.25', '-107.79', 'Test source'))
        self.assertTrue(any('Nearness is not evidence of an effect' in line[0] for line in lines[:start]))
        cur.execute('RESET ROLE')
        log = ExportLog.objects.using(DB).get()
        self.assertEqual((log.tool, log.row_count, log.filters['label']),
                         ('proximity', 3, '1 km around the Town of Almond · all pressures'))
