"""Summaries, trends, the streamflow baseline and latest status (US-02, US-07, US-10; P-03, P-05, A-04)."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from .base import NY, AnalysisTestCase, local, percentile_cont


def day_of_year(d):
    """Same rule as analysis.day_of_year: a non-leap calendar, Feb 29 counted as Feb 28."""
    return date(2001, d.month, 28 if (d.month, d.day) == (2, 29) else d.day).timetuple().tm_yday


def flow(d):
    """A deterministic, irregular daily flow in ft³/s (1.0 to 100.9)."""
    return Decimal((d.toordinal() * 7919) % 1000) / 10 + 1


class SummaryAndTrendTests(AnalysisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        # Local month edges: 00:30 on Mar 1 and 23:30 on Mar 31 are both March in New York.
        cls.sump = cls.make_parameter(cur, 'sump')
        cls.make_reading(cur, cls.alfred_site, cls.sump, local(2024, 3, 1, 0, 30), 1)
        cls.make_reading(cur, cls.alfred_site, cls.sump, local(2024, 3, 31, 23, 30), 3)
        cls.make_reading(cur, cls.alfred_site, cls.sump, local(2024, 4, 1, 0, 30), 10, status='provisional')
        cls.make_reading(cur, cls.alfred_site, cls.sump, local(2024, 4, 2), 99, status='rejected')

        # One reading a month for 2016-2025 rising 5 units a year: exactly 50 per decade.
        cls.trendp = cls.make_parameter(cur, 'trendp')
        months = [(y, m) for y in range(2016, 2026) for m in range(1, 13)]
        cls.make_readings(cur, cls.alfred_site, cls.trendp, [local(y, m, 15) for y, m in months],
                          [Decimal(100) + 5 * (Decimal(y - 2016) + Decimal(m - 1) / 12) for y, m in months])
        cls.make_reading(cur, cls.alfred_site, cls.trendp, local(2018, 3, 20), 99999, status='rejected')

    def test_monthly_summary_uses_local_months(self):
        sql = ('SELECT month, n_readings, n_provisional, mean_value, min_value, max_value '
               'FROM analysis.monthly_summary WHERE parameter_id = %s ORDER BY month')
        march = (date(2024, 3, 1), 2, 0, Decimal('2'), Decimal('1'), Decimal('3'))
        self.assertEqual(self.rows('public', sql, [self.sump]), [march])
        self.assertEqual(self.rows('jordan', sql, [self.sump], provisional=True),
                         [march, (date(2024, 4, 1), 1, 1, Decimal('10'), Decimal('10'), Decimal('10'))])
        # Rejected never counts, even for the Admin with the toggle on.
        self.assertEqual(len(self.rows('kayden', sql, [self.sump], provisional=True)), 2)

    def test_annual_summary(self):
        sql = 'SELECT year, n_readings FROM analysis.annual_summary WHERE parameter_id = %s'
        self.assertEqual(self.rows('public', sql, [self.sump]), [(2024, 2)])
        self.assertEqual(self.rows('jordan', sql, [self.sump], provisional=True), [(2024, 3)])

    def trend(self, by):
        return self.rows('public', 'SELECT * FROM analysis.trend(%s, %s, %s, %s, %s, %s, %s)',
                         [self.alfred_site, self.trendp, date(2016, 1, 1), date(2020, 12, 31),
                          date(2021, 1, 1), date(2025, 12, 31), by])[0]

    def test_trend_by_year(self):
        a_mean, a_n, b_mean, b_n, change, slope, n = self.trend('year')
        # Each annual mean is 100 + 5k + 5 * 5.5/12, k = years since 2016.
        self.assertAlmostEqual(float(a_mean), 112.291667, places=4)
        self.assertAlmostEqual(float(b_mean), 137.291667, places=4)
        self.assertEqual((a_n, b_n, n), (5, 5, 10))
        self.assertEqual(change, Decimal('22.26'))
        self.assertAlmostEqual(slope, 50, places=3)     # rejected 99,999 left out

    def test_trend_by_month(self):
        a_mean, a_n, b_mean, b_n, change, slope, n = self.trend('month')
        self.assertEqual((a_n, b_n, n), (60, 60, 120))
        self.assertAlmostEqual(float(a_mean), 112.291667, places=4)
        self.assertAlmostEqual(slope, 50, places=3)

    def test_trend_rejects_bad_input(self):
        with self.assertDbError('22023', 'month or year'):
            self.trend('week')
        with self.assertDbError('22023', 'start on or before'):
            self.rows('public', 'SELECT * FROM analysis.trend(%s, %s, %s, %s, %s, %s)',
                      [self.alfred_site, self.trendp, date(2020, 1, 1), date(2016, 1, 1),
                       date(2021, 1, 1), date(2025, 12, 31)])


class FlowBaselineTests(AnalysisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cls.flow_param = cls.one(cur, "SELECT id FROM core_parameter WHERE code = 'streamflow'")  # seeded by 0010
        first, last = date(2016, 1, 1), date(2025, 12, 31)
        cls.days = {first + timedelta(i): flow(first + timedelta(i)) for i in range((last - first).days + 1)}
        cls.by_doy = defaultdict(list)
        for d, v in cls.days.items():
            cls.by_doy[day_of_year(d)].append(float(v))
        # Daily values are stamped at local midnight (design.md B).
        cls.make_readings(cur, cls.almond_site, cls.flow_param,
                          [datetime(d.year, d.month, d.day, tzinfo=NY) for d in cls.days], cls.days.values())
        # A provisional second reading on New Year's Day 2020 and a rejected one in 2021. Either would move
        # the band if it were used.
        cls.make_reading(cur, cls.almond_site, cls.flow_param, local(2020, 1, 1), 90000, status='provisional')
        cls.make_reading(cur, cls.almond_site, cls.flow_param, local(2021, 1, 1), 90000, status='rejected')

    def expected(self, doy):
        """p10/p50/p90 and count over the 15-day window around `doy`, wrapping across New Year."""
        vals = [v for shift in range(-7, 8) for v in self.by_doy[(doy - 1 + shift) % 365 + 1]]
        return {p: percentile_cont(vals, p) for p in (0.1, 0.5, 0.9)}, len(vals)

    def band(self, doy, who='public', provisional=False):
        return self.rows(who, 'SELECT p10, p50, p90, n_values, first_year, last_year FROM analysis.flow_baseline '
                              'WHERE site_id = %s AND parameter_id = %s AND day_of_year = %s',
                         [self.almond_site, self.flow_param, doy], provisional)[0]

    def test_percentiles_match_postgres_definition(self):
        # Day 1 wraps to late December; day 59 also holds every Feb 29 (2016, 2020, 2024).
        for doy, n in [(1, 150), (59, 153), (200, 150), (365, 150)]:
            with self.subTest(day_of_year=doy):
                want, want_n = self.expected(doy)
                p10, p50, p90, got_n, first, last = self.band(doy, 'jordan', provisional=True)
                self.assertEqual((got_n, want_n), (n, n))
                self.assertEqual((first, last), (2016, 2025))
                for got, p in [(p10, 0.1), (p50, 0.5), (p90, 0.9)]:
                    self.assertAlmostEqual(float(got), want[p], delta=0.0006)

    def test_every_day_of_the_year_has_a_band(self):
        self.assertEqual(self.value('public', 'SELECT count(*) FROM analysis.flow_baseline WHERE site_id = %s',
                                    [self.almond_site]), 365)

    def test_band_is_the_same_for_every_role(self):
        public = self.band(1)
        for who in ('jordan', 'casey', 'kayden'):
            with self.subTest(user=who):
                self.assertEqual(self.band(1, who, provisional=True), public)

    def classify(self, d):
        want, _ = self.expected(day_of_year(d))
        v = float(self.days[d])
        if v < want[0.1]:
            return 'lower_than_usual'
        return 'higher_than_usual' if v > want[0.9] else 'normal'

    def test_flow_condition_classes(self):
        found = {}
        for d in sorted(self.days):
            if d.year != 2025:
                continue
            want, _ = self.expected(day_of_year(d))
            if min(abs(float(self.days[d]) - want[p]) for p in (0.1, 0.9)) < 0.01:
                continue   # too close to an edge to compare after rounding
            found.setdefault(self.classify(d), d)
            if len(found) == 3:
                break
        self.assertEqual(set(found), {'lower_than_usual', 'normal', 'higher_than_usual'})
        for cls_, d in found.items():
            with self.subTest(day=d):
                self.assertEqual(self.value('public', 'SELECT flow_class FROM analysis.flow_condition '
                                                      'WHERE site_id = %s AND local_date = %s', [self.almond_site, d]), cls_)

    def test_provisional_flow_is_classed_but_never_moves_the_band(self):
        sql = 'SELECT value, status, flow_class FROM analysis.flow_condition WHERE site_id = %s AND local_date = %s'
        new_year = date(2020, 1, 1)
        self.assertEqual(self.rows('public', sql, [self.almond_site, new_year], provisional=True)[0][:2],
                         (self.days[new_year], 'validated'))
        value, status, flow_class = self.rows('jordan', sql, [self.almond_site, new_year], provisional=True)[0]
        self.assertEqual((value, status, flow_class),
                         ((self.days[new_year] + 90000) / 2, 'provisional', 'higher_than_usual'))

    def test_latest_status_of_a_gage_uses_the_band(self):
        row = self.rows('public', 'SELECT local_date, condition, baseline_first_year, p10 IS NOT NULL '
                                  'FROM analysis.town_latest_status WHERE site_id = %s AND parameter_id = %s',
                        [self.almond_site, self.flow_param])[0]
        self.assertEqual(row, (date(2025, 12, 31), self.classify(date(2025, 12, 31)), 2016, True))


class LatestStatusTests(AnalysisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cls.clx, cls.phx, cls.nos = (cls.make_parameter(cur, c) for c in ('clx', 'phx', 'nos'))
        cls.make_standard(cur, cls.clx, 'max', 250)
        cls.make_standard(cur, cls.phx, 'min', 6.5)
        cls.make_standard(cur, cls.phx, 'max', 8.5)
        cls.make_reading(cur, cls.alfred_site, cls.clx, local(2026, 1, 1), 100)
        cls.make_reading(cur, cls.alfred_site, cls.clx, local(2026, 2, 1), 300, status='provisional')
        cls.make_reading(cur, cls.alfred_site, cls.phx, local(2025, 12, 1), 9.1)
        cls.make_reading(cur, cls.alfred_site, cls.phx, local(2026, 1, 10), 7.0)
        cls.make_reading(cur, cls.alfred_site, cls.nos, local(2026, 1, 5), 4.2)

    def status(self, parameter, who='public', provisional=False):
        return self.rows(who, 'SELECT locality_id, value, status, lower_limit, upper_limit, citation, condition '
                              'FROM analysis.town_latest_status WHERE site_id = %s AND parameter_id = %s',
                         [self.alfred_site, parameter], provisional)[0]

    def test_latest_reading_meets_or_exceeds(self):
        self.assertEqual(self.status(self.clx),
                         (self.alfred, Decimal('100'), 'validated', None, Decimal('250'), '6 NYCRR Part 703 (test)', 'meets'))
        # With the toggle on, the newer provisional reading is the latest, and it exceeds.
        row = self.status(self.clx, 'jordan', provisional=True)
        self.assertEqual((row[1], row[2], row[6]), (Decimal('300'), 'provisional', 'exceeds'))

    def test_two_sided_standard_is_one_range(self):
        # Only the latest pH reading counts; the older 9.1 does not.
        self.assertEqual(self.status(self.phx)[1:],
                         (Decimal('7.0'), 'validated', Decimal('6.5'), Decimal('8.5'), '6 NYCRR Part 703 (test)', 'meets'))

    def test_no_standard(self):
        self.assertEqual(self.status(self.nos)[-1], 'no_standard')
