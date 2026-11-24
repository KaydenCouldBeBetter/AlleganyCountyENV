"""D62 / migration 0015: public.series_last_reported() tells any caller the DATE a series last reported (for the
P-03 "Live" badge), never a value or status. Hardening (definer owner, pinned search_path, no PUBLIC execute) is
checked for every definer function by test_structure.DefinerFunctionTests."""
from django.db import connections

from .base import DB, SecurityTestCase

CALL = "SELECT site_id, parameter_id, last_reported FROM public.series_last_reported(%s::bigint[]) ORDER BY 1, 2"


class SeriesLastReportedTests(SecurityTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        # A parameter of its own, so these series never mix with the fixtures' DO readings (all at now()).
        cur.execute("INSERT INTO core_parameter (code, name, canonical_unit_id, plausible_min, plausible_max) "
                    "SELECT 'live_test', 'Live test', canonical_unit_id, 0, 100 FROM core_parameter WHERE id = %s RETURNING id",
                    [cls.param])
        cls.live_param = cur.fetchone()[0]

        def reading(site, days_ago, status):
            cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, status, reject_reason) "
                        "VALUES (%s, %s, (date_trunc('day', now() AT TIME ZONE 'America/New_York') + interval '12 hours' - %s * interval '1 day') AT TIME ZONE 'America/New_York', "
                        "5, %s, %s, %s, %s)",
                        [site, cls.live_param, days_ago, cls.source, cls.kayden, status, 'bad' if status == 'rejected' else ''])
        # Alfred: validated 40 days ago, provisional yesterday (the USGS pattern). Almond: validated 40 days ago,
        # rejected yesterday.
        reading(cls.alfred_site, 40, 'validated')
        reading(cls.alfred_site, 1, 'provisional')
        reading(cls.almond_site, 40, 'validated')
        reading(cls.almond_site, 1, 'rejected')

    def local_day(self, days_ago):
        return self.scalar(None, "SELECT (now() AT TIME ZONE 'America/New_York')::date - %s", [days_ago])

    def last_reported(self, who=None, sites=None, role='envdb_web'):
        rows = self.q(who, CALL, [sites or [self.alfred_site, self.almond_site]], role=role)
        return {site: day for site, param, day in rows if param == self.live_param}

    def test_public_learns_the_date_of_a_reading_it_cannot_see(self):
        self.assertEqual(self.last_reported()[self.alfred_site], self.local_day(1))
        # ... while the provisional row itself stays invisible to Public.
        self.assertEqual(self.scalar(None, "SELECT count(*) FROM core_observation WHERE parameter_id = %s AND site_id = %s",
                                     [self.live_param, self.alfred_site]), 1)

    def test_rejected_readings_do_not_count(self):
        self.assertEqual(self.last_reported()[self.almond_site], self.local_day(40))

    def test_only_dates_come_back(self):
        # One input (site ids) and exactly three outputs: no value, status or qualifier can leak.
        names = self.scalar(None, "SELECT array_to_string(proargnames, ',') FROM pg_proc WHERE proname = 'series_last_reported'")
        self.assertEqual(names, 'p_site_ids,site_id,parameter_id,last_reported')

    def test_only_the_sites_asked_for(self):
        self.assertEqual(set(self.last_reported(sites=[self.almond_site])), {self.almond_site})

    def test_readonly_may_call_it_like_public(self):
        self.assertEqual(self.last_reported(role='envdb_readonly')[self.alfred_site], self.local_day(1))

    def test_who_may_execute(self):
        for role, allowed in [('envdb_web', True), ('envdb_readonly', True), ('envdb_import', False),
                              ('envdb_migrator', False), ('public', False)]:
            with self.subTest(role=role):
                self.assertEqual(self.scalar(None, "SELECT has_function_privilege(%s, 'public.series_last_reported(bigint[])', 'EXECUTE')",
                                             [role]), allowed)
