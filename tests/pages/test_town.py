"""P-03 town summary (web.views.town_detail, towns/detail.html): latest readings with the Live badge (D62), the
no-site state, pressures, and the town map. Fixture county 99001: Alfred (Alfred gage), Almond (Almond gage),
Wellsville (no site), side by side west to east, each 0.1° wide."""
import html as html_lib
import re

from django.db import connections

from .base import DB, PageTestCase

ALFRED, ALMOND, WELLSVILLE = '/towns/9900101000/', '/towns/9900102000/', '/towns/9900103000/'


def status_rows(html):
    """[{name, href, measure, value, compared, badge, date, live}] from the status table, as a reader sees the text
    (href: where the site's name links)."""
    table = re.search(r'<table class="ae-table ae-table--rich">.*?<tbody>(.*?)</tbody>', html, re.S)
    rows = []
    for tr in re.findall(r'<tr>(.*?)</tr>', table.group(1) if table else '', re.S):
        text = lambda pattern: re.sub(r'\s+', ' ', html_lib.unescape(
            re.sub(r'<[^>]+>', '', re.search(pattern, tr, re.S).group(1)))).strip()
        rows.append({
            'name': text(r'class="site-cell-name"[^>]*>(.*?)</a>'),
            'href': re.search(r'<a class="site-cell-name" href="([^"]*)"', tr).group(1),
            'measure': text(r'<span class="ae-caption">(.*?) · '),
            'value': text(r'<td class="ae-num">(.*?)</td>'),
            'compared': text(r'<td><span class="ae-small">(.*?)</span>'),
            'badge': text(r'<span class="ae-badge ae-badge--(?:exceeds|meets|nostd)">(.*?)</span>'),
            'date': text(r'<span class="ae-tnum ae-small">(.*?)</span>'),
            'live': 'ae-badge--live' in tr,
        })
    return rows


class TownStatusTests(PageTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')

        def parameter(code, name):
            cur.execute("INSERT INTO core_parameter (code, name, canonical_unit_id, plausible_min, plausible_max) "
                        "SELECT %s, %s, canonical_unit_id, 0, 100 FROM core_parameter WHERE id = %s RETURNING id",
                        [code, name, cls.param])
            return cur.fetchone()[0]

        def reading(site, param, days_ago, status, value):
            cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, status, reject_reason) "
                        "VALUES (%s, %s, (date_trunc('day', now() AT TIME ZONE 'America/New_York') + interval '12 hours' - %s * interval '1 day') "
                        "AT TIME ZONE 'America/New_York', %s, %s, %s, %s, '')",
                        [site, param, days_ago, value, cls.source, cls.kayden, status])

        # The USGS pattern: approved 10 days ago, provisional since. And a series that stopped reporting.
        cls.usgs_like = parameter('usgs_like', 'Usgs-like measure')
        reading(cls.alfred_site, cls.usgs_like, 10, 'validated', 5)
        reading(cls.alfred_site, cls.usgs_like, 1, 'provisional', 99)
        cls.stale = parameter('stale', 'Stale measure')
        reading(cls.alfred_site, cls.stale, 40, 'validated', 7)

        # D76: non-detects stored at their detection limit with '<', against a maximum of 50.
        for code, name, limit_value in (('nd_high', 'High-limit non-detect', 100), ('nd_low', 'Low-limit non-detect', 10)):
            param = parameter(code, name)
            cur.execute("INSERT INTO core_standard (parameter_id, comparator, limit_value, compare_statistic, averaging_period, "
                        "citation, effective_from) VALUES (%s, 'max', 50, 'value', 'single_sample', 'Test citation', '2000-01-01')",
                        [param])
            reading(cls.alfred_site, param, 5, 'validated', limit_value)
            cur.execute("INSERT INTO core_observationqualifier (observation_id, qualifier_id) "
                        "SELECT o.id, q.id FROM core_observation o, core_qualifier q WHERE o.parameter_id = %s AND q.code = '<'",
                        [param])

    def html(self, path):
        r = self.get(path)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def day(self, days_ago):
        return str(self.scalar(None, "SELECT (now() AT TIME ZONE 'America/New_York')::date - %s", [days_ago]))

    def row(self, html, measure):
        return next(r for r in status_rows(html) if r['measure'] == measure)

    def test_public_sees_the_validated_reading_and_a_live_badge_but_never_the_provisional_value(self):
        html = self.html(ALFRED)
        row = self.row(html, 'Usgs-like measure')
        self.assertEqual((row['value'], row['date'], row['live']), ('5 mg/L', self.day(10), True))
        self.assertNotIn('99 mg/L', html)
        self.assertIn('Readings newer than the date shown are provisional', html)

    def test_a_series_that_stopped_reporting_is_not_live(self):
        row = self.row(self.html(ALFRED), 'Stale measure')
        self.assertEqual((row['value'], row['date'], row['live']), ('7 mg/L', self.day(40), False))

    def test_readings_without_a_standard_say_so(self):
        row = self.row(self.html(ALFRED), 'Stale measure')
        self.assertEqual((row['compared'], row['badge']), ('No standard', 'No standard'))

    def test_a_non_detect_is_shown_with_its_sign_and_never_as_an_exceedance(self):
        html = self.html(ALFRED)
        high = self.row(html, 'High-limit non-detect')
        self.assertEqual((high['value'], high['compared'], high['badge']), ('< 100 mg/L', 'Max 50 mg/L', 'Can’t compare'))
        self.assertIn('Not detected; the detection limit is above the standard', html)
        low = self.row(html, 'Low-limit non-detect')
        self.assertEqual((low['value'], low['badge']), ('< 10 mg/L', 'Meets standard'))

    def test_town_with_sites_says_how_many(self):
        self.assertIn('1 monitoring site in this town.', self.html(ALFRED))

    def test_town_without_a_site_shows_the_nearest_and_its_readings(self):
        html = self.html(WELLSVILLE)
        self.assertIn('There’s no monitoring site in the Town of Wellsville. The nearest is '
                      f'<a href="/sites/{self.almond_site}/">Almond gage</a>, 4.1 km west in the <a href="{ALMOND}">Town of Almond</a>', html)
        self.assertEqual({(r['name'], r['href']) for r in status_rows(html)}, {('Almond gage', f'/sites/{self.almond_site}/')})

    def test_each_sites_name_links_to_its_page(self):
        rows = status_rows(self.html(ALFRED))
        self.assertGreater(len(rows), 1)
        self.assertEqual({(r['name'], r['href']) for r in rows}, {('Alfred gage', f'/sites/{self.alfred_site}/')})


class TownPressureTests(PageTestCase):
    def html(self, path):
        return self.get(path).content.decode()

    def test_no_pressure_data_says_so(self):
        self.assertIn('No pressure data is loaded yet.', self.html(ALFRED))

    def test_each_pressure_type_with_data_shows_this_towns_count(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                    "VALUES ('Test well', 'oil_gas_well', %s, 'W1', '', ST_SetSRID(ST_MakePoint(-107.85, 42.3), 4326))", [self.source])
        for path, count in [(ALMOND, 1), (ALFRED, 0)]:  # a town with none still shows the type, with 0
            with self.subTest(path=path):
                html = self.html(path)
                self.assertNotIn('No pressure data is loaded yet.', html)
                self.assertRegex(html, rf'(?s)<span>Oil and gas wells</span>.*?<b>{count}</b>')


class TownMapTests(PageTestCase):
    def test_the_map_is_focused_on_the_town_without_a_legend(self):
        html = self.get(ALFRED).content.decode()
        self.assertRegex(html, r'<div id="county-map" class="ae-map site-map site-map--town" data-focus="9900101000" data-legend="off"')
        for marker in ('id="map-towns"', 'id="map-sites"', 'vendor/leaflet/leaflet.js', 'js/county-map.js'):
            self.assertIn(marker, html)
        self.assertIn('<a class="ae-small" href="/?town=9900101000">Open on the full map</a>', html)

    def test_home_map_accepts_only_a_real_town_to_focus(self):
        for query, focus in [('?town=9900101000', '9900101000'), ('?town=junk"><script>', ''), ('?town=36003', '')]:
            with self.subTest(query=query):
                self.assertIn(f'data-focus="{focus}"', self.get('/' + query).content.decode())
