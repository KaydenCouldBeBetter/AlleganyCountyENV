"""Accounts step 8: who may use /staff/ (A-5, accounts/staff.py; review finding 1) and the 30-minute idle sign-out for
Stewards and Admins with G-09 (A-6, accounts/middleware.py). Real sign-ins through /accounts/login/ as envdb_web."""
import time
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.db import connections
from django.test import Client, SimpleTestCase

from accounts.middleware import LAST_SEEN
from tests.pages.base import DB

from .test_sign_in import GOOD, AccountPageTestCase


class StaffSiteTests(AccountPageTestCase):
    def staff_get(self, path='/staff/'):
        self.as_web()
        return self.browser.get(path)

    def test_signed_out_visitors_go_to_the_one_sign_in_page(self):
        response = self.staff_get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/staff/login/?next=/staff/')
        self.as_web()
        follow = self.browser.get(response['Location'])
        self.assertRedirects(follow, '/accounts/login/?next=%2Fstaff%2F', fetch_redirect_response=False)

    def test_an_analyst_gets_403(self):
        self.sign_in('jordan@example.org')
        for path in ('/staff/', '/staff/core/auditlog/', '/staff/auth/user/'):
            with self.subTest(path=path):
                self.assertEqual(self.staff_get(path).status_code, 403)

    def test_stewards_and_admins_get_in(self):
        for email in ('sam@example.org', 'kayden@example.org'):
            with self.subTest(email=email):
                self.browser = Client()
                self.sign_in_admin(email) if email.startswith('kayden') else self.sign_in(email)
                response = self.staff_get()
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'Allegany Env — Staff')

    def test_is_staff_is_ignored_the_database_role_decides(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute('UPDATE auth_user SET is_staff = true WHERE id = %s', [self.jordan])
        self.sign_in('jordan@example.org')
        self.assertEqual(self.staff_get().status_code, 403)

    def test_the_staff_login_page_never_signs_anyone_in(self):
        # Even an Admin with is_staff set, whom Django's own admin login would let in on a password alone.
        # (A superuser can't exist at all: the database refuses is_superuser, auth_user_no_superuser.)
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute('UPDATE auth_user SET is_staff = true WHERE id = %s', [self.kayden])
        self.as_web()
        response = self.browser.post('/staff/login/?next=/staff/auth/user/',
                                     {'username': 'kayden@example.org', 'password': GOOD})
        self.assertRedirects(response, '/accounts/login/?next=%2Fstaff%2Fauth%2Fuser%2F', fetch_redirect_response=False)
        self.assertIsNone(self.signed_in_id())
        self.assertEqual(self.staff_get().status_code, 302)  # still signed out

    def test_the_staff_login_page_keeps_next_on_this_site(self):
        self.as_web()
        response = self.browser.get('/staff/login/?next=https://evil.example/')
        self.assertRedirects(response, '/accounts/login/?next=%2Fstaff%2F', fetch_redirect_response=False)

    def test_staff_already_signed_in_skip_the_staff_login_page(self):
        self.sign_in('sam@example.org')
        self.assertRedirects(self.staff_get('/staff/login/'), '/staff/', fetch_redirect_response=False)
        self.browser = Client()
        self.sign_in('jordan@example.org')
        self.assertEqual(self.staff_get('/staff/login/').status_code, 403)


class IdleSignOutTests(AccountPageTestCase):
    def go(self, path='/towns/', method='get'):
        self.as_web()
        return getattr(self.browser, method)(path)

    def idle_for(self, minutes):
        session = self.browser.session
        session[LAST_SEEN] = time.time() - minutes * 60
        session.save()

    def test_staff_idle_for_31_minutes_are_signed_out_and_sent_to_g09(self):
        self.sign_in('sam@example.org')
        self.go('/')
        self.idle_for(31)
        response = self.go('/towns/?sort=name')
        self.assertEqual(response.status_code, 302)
        location = urlsplit(response['Location'])
        self.assertEqual(location.path, '/accounts/login/')
        self.assertEqual(parse_qs(location.query), {'expired': ['1'], 'next': ['/towns/?sort=name']})
        self.assertIsNone(self.signed_in_id())

        html = self.go(response['Location']).content.decode()
        self.assertIn('<strong>You were signed out after 30 minutes without activity.</strong> This protects staff '
                      'accounts. Sign in again and you’ll go back to the page you were on.', html)
        self.assertIn('value="sam@example.org"', html)  # from the session, not the URL
        self.assertNotIn('sam@example.org', response['Location'])
        again = self.sign_in('sam@example.org', next='/towns/?sort=name')
        self.assertRedirects(again, '/towns/?sort=name', fetch_redirect_response=False)

    def test_29_idle_minutes_are_fine_and_each_request_restarts_the_clock(self):
        self.sign_in_admin()
        self.go('/')
        self.idle_for(29)
        self.assertEqual(self.go('/towns/').status_code, 200)
        self.assertLess(time.time() - self.browser.session[LAST_SEEN], 5)
        self.assertEqual(self.signed_in_id(), str(self.kayden))

    def test_analysts_keep_their_session(self):
        self.sign_in('jordan@example.org')
        self.go('/')
        self.assertNotIn(LAST_SEEN, self.browser.session)  # analysts are not timed
        self.idle_for(31)
        self.assertEqual(self.go('/towns/').status_code, 200)
        self.assertEqual(self.signed_in_id(), str(self.jordan))

    def test_an_expired_post_gets_no_next(self):
        self.sign_in('sam@example.org')
        self.go('/')
        self.idle_for(31)
        response = self.go('/accounts/logout/', method='post')
        self.assertEqual(response['Location'], '/accounts/login/?expired=1')

    def test_the_staff_site_times_out_too(self):
        self.sign_in('sam@example.org')
        self.go('/staff/')
        self.idle_for(31)
        self.assertEqual(self.go('/staff/')['Location'], '/accounts/login/?expired=1&next=%2Fstaff%2F')

    def test_the_banner_alone_changes_nothing(self):
        html = self.go('/accounts/login/?expired=1').content.decode()
        self.assertIn('You were signed out after 30 minutes without activity.', html)
        self.assertIn('value=""', html)  # no email without a real sign-out


class MiddlewareOrderTests(SimpleTestCase):
    def test_the_idle_check_runs_after_the_database_knows_who_is_asking(self):
        # Before DatabaseIdentityMiddleware, app_role() would answer 'public' and staff would never time out. Inside
        # a test transaction the previous request's identity lingers, which would hide that; so the order is pinned.
        order = settings.MIDDLEWARE
        self.assertLess(order.index('core.middleware.DatabaseIdentityMiddleware'),
                        order.index('accounts.middleware.StaffIdleTimeoutMiddleware'))
        self.assertLess(order.index('django.contrib.sessions.middleware.SessionMiddleware'),
                        order.index('accounts.middleware.StaffIdleTimeoutMiddleware'))
        # The same holds for the two-step check (step 9), which also asks app_role().
        self.assertLess(order.index('core.middleware.DatabaseIdentityMiddleware'),
                        order.index('accounts.middleware.AdminSecondStepMiddleware'))
