"""Accounts step 5: sign-in lockout (NFR S4, A-3) with django-axes, through the real sign-in page as envdb_web, so a
missing grant on axes's tables (migration 0027) fails these tests. accounts/lockout.py explains how axes counts."""
import re
from datetime import datetime, timedelta, timezone as dt_timezone

from axes.models import AccessAttempt
from django.db import connections
from django.db.models import Max, Sum
from django.test import SimpleTestCase

from accounts.lockout import eastern, username
from tests.security.base import DB, SecurityTestCase

from .test_sign_in import GOOD, AccountPageTestCase

WRONG = 'Qz7!Lm2#Vp9%'
PAUSED = re.compile(r'<strong>Sign-in is paused for this account until (\d{1,2}:\d\d [AP]M) ET\.</strong>')


class LockoutTests(AccountPageTestCase):
    def fail_sign_in(self, email='jordan@example.org', times=1, **extra):
        response = None
        for _ in range(times):
            response = self.sign_in(email, WRONG, **extra)
        return response

    def attempts(self, email='jordan@example.org'):
        connections[DB].cursor().execute('RESET ROLE')
        return AccessAttempt.objects.filter(username=email)

    def test_each_failure_says_how_many_tries_are_left(self):
        for left in (4, 3, 2):
            with self.subTest(left=left):
                self.assertIn(f'You have {left} tries left before sign-in pauses for 15 minutes.', self.fail_sign_in().content.decode())
        self.assertIn('You have 1 try left before sign-in pauses for 15 minutes.', self.fail_sign_in().content.decode())

    def test_the_fifth_failure_locks_with_the_unlock_time_in_eastern_time(self):
        response = self.fail_sign_in(times=5)
        self.assertEqual(response.status_code, 429)
        html = response.content.decode()
        newest = self.attempts().aggregate(at=Max('attempt_time'))['at']
        unlock = (newest + timedelta(minutes=15)).replace(second=0, microsecond=0) + timedelta(minutes=1)
        self.assertEqual(PAUSED.search(html).group(1), eastern(unlock))
        self.assertIn('There were 5 failed attempts in a row.', html)
        self.assertIn(f'disabled>Sign in — available at {eastern(unlock)}</button>', html)
        self.assertIn('value="jordan@example.org"', html)  # the typed email is kept
        self.assertNotIn('tries left', html)

    def test_even_the_right_password_is_refused_while_locked(self):
        self.fail_sign_in(times=5)
        response = self.sign_in('jordan@example.org', GOOD)
        self.assertEqual(response.status_code, 429)
        self.assertIsNone(self.signed_in_id())

    def test_one_count_per_email_whatever_its_case(self):
        self.fail_sign_in(' Jordan@Example.ORG', times=3)
        self.assertEqual(self.fail_sign_in('jordan@example.org', times=2).status_code, 429)
        self.assertEqual(set(self.attempts().values_list('username', flat=True)), {'jordan@example.org'})

    def test_every_sign_in_form_counts_against_the_same_email(self):
        # The staff site's own login page does not lower-case what is typed; AXES_USERNAME_CALLABLE does, so failures
        # there and on our sign-in page share one count.
        for _ in range(3):
            self.as_web()
            self.browser.post('/staff/login/', {'username': 'JORDAN@Example.org', 'password': WRONG})
        self.assertEqual(self.fail_sign_in(times=2).status_code, 429)
        self.assertEqual(set(self.attempts().values_list('username', flat=True)), {'jordan@example.org'})

    def test_locks_by_email_not_by_network(self):
        for n in range(5):
            response = self.fail_sign_in(REMOTE_ADDR=f'10.0.0.{n}')  # five different addresses, one email
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.attempts().values('ip_address').distinct().count(), 5)  # really five addresses
        # Someone else on the same network still signs in.
        self.assertEqual(self.sign_in('sam@example.org', GOOD, REMOTE_ADDR='10.0.0.4').status_code, 302)

    def test_rotating_browsers_does_not_get_around_the_lock(self):
        # What axes.W006 (silenced in settings) warns about: here each failure comes from a different browser.
        for n in range(5):
            response = self.fail_sign_in(HTTP_USER_AGENT=f'Browser/{n}')
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.attempts().count(), 5)  # five rows, one count

    def test_an_unknown_email_locks_the_same_way(self):
        self.assertIn('You have 4 tries left', self.fail_sign_in('nobody@example.org').content.decode())
        response = self.fail_sign_in('nobody@example.org', times=4)
        self.assertEqual(response.status_code, 429)
        self.assertRegex(response.content.decode(), PAUSED)

    def test_a_good_sign_in_clears_the_count(self):
        self.fail_sign_in(times=4)
        self.assertEqual(self.sign_in('jordan@example.org', GOOD).status_code, 302)
        self.assertFalse(self.attempts().exists())
        self.browser.logout()
        self.assertIn('You have 1 try left', self.fail_sign_in(times=4).content.decode())  # counting starts again

    def test_guessing_during_the_lock_does_not_extend_it_and_it_lifts_after_15_minutes(self):
        self.fail_sign_in(times=5)
        before = list(self.attempts().values_list('attempt_time', 'failures_since_start'))
        self.fail_sign_in(times=3)  # refused while locked, and not counted
        self.assertEqual(list(self.attempts().values_list('attempt_time', 'failures_since_start')), before)
        self.attempts().update(attempt_time=before[0][0] - timedelta(minutes=16))  # 16 minutes pass
        self.assertEqual(self.sign_in('jordan@example.org', GOOD).status_code, 302)

    def test_no_password_is_stored_with_an_attempt(self):
        self.fail_sign_in(times=2)
        post_data = self.attempts().get().post_data
        self.assertNotIn(WRONG, post_data)
        self.assertIn('password=********************', post_data)
        self.assertEqual(self.attempts().aggregate(n=Sum('failures_since_start'))['n'], 2)

    def test_an_empty_form_counts_nothing(self):
        html = self.sign_in('', '').content.decode()
        self.assertNotIn('tries left', html)
        connections[DB].cursor().execute('RESET ROLE')
        self.assertFalse(AccessAttempt.objects.exists())


class LockoutHelperTests(SimpleTestCase):
    def test_username_is_the_trimmed_lower_case_email(self):
        self.assertEqual(username(None, {'username': '  River@Example.ORG '}), 'river@example.org')
        self.assertIsNone(username(None, {'username': '   '}))
        self.assertIsNone(username(None, {}))

    def test_times_are_shown_in_new_york_time_both_seasons(self):
        self.assertEqual(eastern(datetime(2026, 11, 27, 18, 52, tzinfo=dt_timezone.utc)), '1:52 PM')  # EST
        self.assertEqual(eastern(datetime(2026, 7, 1, 4, 5, tzinfo=dt_timezone.utc)), '12:05 AM')     # EDT


class AxesGrantTests(SecurityTestCase):
    PRIVILEGES = ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER')

    def privileges(self, role, table):
        cur = connections[DB].cursor()
        cur.execute('SELECT p FROM unnest(%s::text[]) AS p WHERE has_table_privilege(%s, %s, p)',
                    [list(self.PRIVILEGES), role, table])
        return {r[0] for r in cur.fetchall()}

    def test_the_web_role_gets_only_what_the_settings_use(self):
        self.assertEqual(self.privileges('envdb_web', 'axes_accessattempt'), {'SELECT', 'INSERT', 'UPDATE', 'DELETE'})
        self.assertEqual(self.privileges('envdb_web', 'axes_accessattemptexpiration'), {'SELECT', 'DELETE'})
        for table in ('axes_accesslog', 'axes_accessfailurelog'):
            with self.subTest(table=table):
                self.assertEqual(self.privileges('envdb_web', table), set())

    def test_import_and_readonly_roles_get_nothing(self):
        for role in ('envdb_import', 'envdb_readonly'):
            for table in ('axes_accessattempt', 'axes_accessattemptexpiration', 'axes_accesslog', 'axes_accessfailurelog'):
                with self.subTest(role=role, table=table):
                    self.assertEqual(self.privileges(role, table), set())
