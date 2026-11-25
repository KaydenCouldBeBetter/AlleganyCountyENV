"""P-04 / P-05 site detail (web.views.site_detail, sites/detail.html; docs/session-7-site-pages-plan.md step 2):
header, water class and citation, source and retrieval date, About, pressures within 2 km. The chart and table come
in later steps. Fixture county 99001: 'Alfred gage' (stream_gage, source 'Test source') has one validated, one
provisional and one rejected dissolved-oxygen reading, all taken now()."""
import html
import re

from django.db import connections
from django.test import SimpleTestCase

from web.sites import coordinates, site_code

from .base import DB, PageTestCase


def text(page):
    """The page's main content as a reader sees it: tags removed, entities decoded, spaces collapsed."""
    main = page[page.find('<main'):page.find('</main>')]
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', main))).strip()


class SiteHelperTests(SimpleTestCase):
    def test_header_code_only_where_it_reads_as_a_site_number(self):
        class FakeSite:
            def __init__(self, source_site_id):
                self.source_site_id = source_site_id
        cases = {'USGS-04221000': 'USGS 04221000', 'USGS-421300078160001': 'USGS 421300078160001',
                 '21NYDECA_WQX-24832': '', 'CHESAPEAKEMONITORINGCOOP-CMC.CSI.McHenry Valley Creek': '', 'A1': ''}
        for source_id, shown in cases.items():
            with self.subTest(source_id=source_id):
                self.assertEqual(site_code(FakeSite(source_id)), shown)

    def test_coordinates_read_as_degrees_north_and_west(self):
        from django.contrib.gis.geos import Point
        self.assertEqual(coordinates(Point(-77.9364, 42.1178)), '42.1178° N, 77.9364° W')


class SitePageTests(PageTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT id FROM core_waterclass WHERE code = 'C(T)'")
        c_t = cur.fetchone()[0]
        cur.execute("UPDATE core_site SET water_class_id = %s, water_class_citation = '6 NYCRR 821.6 Table I, item 5' "
                    "WHERE id = %s", [c_t, cls.alfred_site])
        # A made-up minimum for the fixture's dissolved oxygen in class C(T): the 5 mg/L readings fall below it.
        cur.execute("INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, compare_statistic, "
                    "averaging_period, citation, effective_from) "
                    "VALUES (%s, %s, 'min', 6, 'value', 'single_sample', 'Test citation 703.3', '2008-06-12')",
                    [cls.param, c_t])
        # A succeeded import three days ago, then a failed one yesterday: the page shows the success (0025, D81).
        for days_ago, status in ((3, 'succeeded'), (1, 'failed')):
            cur.execute("INSERT INTO core_importrun (data_source_id, started_at, finished_at, status, rows_added, "
                        "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) "
                        "VALUES (%s, now() - %s * interval '1 day', now() - %s * interval '1 day', %s, 1, 0, 0, 0, '', '')",
                        [cls.source, days_ago, days_ago, status])
        cur.execute("SELECT ((now() - interval '3 days') AT TIME ZONE 'America/New_York')::date")
        cls.retrieved = cur.fetchone()[0]

        def place(name, site_type, lon, lat, precision='exact'):
            cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, "
                        "location, location_precision) VALUES (%s, %s, %s, %s, '', ST_SetSRID(ST_MakePoint(%s, %s), 4326), %s) "
                        "RETURNING id", [name, site_type, cls.source, name, lon, lat, precision])
            return cur.fetchone()[0]
        cls.near_well = place('Near well', 'oil_gas_well', -107.94, 42.25)            # about 0.8 km from the gage
        place('Far cleanup', 'remediation_site', -107.95, 42.30)                       # about 5.5 km
        place('Town spill', 'spill', -107.96, 42.26, precision='town')                 # D67: no real point
        cls.empty_well = place('Empty well', 'groundwater_well', -107.94, 42.24)       # no readings at all
        cls.unchecked_well = place('Unchecked well', 'groundwater_well', -107.93, 42.24)
        cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                    "entered_by_id, status, reject_reason) VALUES (%s, %s, now(), 7, %s, %s, 'provisional', '')",
                    [cls.unchecked_well, cls.param, cls.source, cls.kayden])           # Public must never see it

    def page(self, site=None, who=None):
        r = self.get(f'/sites/{site or self.alfred_site}/', who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_header_names_the_site_its_town_class_and_source(self):
        page = self.page()
        self.assertIn('<title>Alfred gage — Allegany Env Data</title>', page)
        self.assertIn('<h1>Alfred gage</h1>', page)
        shown = text(page)
        for words in ('Home Towns Town of Alfred Alfred gage',                     # breadcrumb
                      'Stream gage',
                      'Water class C(T) · 6 NYCRR 821.6 Table I, item 5',
                      f'Source: Test source · retrieved {self.retrieved:%Y-%m-%d}',
                      'Indicative only: shows proximity and screening comparisons, not cause.'):
            with self.subTest(words=words):
                self.assertIn(words, shown)
        self.assertIn('href="/towns/9900101000/"', page)

    def test_a_site_without_a_class_or_an_import_says_so(self):
        page = text(self.page(self.almond_site))
        self.assertIn('No water class', page)
        self.assertIn('Water class None assigned', page)

    def test_about_counts_only_what_the_page_shows(self):
        """Validated readings only: Public never sees the provisional or rejected one, and an Analyst sees the same
        until the provisional toggle (a later step) is on (D46)."""
        for who in (None, 'jordan', 'kayden'):
            with self.subTest(who=who):
                shown = text(self.page(who=who))
                self.assertIn('Measures Dissolved oxygen', shown)
                self.assertRegex(shown, r'Readings 1, \d{4}')

    def test_live_when_the_site_reported_in_the_last_three_days(self):
        self.assertIn('ae-badge--live', self.page())

    def test_pressures_within_2_km(self):
        """The well 0.8 km away counts; the cleanup site 5.5 km away does not; the spill known only to its town is
        reported apart (D67)."""
        shown = text(self.page())
        self.assertIn('Pressures within 2 km 1 oil and gas well', shown)
        self.assertNotIn('cleanup site', shown.split('Pressures within 2 km')[1].split('Straight-line')[0])
        self.assertIn('1 spill in the Town of Alfred is known only to the town, so not counted here.', shown)
        self.assertIn('href="/?town=9900101000"', self.page())

    def latest(self, site=None, who=None):
        """The 'Latest results' panel as a reader sees it."""
        shown = text(self.page(site, who))
        return shown.split('Latest results', 1)[1].split('What does “exceeds” mean here?')[0]

    def test_latest_results_compare_each_measure_with_its_standard(self):
        """Kayden, Nov 25: the site opens with each measure's latest reading, worded as on the town page."""
        page = self.page()
        self.assertIn('<caption class="ae-visually-hidden">Latest results at this site</caption>', page)
        self.assertIn('Dissolved oxygen 5 mg/L Min 6 mg/L Test citation 703.3 Exceeds standard', self.latest())

    def test_latest_results_name_only_the_measure(self):
        """The page is the site, so the first column has no site name or code (unlike the town page)."""
        latest = self.latest()
        self.assertNotIn('Alfred gage', latest)
        self.assertNotIn('Site and measure', latest)
        self.assertIn('Measure Latest value Compared with Status Date', latest)

    def test_latest_results_at_a_site_without_a_class_are_not_compared(self):
        """Almond gage has no water class, but dissolved oxygen has a standard (for C(T)): 'Not compared', not
        'No standard' (Kayden, Nov 25)."""
        latest = self.latest(self.almond_site)
        self.assertIn('Dissolved oxygen 5 mg/L Not compared This site has no water class yet Not compared', latest)
        self.assertNotIn('No standard', latest)

    def test_latest_results_never_show_provisional_readings_to_public(self):
        """RLS hides the well's only (provisional) reading from Public, also with ?provisional=1 in the URL."""
        for path in (f'/sites/{self.unchecked_well}/', f'/sites/{self.unchecked_well}/?provisional=1'):
            with self.subTest(path=path):
                r = self.get(path)
                self.assertEqual(r.status_code, 200)
                shown = text(r.content.decode())
                self.assertIn('Latest results No validated readings here yet.', shown)
                self.assertNotIn('7 mg/L', shown)

    def test_latest_results_empty_when_a_site_has_no_readings(self):
        self.assertIn('No validated readings here yet.', self.latest(self.empty_well))

    def test_unknown_sites_and_pressure_sites_are_not_found(self):
        self.assertEqual(self.get('/sites/999999999/').status_code, 404)
        self.assertEqual(self.get(f'/sites/{self.near_well}/').status_code, 404)   # P-06 comes in step 7
