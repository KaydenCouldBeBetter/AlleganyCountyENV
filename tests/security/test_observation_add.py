"""S-04 Add a reading (US-14; docs/session-11-staff-readings.md), through the real staff page as envdb_web.

The clocks in New York went forward on March 8, 2026 (2:00 to 3:00 AM) and back on November 1, 2026 (2:00 to 1:00 AM)."""
import html
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.db import connections

from core import admin_observations

from .base import DB
from .test_observation_queue import URL, QueueCase

ADD = f'{URL}add/'
EASTERN = ZoneInfo('America/New_York')


class AddCase(QueueCase):
    def form(self, **changes):
        data = {'site': self.alfred_site, 'parameter': self.param, 'day': '2026-10-14', 'time': '10:20', 'value': '7.3',
                **changes}
        return {k: v for k, v in data.items() if v is not None}

    def add(self, who='sam', **changes):
        return self.post(who, ADD, self.form(**changes))

    def manual_readings(self):
        return self.sql('SELECT id, site_id, parameter_id, observed_at, value, status, entered_by_id, import_run_id, '
                        'source_record_id, reject_reason, correction_reason FROM core_observation '
                        'WHERE data_source_id = %s ORDER BY id', [self.manual])

    def assertRefused(self, response, message):
        self.assertEqual(response.status_code, 200)
        self.assertIn(message, html.unescape(response.content.decode()))
        self.assertEqual(self.manual_readings(), [])

    def options(self, response, name):
        select = re.search(rf'<select name="{name}".*?</select>', response.content.decode(), re.S).group(0)
        return [html.unescape(text) for value, text in re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)', select) if value]


class SaveTests(AddCase):
    def test_it_is_provisional_entered_by_you_and_from_manual_entry(self):
        for who in ('sam', 'casey', 'kayden'):
            with self.subTest(who=who):
                response = self.add(who)
                self.assertRedirects(response, URL, fetch_redirect_response=False)
                (_, site, measure, when, value, *rest), = self.manual_readings()
                self.assertEqual((site, measure, value), (self.alfred_site, self.param, Decimal('7.3')))
                self.assertEqual(when, datetime(2026, 10, 14, 14, 20, tzinfo=timezone.utc))  # 10:20 AM in New York (EDT)
                self.assertEqual(rest, ['provisional', self.users[who], None, None, '', ''])
                audit = self.sql("SELECT user_id, db_role FROM audit.audit_log WHERE table_name = 'core_observation' "
                                 "AND action = 'INSERT' ORDER BY id DESC LIMIT 1")
                self.assertEqual(audit, [(self.users[who], 'envdb_web')])
                self.sql("DELETE FROM core_observation WHERE data_source_id = %s", [self.manual])

    def test_it_says_it_needs_review_and_is_in_the_queue(self):
        response = self.add()
        said = ' '.join(str(m) for m in response.wsgi_request._messages._queued_messages)
        self.assertIn('It is provisional until someone reviews it.', said)
        self.assertIn(self.manual_readings()[0][0], self.listed('sam'))

    def test_fields_the_form_does_not_have_are_ignored(self):
        self.add(status='validated', entered_by=self.kayden, data_source=self.usgs, import_run=self.run_id,
                 source_record_id='x', reviewed_by=self.kayden, correction_reason='a forged reason', observed_at='2020-01-01')
        (row,) = self.manual_readings()
        self.assertEqual(row[3].year, 2026)
        self.assertEqual(list(row[5:]), ['provisional', self.sam, None, None, '', ''])

    def test_flags_are_saved_and_audited(self):
        for flags in ([], ['e'], ['<'], ['e', '>']):
            with self.subTest(flags=flags):
                self.assertEqual(self.add(flags=flags).status_code, 302)
                obs = self.manual_readings()[-1][0]
                self.assertEqual({r[0] for r in self.sql(
                    'SELECT q.code FROM core_observationqualifier oq JOIN core_qualifier q ON q.id = oq.qualifier_id '
                    'WHERE oq.observation_id = %s', [obs])}, set(flags))
                self.assertEqual(self.sql("SELECT count(*) FROM audit.audit_log WHERE table_name = "
                                          "'core_observationqualifier' AND user_id = %s AND new_row ->> 'observation_id' = %s",
                                          [self.sam, str(obs)])[0][0], len(flags))
                self.sql('DELETE FROM core_observationqualifier WHERE observation_id = %s', [obs])
                self.sql('DELETE FROM core_observation WHERE id = %s', [obs])


class WhoAndWhereTests(AddCase):
    def test_only_staff(self):
        for who, status in ((None, 302), ('jordan', 403)):
            for send in (self.get(who, ADD), self.add(who)):
                self.assertEqual(send.status_code, status)
        self.assertEqual(self.manual_readings(), [])

    def test_a_steward_chooses_among_monitoring_sites_in_their_towns(self):
        self.sql("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                 "VALUES ('An oil well', 'oil_gas_well', %s, 'W1', '', ST_SetSRID(ST_MakePoint(-107.95, 42.3), 4326))",
                 [self.source])
        self.assertEqual(self.options(self.get('sam', ADD), 'site'), ['Alfred gage · Alfred'])
        for who in ('casey', 'kayden'):
            self.assertEqual(self.options(self.get(who, ADD), 'site'), ['Alfred gage · Alfred', 'Almond gage · Almond'])

    def test_any_other_site_is_refused(self):
        well = self.one("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, "
                        "location) VALUES ('An oil well', 'oil_gas_well', %s, 'W1', '', "
                        'ST_SetSRID(ST_MakePoint(-107.95, 42.3), 4326)) RETURNING id', [self.source])
        for who, site in (('sam', self.almond_site), ('sam', well), ('kayden', well), ('sam', 999999999), ('sam', '9' * 5000),
                          ('sam', 'x')):
            with self.subTest(who=who, site=str(site)[:12]):
                self.assertRefused(self.add(who, site=site), 'Choose a monitoring site')
        self.assertRefused(self.add(site='\x00'), 'Null characters are not allowed.')  # Django's own message

    def test_the_database_has_the_last_word_on_the_town(self):
        """If the form's list were wrong, row-level security refuses, and the form comes back with what was typed."""
        with mock.patch('core.admin_observations.staff_sites', lambda request: admin_observations.Site.objects.all()):
            response = self.add('sam', site=self.almond_site, value='6.125')
        self.assertRefused(response, 'Your role or your assigned towns don’t allow this change. Nothing was saved.')
        self.assertContains(response, 'value="6.125"')


class ValueTests(AddCase):
    def test_each_measure_shows_its_unit_and_range(self):
        self.assertIn('Dissolved oxygen (mg/L, 0–25)', self.options(self.get('sam', ADD), 'parameter'))

    def test_the_plausible_range(self):
        for value in ('-0.000001', '25.000001', '2750', '-3'):
            with self.subTest(value=value):
                self.assertRefused(self.add(value=value), 'is outside the plausible range for dissolved oxygen (0–25 mg/L). '
                                                          'Check the decimal point or the unit.')
        self.assertRefused(self.add(value='2750'), '2,750 mg/L is outside')
        for n, value in enumerate(('0', '25', '7.123456')):
            self.assertEqual(self.add(value=value, time=f'10:0{n}').status_code, 302)
        self.assertEqual([r[4] for r in self.manual_readings()], [Decimal('0'), Decimal('25'), Decimal('7.123456')])

    def test_not_a_number(self):
        for value in ('', 'x', 'NaN', 'Infinity', '1e999', '7.1234567', '\x00', '9' * 5000):
            with self.subTest(value=value[:10]):
                self.assertRefused(self.add(value=value), '')

    def test_less_than_and_greater_than_not_together(self):
        self.assertRefused(self.add(flags=['<', '>']), 'A value can’t be both')
        for flags in (['A'], ['P'], ['x'], ['\x00']):  # A and P are USGS's own
            with self.subTest(flags=flags):
                self.assertRefused(self.add(flags=flags), '')


class TimeTests(AddCase):
    def stored(self):
        return [r[3] for r in self.manual_readings()]

    def test_times_are_eastern_in_winter_and_summer(self):
        self.add(day='2026-01-15', time='23:30')
        self.add(day='2026-07-15', time='23:30')
        self.assertEqual(self.stored(), [datetime(2026, 1, 16, 4, 30, tzinfo=timezone.utc),
                                         datetime(2026, 7, 16, 3, 30, tzinfo=timezone.utc)])

    def test_an_hour_that_does_not_exist(self):
        for time in ('02:00', '02:30', '02:59'):
            for hour in (None, 'first', 'second'):
                with self.subTest(time=time, hour=hour):
                    self.assertRefused(self.add(day='2026-03-08', time=time, repeated_hour=hour),
                                       'This time doesn’t exist: the clocks went forward')
        for time, utc in (('01:59', 6), ('03:00', 7)):
            self.assertEqual(self.add(day='2026-03-08', time=time).status_code, 302)
            self.assertEqual(self.stored()[-1].hour, utc)

    def test_an_hour_that_happens_twice(self):
        for time in ('01:00', '01:30', '01:59'):
            with self.subTest(time=time):
                self.assertRefused(self.add(day='2026-11-01', time=time), 'This time happened twice')
        self.add(day='2026-11-01', time='01:30', repeated_hour='first')
        self.add(day='2026-11-01', time='01:30', repeated_hour='second')
        self.add(day='2026-11-01', time='00:59')
        self.add(day='2026-11-01', time='02:00')
        self.assertEqual([(t.hour, t.minute) for t in self.stored()], [(5, 30), (6, 30), (4, 59), (7, 0)])

    def test_the_choice_changes_nothing_at_other_times(self):
        for n, hour in enumerate(('first', 'second')):
            self.add(time=f'10:0{n}', repeated_hour=hour)
        self.assertEqual([t.hour for t in self.stored()], [14, 14])

    def test_not_in_the_future_and_not_before_2016(self):
        now = datetime.now(EASTERN)
        later = now + timedelta(minutes=2)
        self.assertRefused(self.add(day=later.date().isoformat(), time=later.strftime('%H:%M'), repeated_hour='second'),
                           'can’t be in the future')
        # Already past in UTC terms, still ahead in New York: typed as a UTC time it would be accepted.
        ahead = now + timedelta(hours=3)
        self.assertRefused(self.add(day=ahead.date().isoformat(), time=ahead.strftime('%H:%M'), repeated_hour='second'),
                           'can’t be in the future')
        for day in ('2015-12-31', '0202-10-14', '0001-01-01'):
            self.assertRefused(self.add(day=day, time='00:00'), 'from 2016 on')
        self.assertRefused(self.add(day='9999-12-31', time='23:59'), 'can’t be in the future')
        self.assertEqual(self.add(day='2016-01-01', time='00:00').status_code, 302)

    def test_a_missing_or_bad_date_or_time(self):
        for changes in ({'day': ''}, {'time': ''}, {'day': '2026-02-30'}, {'time': '25:00'}, {'day': 'x'}, {'time': '\x00'},
                        {'repeated_hour': 'third'}):
            with self.subTest(changes=changes):
                self.assertRefused(self.add(**changes), '')


class DuplicateTests(AddCase):
    def test_the_same_site_measure_and_time_is_refused(self):
        self.add()
        response = self.add(value='8')
        self.assertContains(response, 'already has a reading')
        self.assertEqual(len(self.manual_readings()), 1)
        first = self.manual_readings()[0][0]
        self.assertContains(response, f'(#{first})')

    def test_another_site_time_or_source_is_not_a_duplicate(self):
        self.reading(when='2026-10-14 14:20+00')                             # the same moment, imported
        self.add('kayden')
        for changes in ({'site': self.almond_site}, {'time': '10:21'}, {'day': '2026-10-15'}):
            with self.subTest(changes=changes):
                self.assertEqual(self.add('kayden', **changes).status_code, 302)
        self.assertEqual(len(self.manual_readings()), 4)

    def test_a_rejected_one_can_be_entered_again(self):
        self.add()
        self.sql("UPDATE core_observation SET status = 'rejected', reject_reason = 'a typing error' WHERE data_source_id = %s",
                 [self.manual])
        self.assertEqual(self.add(value='8').status_code, 302)

    def test_the_two_one_thirties_are_different_times(self):
        for hour in ('first', 'second'):
            self.assertEqual(self.add(day='2026-11-01', time='01:30', repeated_hour=hour).status_code, 302)
        self.assertContains(self.add(day='2026-11-01', time='01:30', repeated_hour='first'), 'already has a reading')

    def test_the_form_sent_twice_at_once_adds_one(self):
        """The second request waits for the first, then looks again. Here the first finishes during that wait."""
        real = admin_observations.lock_reading_slot

        def wait(*slot):
            cur = connections[DB].cursor()
            cur.execute('INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, '
                        "entered_by_id, status, reject_reason) VALUES (%s, %s, '2026-10-14 14:20+00', 7.3, %s, %s, "
                        "'provisional', '')", [self.alfred_site, self.param, self.manual, self.sam])
            return real(*slot)

        with mock.patch('core.admin_observations.lock_reading_slot', wait):
            self.assertContains(self.add(), 'already has a reading')
        self.assertEqual(len(self.manual_readings()), 1)

    def test_the_lock_is_a_real_one(self):
        self.add()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()")
        self.assertEqual(cur.fetchone()[0], 1)


class PageTests(AddCase):
    def test_it_says_who_where_from_and_what_happens_next(self):
        self.sql("INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, 'Sam Okafor', '')", [self.sam])
        page = self.get('sam', ADD)
        for text in ('Sam Okafor (manual entry)', 'Manual entry', 'Eastern time', 'provisional until'):
            self.assertContains(page, text)
        self.assertNotContains(page, 'sam@example.org (manual entry)')

    def test_names_are_escaped(self):
        self.sql("UPDATE core_site SET name = '<script>x()</script>' WHERE id = %s", [self.alfred_site])
        page = self.get('sam', ADD).content.decode()
        self.assertNotIn('<script>x()', page)
        self.assertIn('&lt;script&gt;x()', page)

    def test_a_steward_without_towns_is_told_why_the_list_is_empty(self):
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.sam])
        self.assertContains(self.get('sam', ADD), 'no monitoring sites in your assigned towns')
        self.assertNotContains(self.get('kayden', ADD), 'no monitoring sites in your assigned towns')
