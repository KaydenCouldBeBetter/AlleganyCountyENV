"""A-02 Exceedances: the queries (web/analyze.py) and the page (docs/session-9-analyst-plan.md, steps 4 and 5).

The fixture has its own measures and water class, so nothing mixes with the security fixtures' DO readings or the
seeded NY standards. Three water-quality sites in class XA, one per town:
- Alfred: cl 268 (exceeds the 250 maximum), cl 200, cl < 300 (a non-detect: can't be compared, never an exceedance),
  cl 400 rejected (never used); pH 8.9 (beyond 6.5–8.5) and pH 7.0 (meets both ends: checked once).
- Almond: cl 265 provisional (seen only by an Analyst with the switch on), cl 240; two temperatures on one day,
  24 and 28 °C, whose daily mean 26 exceeds the 25 maximum.
- Wellsville: cl 251 in 2015 (before the default period) and cl 260 in 2020.
"""
from datetime import date
from decimal import Decimal

from tests.analysis.base import AnalysisTestCase, local
from web.analyze import exceedance_rows, exceedance_summary, standard_measures

from .base import PageTestCase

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
