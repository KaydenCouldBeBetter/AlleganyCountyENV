"""A-04 Trends (web.analyze_views.trends, web.analyze; docs/session-9-analyst-plan.md, step 8).

A gage in Alfred with streamflow on Jan 15 (100 + 10 a year from 2016) and Jul 15 (20 more) of 2016–2025, so each
year's mean is 110 + 10·(year − 2016): period A (2016–2020) averages 130, period B (2021–2025) 180, the change is
+38.46 % and the trend +100 ft³/s per decade. One provisional reading of 1000 in Dec 2025 shows only with the switch.
A water-quality site has a measure in 3 years (offered) and another in 2 years (not offered: Kayden, Nov 30).
"""
import csv
import io
import re
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client

from core.models import ExportLog
from tests.analysis.base import AnalysisTestCase, local
from tests.security.base import pass_second_step
from web.analyze_views import _today, default_periods, least_squares

from .base import DB, PageTestCase


class TrendFixture(PageTestCase, AnalysisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cur.execute("SELECT id FROM core_parameter WHERE code = 'streamflow'")
        cls.flow = cur.fetchone()[0]
        cls.gage = cls.make_site(cur, 'Trend gage', 'stream_gage', -107.96, 42.3)
        for year in range(2016, 2026):
            base = 100 + 10 * (year - 2016)
            cls.make_reading(cur, cls.gage, cls.flow, local(year, 1, 15), base)
            cls.make_reading(cur, cls.gage, cls.flow, local(year, 7, 15), base + 20)
        cls.make_reading(cur, cls.gage, cls.flow, local(2025, 12, 20), 1000, status='provisional')
        cls.wq = cls.make_site(cur, 'Trend brook', 'water_quality_site', -107.94, 42.3)
        cls.three = cls.make_parameter(cur, 'xthree')
        cls.two = cls.make_parameter(cur, 'xtwo')
        for year in (2019, 2021, 2023):
            cls.make_reading(cur, cls.wq, cls.three, local(year, 6, 1), year - 2000)
        for year in (2022, 2023):
            cls.make_reading(cur, cls.wq, cls.two, local(year, 6, 1), 1)
        cls.series = f'{cls.gage}-{cls.flow}'

    def page(self, query='', who='jordan'):
        r = self.get(f'/analyze/trends/{query}', who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def tiles(self, html):
        return re.findall(r'<div class="ae-stat"><b>([^<]+)</b><span>([^<]+)</span>', html)


class TrendPageTests(TrendFixture):
    def test_only_pairs_with_three_years_are_offered(self):
        html = self.page()
        self.assertIn('<h3>Choose a site and measure</h3>', html)
        offered = re.findall(r'<option value="(\d+-\d+)"', html)
        self.assertEqual(set(offered), {self.series, f'{self.wq}-{self.three}'})
        self.assertIn('Only sites with 3 or more years of readings are listed.', html)
        self.assertIn('2 site and measure pairs have 3 or more years of readings.', html)

    def test_default_periods_split_the_complete_years(self):
        html = self.page(f'?series={self.series}')
        self.assertEqual(self.tiles(html), [('130', 'Period A mean (2016–2020), ft³/s'),
                                            ('180', 'Period B mean (2021–2025), ft³/s'),
                                            ('+38.5%', 'change between periods'),
                                            ('+100', 'trend, ft³/s per decade')])
        for key, year in (('a_from', 2016), ('a_to', 2020), ('b_from', 2021), ('b_to', 2025)):
            self.assertIn(f'name="{key}" type="number" inputmode="numeric" min="2016" max="{_today().year}" '
                          f'value="{year}"', html)

    def test_tiles_match_analysis_trend_run_by_hand(self):
        """The page's tiles are analysis.trend's, and that equals the mean of yearly means worked out directly."""
        by_hand = self.rows('public', """
            SELECT avg(m) FILTER (WHERE y BETWEEN 2016 AND 2020), avg(m) FILTER (WHERE y BETWEEN 2021 AND 2025)
            FROM (SELECT extract(year FROM observed_at AT TIME ZONE 'America/New_York') AS y, avg(value) AS m
                  FROM core_observation WHERE site_id = %s AND parameter_id = %s AND status = 'validated'
                  GROUP BY 1) x""", [self.gage, self.flow])[0]
        self.assertEqual(by_hand, (Decimal('130'), Decimal('180')))
        a, b = self.rows('public', 'SELECT period_a_mean, period_b_mean FROM analysis.trend(%s, %s, %s, %s, %s, %s)',
                         [self.gage, self.flow, date(2016, 1, 1), date(2020, 12, 31), date(2021, 1, 1),
                          date(2025, 12, 31)])[0]
        self.assertEqual((a, b), by_hand)

    def test_the_drawn_line_is_the_slope_the_tile_gives(self):
        html = self.page(f'?series={self.series}&by=month')
        data = re.search(r'<script id="trend-chart-data" type="application/json">(.*?)</script>', html, re.S).group(1)
        import json
        chart = json.loads(data)
        (x0, y0), (x1, y1) = chart['line']
        slope_per_decade = (y1 - y0) / (x1 - x0) * 10
        db = self.rows('public', "SELECT slope_per_decade FROM analysis.trend(%s, %s, %s, %s, %s, %s, 'month')",
                       [self.gage, self.flow, date(2016, 1, 1), date(2020, 12, 31), date(2021, 1, 1),
                        date(2025, 12, 31)])[0][0]
        self.assertAlmostEqual(slope_per_decade, db, places=6)
        self.assertEqual(len(chart['points']), 20)   # two months a year, ten years

    def test_by_month_or_year(self):
        html = self.page(f'?series={self.series}&by=month')
        self.assertEqual(self.tiles(html)[0][0], '130')   # each year's two months average to the same
        self.assertIn('<td class="ae-tnum">2016-01</td>', html)
        self.assertIn('<td class="ae-tnum">2016</td>', self.page(f'?series={self.series}'))

    def test_provisional_only_with_the_switch(self):
        self.assertEqual(self.tiles(self.page(f'?series={self.series}'))[1][0], '180')
        html = self.page(f'?series={self.series}&provisional=1')
        self.assertNotEqual(self.tiles(html)[1][0], '180')
        self.assertIn('<strong>Includes 1 provisional reading.</strong>', html)
        self.assertIn('1 provisional</span>', html)

    def test_a_period_without_readings(self):
        html = self.page(f'?series={self.series}&a_from=2016&a_to=2020&b_from=2026&b_to=2026')
        self.assertIn('No readings in period B (2026); pick another period.', html)
        self.assertEqual(self.tiles(html)[1][0], '—')

    def test_bad_periods_are_explained(self):
        html = self.page(f'?series={self.series}&a_from=2020&a_to=2016&b_from=2021&b_to=2025')
        self.assertIn('<li><a href="#a_from">Period A: the start must be on or before the end</a></li>', html)
        self.assertIn('<h3>Fix the filters to see the trend</h3>', html)
        html = self.page(f'?series={self.series}&a_from=then&a_to=2020&b_from=2021&b_to=1999')
        self.assertIn('Period A from: enter a year, such as 2021', html)
        self.assertIn('Period B to: enter a year from 2016 to', html)
        self.assertIn('Site and measure: choose one from the list', self.page(f'?series={self.wq}-{self.two}'))

    def test_flow_classes_for_streamflow_only(self):
        html = self.page(f'?series={self.series}')
        self.assertIn('Share of days in each flow class', html)
        rows = re.findall(r'<tr><td>([AB]) · [^<]+</td><td class="ae-num">([^<]+)</td><td class="ae-num">([^<]+)</td>'
                          r'<td class="ae-num">([^<]+)</td></tr>', html)
        self.assertEqual([r[0] for r in rows], ['A', 'B'])
        for _period, *shares in rows:
            self.assertAlmostEqual(sum(float(x.rstrip('%')) for x in shares), 100, delta=0.2)
        self.assertNotIn('flow class', self.page(f'?series={self.wq}-{self.three}'))

    def test_days_without_a_typical_range_are_counted_apart(self):
        """The gage has validated readings only around Jan 15 and Jul 15, so the fixture's provisional day in
        December, or one added in spring, has no range to be compared with. (A validated day always counts towards
        its own range.)"""
        query = f'?series={self.series}&provisional=1'
        sentence = 'had no typical range yet'
        self.assertNotIn(sentence, self.page(f'?series={self.series}'))   # none: no provisional days
        self.assertIn('1 day had no typical range yet and is not counted.', self.page(query))
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        for year, month in ((2019, 4), (2025, 5)):   # one more in each period
            self.make_reading(cur, self.gage, self.flow, local(year, month, 1), 50, status='provisional')
        html = self.page(query)
        self.assertIn('3 days had no typical range yet and are not counted.', html)
        shares = re.findall(r'<td class="ae-num">([\d.]+)%</td>', html)
        self.assertEqual(len(shares), 6)
        for period in (shares[:3], shares[3:]):
            self.assertAlmostEqual(sum(map(float, period)), 100, delta=0.2)

    def test_the_run_is_remembered(self):
        r = self.get(f'/analyze/trends/?series={self.series}', 'jordan')
        run = r.wsgi_request.session['analyze_last_run']['trends']
        self.assertEqual((run['label'], run['count']), ('Trend gage · Streamflow (discharge) · 2016–2020 vs 2021–2025, by year', 10))

    def test_export(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client()
        user = get_user_model().objects.using(DB).get(pk=self.jordan)
        client.force_login(user)
        pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        r = client.post('/analyze/trends/export/', {'series': self.series})
        lines = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))
        start = next(i for i, line in enumerate(lines) if line and line[0] == 'period')
        header = [line[0] for line in lines[:start]]
        self.assertEqual(lines[start], ['period', 'mean', 'unit', 'readings', 'provisional_readings', 'in_period',
                                        'source', 'retrieved'])
        self.assertEqual(lines[start + 1][:6], ['2016', '110', 'ft³/s', '2', '0', 'A'])
        self.assertEqual(len(lines) - start - 1, 10)
        self.assertIn('# Change between periods: +38.5%', header)
        self.assertTrue(any(line.startswith('# Trend: +100 ft³/s per decade') for line in header))
        cur.execute('RESET ROLE')
        self.assertEqual(ExportLog.objects.using(DB).get().tool, 'trends')


class TrendHelperTests(TrendFixture):
    def test_default_periods(self):
        today = date(2026, 11, 30)
        self.assertEqual(default_periods(list(range(2016, 2027)), today), (2016, 2020, 2021, 2025))
        self.assertEqual(default_periods([2019, 2021, 2023], today), (2019, 2019, 2021, 2023))
        self.assertEqual(default_periods([2025, 2026], today), (2025, 2025, 2026, 2026))  # too few complete years

    def test_slope_to_about_three_significant_figures(self):
        from web.analyze_views import _slope_text
        self.assertEqual([_slope_text(v) for v in (-152.00719, 12.345, 0.85123, -0.0004, 100.0)],
                         ['−152', '+12.3', '+0.851', '0', '+100'])

    def test_least_squares(self):
        self.assertEqual(least_squares([(2016, 1), (2017, 3), (2018, 5)]), (2.0, -4031.0))


class AnalyzeThisSiteTests(TrendFixture):
    """The site page's "Analyze this site" panel (web.views._analyze_links), for Analysts and above only."""
    def test_links_for_an_analyst(self):
        html = self.get(f'/sites/{self.wq}/', 'jordan').content.decode()
        panel = html[html.index('id="analyze-title"'):]
        panel = panel[:panel.index('</section>')]
        self.assertIn(f'<a href="/analyze/proximity/?from=site&amp;site={self.wq}">Pressures near this site</a>', panel)
        self.assertIn('<a href="/analyze/exceedances/?town=9900101000">Exceedances in the Town of Alfred</a>', panel)
        self.assertIn(f'<a href="/analyze/trends/?series={self.wq}-{self.three}">Trend of xthree</a>', panel)
        self.assertNotIn(f'series={self.wq}-{self.two}', panel)       # 2 years: not enough for a trend

    def test_every_link_opens_its_tool_with_the_site_chosen(self):
        html = self.get(f'/sites/{self.gage}/', 'jordan').content.decode()
        for url in re.findall(r'<a href="(/analyze/[^"]+)">', html):
            with self.subTest(url=url):
                page = self.get(url.replace('&amp;', '&'), 'jordan').content.decode()
                self.assertNotIn('things to fix', page)
                self.assertNotIn('thing to fix', page)
                self.assertNotIn('<h3>Choose a', page)

    def test_no_panel_for_public(self):
        self.assertNotIn('Analyze this site', self.get(f'/sites/{self.gage}/').content.decode())
