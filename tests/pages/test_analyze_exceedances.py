"""A-02 Exceedances: the queries (web/analyze.py) and the page (docs/session-9-analyst-plan.md, steps 4 and 5).

The fixture has its own measures and water class, so nothing mixes with the security fixtures' DO readings or the
seeded NY standards. Three water-quality sites in class XA, one per town:
- Alfred: cl 268 (exceeds the 250 maximum), cl 200, cl < 300 (a non-detect: can't be compared, never an exceedance),
  cl 400 rejected (never used); pH 8.9 (beyond 6.5–8.5) and pH 7.0 (meets both ends: checked once).
- Almond: cl 265 provisional (seen only by an Analyst with the switch on), cl 240; two temperatures on one day,
  24 and 28 °C, whose daily mean 26 exceeds the 25 maximum.
- Wellsville: cl 251 in 2015 (before the default period) and cl 260 in 2020.
"""
import re
from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase

from tests.analysis.base import AnalysisTestCase, local
from web.analyze import exceedance_rows, exceedance_summary, standard_measures
from web.analyze_views import LAST_RUN_KEY, exceedance_display

from .base import PageTestCase
from .test_analyze import FIPS

START, END = date(2016, 1, 1), date(2026, 12, 31)


class ExceedanceFixture(PageTestCase, AnalysisTestCase):
    @classmethod
    def flag(cls, cur, obs, code):
        cur.execute("INSERT INTO core_observationqualifier (observation_id, qualifier_id) "
                    "SELECT %s, id FROM core_qualifier WHERE code = %s", [obs, code])

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        xa = cls.make_water_class(cur, 'XA')
        cls.cl = cls.make_parameter(cur, 'xcl')
        cls.ph = cls.make_parameter(cur, 'xph')
        cls.temp = cls.make_parameter(cur, 'xtemp')
        cls.make_standard(cur, cls.cl, 'max', 250, water_class=xa)
        cls.make_standard(cur, cls.ph, 'min', 6.5)       # all classes
        cls.make_standard(cur, cls.ph, 'max', 8.5)
        cls.make_standard(cur, cls.temp, 'max', 25, statistic='daily_mean', averaging='daily_average', water_class=xa)
        cls.alfred_wq = cls.make_site(cur, 'Alfred brook', 'water_quality_site', -107.95, 42.4, xa)
        cls.almond_wq = cls.make_site(cur, 'Almond brook', 'water_quality_site', -107.85, 42.4, xa)
        cls.wells_wq = cls.make_site(cur, 'Wellsville brook', 'water_quality_site', -107.75, 42.4, xa)

        r = cls.make_reading
        cls.cl_268 = r(cur, cls.alfred_wq, cls.cl, local(2024, 7, 1), 268)
        r(cur, cls.alfred_wq, cls.cl, local(2024, 8, 1), 200)
        cls.flag(cur, r(cur, cls.alfred_wq, cls.cl, local(2024, 9, 1), 300), '<')
        r(cur, cls.alfred_wq, cls.cl, local(2024, 10, 1), 400, status='rejected')
        cls.ph_89 = r(cur, cls.alfred_wq, cls.ph, local(2023, 5, 1), 8.9)
        r(cur, cls.alfred_wq, cls.ph, local(2023, 6, 1), 7.0)
        cls.cl_265 = r(cur, cls.almond_wq, cls.cl, local(2025, 1, 21), 265, status='provisional')
        r(cur, cls.almond_wq, cls.cl, local(2025, 2, 1), 240)
        r(cur, cls.almond_wq, cls.temp, local(2022, 7, 10, 9), 24)
        r(cur, cls.almond_wq, cls.temp, local(2022, 7, 10, 15), 28)
        cls.cl_251 = r(cur, cls.wells_wq, cls.cl, local(2015, 6, 1), 251)
        cls.cl_260 = r(cur, cls.wells_wq, cls.cl, local(2020, 3, 3), 260)
        cls.towns = [cls.alfred, cls.almond, cls.wellsville]

    def run_as(self, who, fn, *args, provisional=False, **kwargs):
        """Call a web.analyze query as `who`, with the provisional setting the app would set (D46/D52)."""
        cur = self.act_as(who)
        cur.execute("SELECT set_config('app.include_provisional', %s, true)", ['on' if provisional else ''])
        return fn(*args, **kwargs)


class ExceedanceQueryTests(ExceedanceFixture):
    def summary(self, who='public', towns=None, parameter=None, start=START, end=END, provisional=False):
        return self.run_as(who, exceedance_summary, towns or self.towns, parameter, start, end, provisional=provisional)

    def test_totals_for_public(self):
        self.assertEqual(self.summary(), {'checked': 8, 'exceedances': 4, 'sites': 3, 'measures': 3, 'provisional': 0})

    def test_an_analyst_without_the_switch_gets_the_public_numbers(self):
        self.assertEqual(self.summary('jordan'), self.summary('public'))

    def test_provisional_only_with_the_switch(self):
        self.assertEqual(self.summary('jordan', provisional=True),
                         {'checked': 9, 'exceedances': 5, 'sites': 3, 'measures': 3, 'provisional': 1})

    def test_the_switch_cannot_show_provisional_to_public(self):
        self.assertEqual(self.summary('public', provisional=True), self.summary('public'))

    def test_filters(self):
        self.assertEqual(self.summary(towns=[self.alfred])['exceedances'], 2)      # cl 268, pH 8.9
        self.assertEqual(self.summary(towns=[self.alfred])['checked'], 5)          # 3 cl (not the rejected), 2 pH
        self.assertEqual(self.summary(parameter=self.cl), {'checked': 5, 'exceedances': 2, 'sites': 2, 'measures': 1,
                                                           'provisional': 0})
        self.assertEqual(self.summary(start=date(2015, 1, 1))['exceedances'], 5)  # plus Wellsville's 2015 reading
        self.assertEqual(self.summary(start=date(2022, 7, 10), end=date(2022, 7, 10))['exceedances'], 1)  # the mean

    def test_totals_match_hand_run_sql(self):
        """US-08: the same counts from a query on the base tables (readings compared one by one, plus the one daily
        mean, worked out by hand: (24 + 28) / 2 = 26 > 25)."""
        params = [[self.cl, self.ph], self.towns, START, END]
        exceeding, checked = self.rows('public', """
            SELECT count(*) FILTER (WHERE CASE st.comparator WHEN 'max' THEN o.value > st.limit_value
                                                              ELSE o.value < st.limit_value END
                                      AND NOT EXISTS (SELECT 1 FROM core_observationqualifier oq
                                                      WHERE oq.observation_id = o.id)),
                   count(DISTINCT o.id)
            FROM core_observation o
            JOIN core_site s ON s.id = o.site_id
            JOIN core_standard st ON st.parameter_id = o.parameter_id AND st.compare_statistic = 'value'
            WHERE o.status = 'validated' AND o.parameter_id = ANY(%s) AND s.locality_id = ANY(%s)
              AND (o.observed_at AT TIME ZONE 'America/New_York')::date BETWEEN %s AND %s
              AND (st.water_class_id = s.water_class_id OR st.water_class_id IS NULL)
        """, params)[0]
        summary = self.summary()
        self.assertEqual(summary['exceedances'], exceeding + 1)
        self.assertEqual(summary['checked'], checked + 1)

    def test_rows_newest_first_with_what_the_table_shows(self):
        rows = self.run_as('jordan', exceedance_rows, self.towns, None, START, END)
        self.assertEqual([(r['site_name'], r['measure_code'], r['period_end']) for r in rows],
                         [('Alfred brook', 'xcl', date(2024, 7, 1)), ('Alfred brook', 'xph', date(2023, 5, 1)),
                          ('Almond brook', 'xtemp', date(2022, 7, 10)), ('Wellsville brook', 'xcl', date(2020, 3, 3))])
        cl = rows[0]
        self.assertEqual((cl['town'], cl['fips'], cl['statistic'], cl['comparator'], cl['limit'], cl['water_class']),
                         ('Alfred', '9900101000', 'value', 'max', Decimal('250'), 'XA'))
        self.assertEqual((cl['value'], cl['difference'], cl['ratio'], cl['status']),
                         (Decimal('268'), Decimal('18'), Decimal('1.072'), 'validated'))
        self.assertEqual((cl['observation_id'], cl['data_source_id']), (self.cl_268, self.source))
        ph = rows[1]
        self.assertEqual((ph['comparator'], ph['water_class'], ph['difference'], ph['ratio']),
                         ('max', None, Decimal('0.4'), Decimal('1.047')))  # an all-classes standard: no class
        self.assertEqual((ph['limit'], ph['other_limit']), (Decimal('8.5'), Decimal('6.5')))  # a two-sided range
        self.assertIsNone(cl['other_limit'])
        self.assertEqual((cl['site_type'], cl['site_data_source_id']), ('water_quality_site', self.source))
        mean = rows[2]
        self.assertEqual((mean['statistic'], mean['value'], mean['n_readings'], mean['observation_id']),
                         ('daily_mean', Decimal('26'), 2, None))

    def test_a_non_detect_never_counts_as_an_exceedance(self):
        rows = self.run_as('public', exceedance_rows, [self.alfred], self.cl, START, END)
        self.assertEqual([r['observation_id'] for r in rows], [self.cl_268])

    def test_paging(self):
        page = self.run_as('public', exceedance_rows, self.towns, None, START, END, limit=2, offset=2)
        self.assertEqual([r['measure_code'] for r in page], ['xtemp', 'xcl'])

    def test_measures_are_those_with_a_standard(self):
        names = [m['name'] for m in self.run_as('jordan', standard_measures)]
        self.assertIn('xcl', names)
        self.assertIn('xtemp', names)
        self.assertNotIn('DO', names)  # the security fixtures' measure has no standard


def table_rows(html):
    """Each results row as a list of its cells' text (tags removed, spaces squeezed)."""
    body = re.search(r'<tbody>(.*?)</tbody>', html, re.S).group(1)
    return [[re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', cell)).strip() for cell in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)]
            for tr in re.findall(r'<tr>(.*?)</tr>', body, re.S)]


class ExceedancePageTests(ExceedanceFixture):
    def page(self, query='', who='jordan'):
        r = self.get(f'/analyze/exceedances/{query}', who)
        self.assertEqual(r.status_code, 200)
        return r

    def test_whole_county_by_default(self):
        html = self.page().content.decode()
        self.assertEqual(re.findall(r'<div class="ae-stat"><b>(\d+)</b><span>([^<]+)</span>', html),
                         [('4', 'exceedances'), ('3', 'sites'), ('3', 'measures'), ('8', 'readings checked')])
        self.assertIn(f'Towns: <b>All of Test County</b></span>', html)  # nothing to remove
        self.assertEqual([row[0] for row in table_rows(html)], ['2024-07-01', '2023-05-01', '2022-07-10', '2020-03-03'])

    def test_each_row_says_what_was_measured_and_by_how_much(self):
        rows = table_rows(self.page().content.decode())
        self.assertEqual(rows[0], ['2024-07-01', 'Alfred brook Town of Alfred', 'xcl', '268 u-xcl',
                                   'Max 250 u-xcl 6 NYCRR Part 703 (test) · Class XA', '+18 u-xcl (1.07×)', 'Validated'])
        self.assertEqual(rows[1][3:6], ['8.9 u-xph', 'Range 6.5–8.5 u-xph 6 NYCRR Part 703 (test)',
                                        '+0.4 u-xph above range'])
        self.assertEqual(rows[2][3], '26 u-xtemp Daily mean of 2 readings')
        self.assertIn(f'<a href="/sites/{self.alfred_wq}/">Alfred brook</a>', self.page().content.decode())

    def test_provisional_only_when_an_analyst_switches_it_on(self):
        html = self.page().content.decode()
        self.assertIn('<input type="checkbox" role="switch" name="provisional" value="1">', html)
        self.assertNotIn('Provisional</span>', html)
        html = self.page('?provisional=1').content.decode()
        self.assertIn('<input type="checkbox" role="switch" name="provisional" value="1" checked>', html)
        self.assertIn('<strong>Includes 1 provisional reading.</strong> It hasn’t been checked', html)
        self.assertEqual(table_rows(html)[0][-1], 'Provisional')
        self.assertIn('Data: <b>incl. provisional</b>', html)
        self.assertIn('<b>5</b><span>exceedances</span>', html)

    def test_towns_measure_and_period_filter_the_results(self):
        html = self.page(f'?town={FIPS["Alfred"]}&measure={self.cl}&from=2024-01-01&to=2024-12-31').content.decode()
        self.assertEqual([r[0] for r in table_rows(html)], ['2024-07-01'])
        self.assertIn('Towns: <b>Alfred</b>', html)
        self.assertIn('Measure: <b>xcl</b>', html)
        self.assertIn('Period: <b>2024</b>', html)
        # Each chip's × is a link to the same results without that filter.
        self.assertIn(f'href="/analyze/exceedances/?town={FIPS["Alfred"]}&amp;from=2024-01-01&amp;to=2024-12-31" '
                      'aria-label="Remove filter Measure: xcl"', html)

    def test_empty_results_say_how_many_readings_were_checked(self):
        html = self.page(f'?town={FIPS["Alfred"]}&from=2024-08-01').content.decode()
        self.assertIn('<h3>No exceedances for these filters</h3>', html)
        self.assertRegex(html, r'None of the 2 validated readings from Alfred between 2024 and \d{4} were beyond their '
                               r'standards\. Try a longer period, add towns, or include provisional data\.')
        self.assertNotIn('<table', html)
        html = self.page(f'?town={FIPS["Wellsville"]}&measure={self.ph}').content.decode()
        self.assertIn('No readings of xph from Wellsville in this period could be compared with a standard.', html)

    def test_bad_filters_are_explained_and_hide_the_results(self):
        html = self.page('?town=0000&from=2025-01-01&to=2024-01-01&measure=999999').content.decode()
        self.assertIn('3 things to fix', html)
        for anchor, text in [('pick-town-field', 'Towns: choose towns from the list'),
                             ('measure', 'Measure: choose a measure from the list'),
                             ('from', 'From: the start must be on or before the end')]:
            self.assertIn(f'<li><a href="#{anchor}">{text}</a></li>', html)
        self.assertIn('<h3>Fix the filters to see results</h3>', html)
        self.assertNotIn('ae-stat', html)
        self.assertIn('From: enter a date as YYYY-MM-DD', self.page('?from=yesterday').content.decode())

    def test_more_towns_than_allowed_are_refused(self):
        with mock.patch('web.analyze_views.MAX_TOWNS', 2):
            html = self.page('?' + '&'.join(f'town={f}' for f in FIPS.values())).content.decode()
        self.assertIn('Towns: choose up to 2 towns (you chose 3)', html)

    def test_pages_of_results(self):
        with mock.patch('web.analyze_views.PAGE_SIZE', 3):
            html = self.page('?page=2').content.decode()
        self.assertEqual([r[0] for r in table_rows(html)], ['2020-03-03'])
        self.assertIn('Showing 4–4 of 4 results', html)

    def test_the_run_is_remembered_for_the_hub(self):
        r = self.page(f'?town={FIPS["Almond"]}&town={FIPS["Alfred"]}')
        run = r.wsgi_request.session[LAST_RUN_KEY]['exceedances']
        self.assertRegex(run['label'], r'^Alfred and Almond, 2016–\d{4}$')
        self.assertEqual(run['count'], 3)

    def test_footnote_names_the_sources(self):
        self.assertIn('Sources: Test source.', self.page().content.decode())


class ExceedanceWordingTests(SimpleTestCase):
    ROW = {'unit': 'mg/L', 'other_limit': None, 'comparator': 'min', 'limit': Decimal('6'), 'difference': Decimal('-0.86'),
           'ratio': None, 'statistic': 'daily_mean', 'n_readings': 1, 'period_start': date(2024, 7, 11),
           'period_end': date(2024, 7, 11), 'status': 'validated', 'site_id': 1, 'site_name': 'X', 'town': 'Ward',
           'site_type': 'water_quality_site', 'measure': 'Dissolved oxygen', 'value': Decimal('5.14'), 'censored': None,
           'citation': '6 NYCRR 703.3', 'water_class': 'C(TS)'}

    def test_one_reading_is_singular(self):
        self.assertEqual(exceedance_display(self.ROW, date(2026, 11, 30))['mean'], 'Daily mean of 1 reading')
        self.assertEqual(exceedance_display({**self.ROW, 'n_readings': 1200}, date(2026, 11, 30))['mean'],
                         'Daily mean of 1,200 readings')

    def test_annual_mean_of_this_year_says_so_far(self):
        row = {**self.ROW, 'statistic': 'annual_mean', 'n_readings': 4, 'period_start': date(2026, 1, 1),
               'period_end': date(2026, 12, 31)}
        shown = exceedance_display(row, date(2026, 11, 30))
        self.assertEqual((shown['when'], shown['mean']), ('2026', 'Annual mean of 4 readings so far this year'))

    def test_a_bound_has_no_distance(self):
        shown = exceedance_display({**self.ROW, 'difference': None, 'censored': '<'}, date(2026, 11, 30))
        self.assertEqual((shown['value'], shown['by_how_much']), ('<\u00a05.14 mg/L', 'Not worked out: the value is a bound'))
