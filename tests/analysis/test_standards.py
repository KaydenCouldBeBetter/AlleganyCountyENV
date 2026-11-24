"""analysis.obs_vs_standard and analysis.exceedance (US-08, US-10, US-15; D34, D49)."""
from datetime import date
from decimal import Decimal

from .base import AnalysisTestCase, local

COLS = ('compare_statistic, site_id, period_start, period_end, value, n_readings, status, '
        'comparator, limit_value, exceeds, difference, ratio')


class StandardsTests(AnalysisTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        # Stored as test-<code>: the real class codes are seeded by migration 0022.
        class_c = cls.make_water_class(cur, 'test-C')
        class_ct = cls.make_water_class(cur, 'test-C(T)')
        # Two water-quality sites in Wellsville (towns are 0.1° wide; Wellsville is -107.8 to -107.7).
        cls.site_c = cls.make_site(cur, 'Creek, class C', 'water_quality_site', -107.75, 42.30, class_c)
        cls.site_ct = cls.make_site(cur, 'Creek, class C(T)', 'water_quality_site', -107.75, 42.40, class_ct)
        # Stored as test_<code>: real codes such as 'ph' are seeded by migration 0020.
        P = {code: cls.make_parameter(cur, f'test_{code}') for code in ('cl', 'ph', 'do2', 'temp', 'nh3', 'so4')}
        cls.P = P

        cls.make_standard(cur, P['cl'], 'max', 250)
        cls.make_standard(cur, P['ph'], 'min', 6.5)
        cls.make_standard(cur, P['ph'], 'max', 8.5)
        cls.make_standard(cur, P['do2'], 'min', 5.0)                      # all classes
        cls.make_standard(cur, P['do2'], 'min', 6.0, water_class=class_ct)  # trout water: stricter
        cls.make_standard(cur, P['temp'], 'max', 25, statistic='daily_mean', averaging='daily_average')
        cls.make_standard(cur, P['nh3'], 'max', 10, statistic='annual_mean', averaging='annual_mean')
        cls.make_standard(cur, P['so4'], 'max', 250, start='2016-01-01', end='2019-12-31')
        cls.make_standard(cur, P['so4'], 'max', 230, start='2020-01-01')

        r = lambda *a, **k: cls.make_reading(cur, *a, **k)
        cls.cl_exceeds = r(cls.site_c, P['cl'], local(2026, 9, 18), 268)
        r(cls.site_c, P['cl'], local(2026, 8, 18), 250)        # equal to the limit: meets
        r(cls.site_c, P['cl'], local(2026, 7, 18), 100)
        r(cls.site_c, P['cl'], local(2026, 6, 18), 900, status='rejected')
        cls.cl_provisional = r(cls.site_c, P['cl'], local(2026, 5, 18), 300, status='provisional')

        r(cls.site_c, P['ph'], local(2024, 7, 30), 8.9)
        r(cls.site_c, P['ph'], local(2024, 8, 30), 6.0)
        r(cls.site_c, P['ph'], local(2024, 9, 30), 7.6)

        r(cls.site_c, P['do2'], local(2025, 8, 5), 5.5)
        r(cls.site_ct, P['do2'], local(2025, 8, 5), 5.5)

        # Daily mean: 23:30 on Aug 12 in New York is 03:30 UTC on Aug 13, but belongs to Aug 12.
        r(cls.site_c, P['temp'], local(2025, 8, 12, 12, 0), 24)
        r(cls.site_c, P['temp'], local(2025, 8, 12, 23, 30), 28)
        r(cls.site_c, P['temp'], local(2025, 8, 13, 0, 30), 20)

        # Annual mean: 22:00 on Dec 31, 2024 in New York is already 2025 in UTC, but belongs to 2024.
        r(cls.site_c, P['nh3'], local(2024, 6, 1), 8)
        r(cls.site_c, P['nh3'], local(2024, 12, 31, 22, 0), 14)
        r(cls.site_c, P['nh3'], local(2025, 6, 1), 8)

        r(cls.site_c, P['so4'], local(2019, 6, 1), 240)   # limit 250 then: meets
        r(cls.site_c, P['so4'], local(2021, 6, 1), 240)   # limit 230 now: exceeds

    def checked(self, who, code, provisional=False, role='envdb_web'):
        return self.rows(who, f'SELECT {COLS} FROM analysis.obs_vs_standard WHERE parameter_id = %s '
                              'ORDER BY site_id, period_start, comparator', [self.P[code]], provisional, role)

    def test_each_reading_is_compared_with_its_standard(self):
        rows = self.checked('public', 'cl')
        self.assertEqual([(r[4], r[9]) for r in rows],
                         [(Decimal('100'), False), (Decimal('250'), False), (Decimal('268'), True)])
        top = rows[-1]
        self.assertEqual(top[0], 'value')
        self.assertEqual(top[10], Decimal('18'))        # +18 mg/L
        self.assertEqual(top[11], Decimal('1.072'))     # 1.07x on A-02

    def test_rejected_readings_are_never_used_even_by_admins(self):
        # The Admin can see the rejected reading in the table, but no analysis uses it.
        self.assertEqual(self.value('kayden', "SELECT count(*) FROM core_observation WHERE parameter_id = %s "
                                              "AND status = 'rejected'", [self.P['cl']]), 1)
        for who in ('kayden', 'casey'):
            with self.subTest(user=who):
                values = [r[4] for r in self.checked(who, 'cl', provisional=True)]
                self.assertNotIn(Decimal('900'), values)

    def test_provisional_readings_only_with_the_toggle(self):
        self.assertEqual(len(self.checked('jordan', 'cl')), 3)
        rows = self.checked('jordan', 'cl', provisional=True)
        self.assertEqual(len(rows), 4)
        self.assertIn((Decimal('300'), 'provisional', True), [(r[4], r[6], r[9]) for r in rows])

    def test_toggle_cannot_show_provisional_to_public(self):
        """The toggle is a convenience; RLS still decides. Public with the setting forced on sees validated only."""
        self.assertEqual(len(self.checked('public', 'cl', provisional=True)), 3)
        self.assertEqual(len(self.checked('pat', 'cl', provisional=True)), 3)   # inactive Admin = Public

    def test_two_sided_standard(self):
        rows = self.checked('public', 'ph')
        by_value = {}
        for r in rows:
            by_value.setdefault(r[4], []).append((r[7], r[9], r[10]))
        self.assertEqual(sorted(by_value[Decimal('8.9')]), [('max', True, Decimal('0.4')), ('min', False, Decimal('2.4'))])
        self.assertEqual(sorted(by_value[Decimal('6.0')]), [('max', False, Decimal('-2.5')), ('min', True, Decimal('-0.5'))])
        self.assertEqual([e[1] for e in by_value[Decimal('7.6')]], [False, False])
        self.assertIsNone(next(r[11] for r in rows if r[7] == 'min'))   # no ratio for a minimum

    def test_class_specific_standard_wins(self):
        rows = self.checked('public', 'do2')
        c = [r for r in rows if r[1] == self.site_c]
        ct = [r for r in rows if r[1] == self.site_ct]
        self.assertEqual([(r[8], r[9]) for r in c], [(Decimal('5.0'), False)])
        # Only the trout-water standard applies at the C(T) site; the all-classes one is not counted again.
        self.assertEqual([(r[8], r[9]) for r in ct], [(Decimal('6.0'), True)])

    def test_daily_mean_uses_local_days(self):
        rows = self.checked('public', 'temp')
        self.assertEqual([(r[0], r[2], r[4], r[5], r[9]) for r in rows], [
            ('daily_mean', date(2025, 8, 12), Decimal('26.000000'), 2, True),
            ('daily_mean', date(2025, 8, 13), Decimal('20.000000'), 1, False),
        ])

    def test_annual_mean_uses_local_years(self):
        rows = self.checked('public', 'nh3')
        self.assertEqual([(r[0], r[2], r[3], r[4], r[5], r[9]) for r in rows], [
            ('annual_mean', date(2024, 1, 1), date(2024, 12, 31), Decimal('11.000000'), 2, True),
            ('annual_mean', date(2025, 1, 1), date(2025, 12, 31), Decimal('8.000000'), 1, False),
        ])

    def test_standard_in_force_on_the_reading_date(self):
        rows = self.checked('public', 'so4')
        self.assertEqual([(r[2].year, r[8], r[9]) for r in rows],
                         [(2019, Decimal('250'), False), (2021, Decimal('230'), True)])

    def test_exceedance_view_matches_hand_written_sql(self):
        """US-08: the totals equal a query written directly against the base tables."""
        params = [list(self.P.values())]
        view = self.value('public', "SELECT count(*) FROM analysis.exceedance "
                                    "WHERE compare_statistic = 'value' AND parameter_id = ANY(%s)", params)
        by_hand = self.value('public', """
            SELECT count(*)
            FROM core_observation o
            JOIN core_site s ON s.id = o.site_id
            JOIN core_standard st ON st.parameter_id = o.parameter_id AND st.compare_statistic = 'value'
            WHERE o.status = 'validated' AND o.parameter_id = ANY(%s)
              AND (o.observed_at AT TIME ZONE 'America/New_York')::date
                  BETWEEN st.effective_from AND coalesce(st.effective_to, 'infinity')
              AND (st.water_class_id = s.water_class_id
                   OR (st.water_class_id IS NULL AND NOT EXISTS (
                        SELECT 1 FROM core_standard x
                        WHERE x.parameter_id = st.parameter_id AND x.comparator = st.comparator
                          AND x.averaging_period = st.averaging_period AND x.water_class_id = s.water_class_id)))
              AND CASE st.comparator WHEN 'max' THEN o.value > st.limit_value ELSE o.value < st.limit_value END
        """, params)
        self.assertEqual(view, by_hand)
        self.assertEqual(view, 5)   # cl 268, ph 8.9 and 6.0, do2 at the C(T) site, so4 in 2021
        self.assertEqual(self.value('public', 'SELECT count(*) FROM analysis.exceedance WHERE parameter_id = ANY(%s)',
                                    params), 7)  # plus one daily mean and one annual mean

    def test_exceedance_carries_town_and_status(self):
        rows = self.rows('jordan', 'SELECT observation_id, locality_id, status FROM analysis.exceedance '
                                   'WHERE parameter_id = %s ORDER BY observed_at', [self.P['cl']], provisional=True)
        self.assertEqual(rows, [(self.cl_provisional, self.wellsville, 'provisional'),
                                (self.cl_exceeds, self.wellsville, 'validated')])

    def test_readonly_role_sees_exactly_what_public_sees(self):
        """D50: envdb_readonly is fixed at Public, even if a session claims an Admin's identity and the toggle."""
        self.assertEqual(self.checked('kayden', 'cl', provisional=True, role='envdb_readonly'),
                         self.checked('public', 'cl'))


class SeededStandardsTests(AnalysisTestCase):
    """The classes and standards seeded by migration 0022, used the way the pages use them (D74)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cur.execute("SELECT code, id FROM core_waterclass WHERE code IN ('C', 'C(T)', 'C(TS)', 'GA')")
        wc = dict(cur.fetchall())
        cur.execute("SELECT code, id FROM core_parameter WHERE code IN ('ph', 'dissolved_oxygen', 'chloride', 'arsenic')")
        cls.p = dict(cur.fetchall())
        site = lambda name, lat, code: cls.make_site(cur, name, 'water_quality_site', -107.75, lat, wc[code])
        cls.c, cls.ct, cls.ts, cls.ga = (site('Class C creek', 42.1, 'C'), site('Trout creek', 42.2, 'C(T)'),
                                         site('Spawning creek', 42.3, 'C(TS)'), site('GA well', 42.4, 'GA'))
        r = lambda s, code, value: cls.make_reading(cur, s, cls.p[code], local(2025, 8, 5), value)
        for s in (cls.c, cls.ct, cls.ts):
            r(s, 'dissolved_oxygen', 5.5)   # one grab sample: the day's mean is the same value
        r(cls.c, 'ph', 8.7)
        r(cls.c, 'chloride', 300)           # no chloride standard for class C
        r(cls.ga, 'chloride', 300)          # 250 mg/L for GA
        r(cls.ga, 'arsenic', 26)            # 25 ug/L for GA

    def verdicts(self, site, code):
        return sorted(self.rows('public', 'SELECT compare_statistic, comparator, limit_value, exceeds FROM analysis.obs_vs_standard '
                                          'WHERE site_id = %s AND parameter_id = %s', [site, self.p[code]]))

    def test_dissolved_oxygen_depends_on_the_trout_designation(self):
        """5.5 mg/L meets nontrout limits, fails the trout daily average, and fails trout spawning outright."""
        self.assertEqual(self.verdicts(self.c, 'dissolved_oxygen'),
                         [('daily_mean', 'min', Decimal('5.0'), False), ('value', 'min', Decimal('4.0'), False)])
        self.assertEqual(self.verdicts(self.ct, 'dissolved_oxygen'),
                         [('daily_mean', 'min', Decimal('6.0'), True), ('value', 'min', Decimal('5.0'), False)])
        self.assertEqual(self.verdicts(self.ts, 'dissolved_oxygen'),
                         [('daily_mean', 'min', Decimal('6.0'), True), ('value', 'min', Decimal('7.0'), True)])

    def test_ph_range_for_class_c(self):
        self.assertEqual(self.verdicts(self.c, 'ph'),
                         [('value', 'max', Decimal('8.5'), True), ('value', 'min', Decimal('6.5'), False)])

    def test_drinking_water_limits_apply_to_groundwater_not_class_c(self):
        self.assertEqual(self.verdicts(self.c, 'chloride'), [])
        self.assertEqual(self.verdicts(self.ga, 'chloride'), [('value', 'max', Decimal('250'), True)])
        self.assertEqual(self.verdicts(self.ga, 'arsenic'), [('value', 'max', Decimal('25'), True)])

    def test_latest_status_shows_the_range_and_its_citation(self):
        row = self.rows('public', 'SELECT lower_limit, upper_limit, citation, condition FROM analysis.town_latest_status '
                                  'WHERE site_id = %s AND parameter_id = %s', [self.c, self.p['ph']])
        self.assertEqual(row, [(Decimal('6.5'), Decimal('8.5'), '6 NYCRR 703.3 (pH)', 'exceeds')])


class CensoredReadingsTests(AnalysisTestCase):
    """D76 (migration 0023): a reading flagged '<' or '>' is a bound. It is compared only where the bound decides."""

    MAX = [  # (flag, value, verdict) against a maximum of 50
        (None, 30, 'meets'), (None, 60, 'exceeds'),
        ('<', 10, 'meets'), ('<', 50, 'meets'), ('<', 100, 'not_determinable'),   # W-1: never exceeds a maximum
        ('>', 60, 'exceeds'), ('>', 50, 'exceeds'), ('>', 10, 'not_determinable'),
        ('<>', 10, 'not_determinable'),                                            # both flags: contradictory
    ]
    MIN = [  # against a minimum of 4
        ('<', 1, 'exceeds'), ('<', 4, 'exceeds'), ('<', 10, 'not_determinable'),  # certainly below the minimum
        ('>', 10, 'meets'), ('>', 4, 'meets'), ('>', 1, 'not_determinable'),
    ]

    @classmethod
    def flag(cls, cur, obs, flag):
        for code in (flag or ''):
            cur.execute("INSERT INTO core_observationqualifier (observation_id, qualifier_id) "
                        "SELECT %s, id FROM core_qualifier WHERE code = %s", [obs, code])

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cls.pmax, cls.pmin, cls.pday = (cls.make_parameter(cur, f'test_cens_{k}') for k in ('max', 'min', 'day'))
        cls.make_standard(cur, cls.pmax, 'max', 50)
        cls.make_standard(cur, cls.pmin, 'min', 4)
        cls.make_standard(cur, cls.pday, 'max', 50, statistic='daily_mean', averaging='daily_average')
        site = cls.make_site(cur, 'Censored creek', 'water_quality_site', -107.75, 42.30)
        cls.site = site

        cls.expected = {}
        for param, cases in ((cls.pmax, cls.MAX), (cls.pmin, cls.MIN)):
            for i, (flag, value, verdict) in enumerate(cases):
                obs = cls.make_reading(cur, site, param, local(2025, 1, 1 + i), value)
                cls.flag(cur, obs, flag)
                cls.expected[obs] = (flag, verdict)

        # Daily means against a maximum of 50: the bound enters the mean, which bounds the true mean the same way.
        for day, readings in enumerate([[('<', 100), (None, 20)],    # mean < 60: not determinable
                                        [('<', 10), (None, 20)],     # mean < 15: meets
                                        [('<', 10), ('>', 10)],      # mixed flags: not determinable
                                        [('>', 60), (None, 70)],     # mean > 65: exceeds
                                        [(None, 40), (None, 70)]],   # plain mean 55: exceeds, as before
                                       start=1):
            for hour, (flag, value) in enumerate(readings):
                cls.flag(cur, cls.make_reading(cur, site, cls.pday, local(2025, 3, day, 9 + hour), value), flag)

        # Latest-status sites: one reading each.
        cls.nd_site = cls.make_site(cur, 'Non-detect creek', 'water_quality_site', -107.75, 42.40)
        cls.flag(cur, cls.make_reading(cur, cls.nd_site, cls.pmax, local(2025, 5, 1), 100), '<')
        cls.low_site = cls.make_site(cur, 'Low oxygen creek', 'water_quality_site', -107.75, 42.45)
        cls.flag(cur, cls.make_reading(cur, cls.low_site, cls.pmin, local(2025, 5, 1), 1), '<')

    def judged(self, who='public', param=None, site=None):
        return self.rows(who, 'SELECT observation_id, censored, verdict, exceeds, difference, ratio, period_start, value '
                              'FROM analysis.obs_vs_standard WHERE parameter_id = %s AND site_id = %s '
                              'ORDER BY period_start, observation_id', [param, site or self.site])

    def test_every_case_of_the_verdict_table(self):
        rows = self.judged(param=self.pmax) + self.judged(param=self.pmin)
        self.assertEqual(len(rows), len(self.MAX) + len(self.MIN))
        for obs, censored, verdict, exceeds, *_ in rows:
            with self.subTest(case=self.expected[obs]):
                self.assertEqual((censored, verdict), self.expected[obs])
                self.assertEqual(exceeds, verdict == 'exceeds')

    def test_distance_from_a_bound_is_not_reported(self):
        for obs, censored, verdict, exceeds, difference, ratio, *_ in self.judged(param=self.pmax):
            if censored:
                self.assertEqual((difference, ratio), (None, None), self.expected[obs])
            else:
                self.assertIsNotNone(difference)

    def test_exceedance_lists_only_certain_exceedances_with_their_flag(self):
        rows = self.rows('public', 'SELECT value, censored FROM analysis.exceedance WHERE parameter_id = ANY(%s) '
                                   'AND site_id = %s AND compare_statistic = %s ORDER BY parameter_id, observed_at',
                         [[self.pmax, self.pmin], self.site, 'value'])
        self.assertEqual(rows, [(Decimal('60'), None), (Decimal('60'), '>'), (Decimal('50'), '>'),
                                (Decimal('1'), '<'), (Decimal('4'), '<')])

    def test_daily_means_carry_the_flags_of_their_readings(self):
        rows = self.judged(param=self.pday)
        self.assertEqual([(r[6].day, r[7], r[1], r[2]) for r in rows], [
            (1, Decimal('60.000000'), '<', 'not_determinable'),
            (2, Decimal('15.000000'), '<', 'meets'),
            (3, Decimal('10.000000'), '<>', 'not_determinable'),
            (4, Decimal('65.000000'), '>', 'exceeds'),
            (5, Decimal('55.000000'), None, 'exceeds'),
        ])

    def test_every_role_gets_the_same_verdicts(self):
        """The flags are read under the caller's row-level security, which shows them with their reading."""
        public = self.judged('public', param=self.pmax)
        for who in ('jordan', 'kayden'):
            self.assertEqual(self.judged(who, param=self.pmax), public, who)
        readonly = self.rows(None, 'SELECT observation_id, censored, verdict FROM analysis.obs_vs_standard '
                                   'WHERE parameter_id = %s AND site_id = %s ORDER BY period_start, observation_id',
                             [self.pmax, self.site], role='envdb_readonly')
        self.assertEqual(readonly, [r[:3] for r in public])

    def test_latest_status_says_when_a_non_detect_cannot_be_compared(self):
        status = lambda site: self.rows('public', 'SELECT value, censored, condition FROM analysis.town_latest_status '
                                                  'WHERE site_id = %s', [site])
        self.assertEqual(status(self.nd_site), [(Decimal('100'), '<', 'not_determinable')])
        self.assertEqual(status(self.low_site), [(Decimal('1'), '<', 'exceeds')])
