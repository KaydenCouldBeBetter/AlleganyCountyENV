"""Accounts step 9: two-step sign-in for Admins (G-07; A-4, NFR S10; accounts/twostep.py), through the real pages as
envdb_web. The rule under test: the database sees an Admin only after both steps.

django-otp's throttle (a pause of 1, 2, 4... seconds after each wrong code) is switched off for most tests so a wrong
code can be followed straight away by a right one; ThrottleTests keeps it on."""
import re
import time
from io import StringIO
from unittest import mock

import segno
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import Client, SimpleTestCase, override_settings
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts import twostep
from tests.pages.base import DB
from tests.security.base import SecurityTestCase

from .test_sign_in import GOOD, AccountPageTestCase

KEY = re.compile(r'<span class="ae-code">((?:[A-Z2-7]{4} ){7}[A-Z2-7]{4})</span>')


@override_settings(OTP_TOTP_THROTTLE_FACTOR=0, OTP_STATIC_THROTTLE_FACTOR=0)
class TwoStepTestCase(AccountPageTestCase):
    def kayden_devices(self, model=TOTPDevice, **filters):
        connections[DB].cursor().execute('RESET ROLE')
        return model.objects.filter(user_id=self.kayden, **filters)

    def post(self, path, data):
        self.as_web()
        return self.browser.post(path, data)

    def setup_code(self):
        """The code the unconfirmed authenticator being set up shows now."""
        return self.code_for(self.kayden_devices(confirmed=False).get())

    def recovery_codes(self, *codes):
        connections[DB].cursor().execute('RESET ROLE')
        device = StaticDevice.objects.create(user_id=self.kayden, name='Recovery codes', confirmed=True)
        StaticToken.objects.bulk_create([StaticToken(device=device, token=code) for code in codes])


class PasswordStepTests(TwoStepTestCase):
    def test_stewards_and_analysts_need_only_their_password(self):
        for email, uid in (('sam@example.org', self.sam), ('jordan@example.org', self.jordan)):
            with self.subTest(email=email):
                self.browser = Client()
                self.assertRedirects(self.sign_in(email), '/', fetch_redirect_response=False)
                self.assertEqual(self.signed_in_id(), str(uid))

    def test_after_an_admins_password_nobody_is_signed_in_yet(self):
        before = self.browser.session.session_key
        response = self.sign_in('kayden@example.org')
        self.assertRedirects(response, '/accounts/2fa/setup/', fetch_redirect_response=False)
        self.assertIsNone(self.signed_in_id())                         # so the database sees Public
        self.assertNotEqual(self.browser.session.session_key, before)  # a new session key at the password step
        self.assertEqual(self.visit('/staff/').status_code, 302)
        self.assertIn('Sign in</a>', self.visit('/').content.decode())  # the header still says signed out

    def test_the_admin_check_is_the_databases(self):
        cur = self.act_as(None)  # Public, as during the password step
        for uid, expected in ((self.kayden, True), (self.sam, False), (self.jordan, False), (self.pat, False)):
            with self.subTest(uid=uid):
                cur.execute('SELECT app_user_is_admin(%s)', [uid])
                self.assertIs(cur.fetchone()[0], expected)  # pat is an inactive Admin: no

    def test_the_second_step_pages_need_a_password_first(self):
        for path in ('/accounts/2fa/setup/', '/accounts/2fa/verify/'):
            with self.subTest(path=path):
                self.assertRedirects(self.visit(path), '/accounts/login/', fetch_redirect_response=False)
        self.assertRedirects(self.visit('/accounts/2fa/recovery-codes/'), '/', fetch_redirect_response=False)


class SetupTests(TwoStepTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in('kayden@example.org')

    def test_the_page_shows_a_qr_code_and_the_key_for_an_unconfirmed_authenticator(self):
        html = self.visit('/accounts/2fa/setup/').content.decode()
        self.assertIn('<h1 id="setup-title">Set up two-step sign-in</h1>', html)
        svg = re.search(r'<svg[^>]*class="segno".*?</svg>', html, re.S).group(0)
        self.assertNotIn('script', svg.lower())
        key = KEY.search(html).group(1)
        device = self.kayden_devices().get()
        self.assertFalse(device.confirmed)
        self.assertEqual(key.replace(' ', ''), twostep.b32encode(device.bin_key).decode())
        self.assertIn('autocomplete="one-time-code" inputmode="numeric"', html)

    def test_a_reload_keeps_the_key_and_a_new_sign_in_starts_over(self):
        first = KEY.search(self.visit('/accounts/2fa/setup/').content.decode()).group(1)
        self.assertEqual(KEY.search(self.visit('/accounts/2fa/setup/').content.decode()).group(1), first)
        self.browser = Client()
        self.assertRedirects(self.sign_in('kayden@example.org'), '/accounts/2fa/setup/', fetch_redirect_response=False)
        second = KEY.search(self.visit('/accounts/2fa/setup/').content.decode()).group(1)
        self.assertNotEqual(second, first)
        self.assertEqual(self.kayden_devices().count(), 1)  # the abandoned one is gone

    def test_a_wrong_code_is_refused_and_nothing_is_turned_on(self):
        self.visit('/accounts/2fa/setup/')
        wrong = f'{(int(self.setup_code()) + 1) % 1_000_000:06d}'
        html = self.post('/accounts/2fa/setup/', {'code': wrong}).content.decode()
        self.assertIn('That code didn’t work.', html)
        self.assertIn('Enter the 6 digits your app shows', self.post('/accounts/2fa/setup/', {'code': '12ab'}).content.decode())
        self.assertFalse(self.kayden_devices(confirmed=True).exists())
        self.assertIsNone(self.signed_in_id())

    def test_the_right_code_turns_it_on_signs_in_and_shows_10_recovery_codes_once(self):
        self.visit('/accounts/2fa/setup/')
        response = self.post('/accounts/2fa/setup/', {'code': self.setup_code()})
        self.assertRedirects(response, '/accounts/2fa/recovery-codes/', fetch_redirect_response=False)
        self.assertEqual(self.signed_in_id(), str(self.kayden))
        html = self.visit('/accounts/2fa/recovery-codes/').content.decode()
        shown = re.findall(r'<li><span class="ae-code">([a-z2-7]{8})</span></li>', html)
        self.assertEqual(len(set(shown)), 10)
        self.assertIn('href="/">I’ve saved these codes — continue</a>', html)
        stored = set(StaticToken.objects.filter(device__user_id=self.kayden).values_list('token', flat=True))
        self.assertEqual(stored, set(shown))
        self.assertTrue(self.kayden_devices(confirmed=True).exists())
        self.assertRedirects(self.visit('/accounts/2fa/recovery-codes/'), '/', fetch_redirect_response=False)  # once
        self.assertEqual(self.visit('/staff/').status_code, 200)

    def test_with_an_authenticator_already_set_up_setup_sends_to_the_code_page(self):
        self.authenticator()
        self.assertRedirects(self.visit('/accounts/2fa/setup/'), '/accounts/2fa/verify/', fetch_redirect_response=False)


class CodeStepTests(TwoStepTestCase):
    def setUp(self):
        super().setUp()
        self.device = self.authenticator()

    def test_the_code_page_follows_the_password(self):
        self.assertRedirects(self.sign_in('kayden@example.org'), '/accounts/2fa/verify/', fetch_redirect_response=False)
        html = self.visit('/accounts/2fa/verify/').content.decode()
        self.assertIn('<h1 id="verify-title">Enter your sign-in code</h1>', html)
        self.assertIn('href="/accounts/2fa/verify/?recovery=1">Use a recovery code instead</a>', html)

    def test_a_wrong_code_then_the_right_one_signs_in_and_keeps_next(self):
        self.sign_in('kayden@example.org', next='/towns/')
        wrong = f'{(int(self.code_for(self.device)) + 1) % 1_000_000:06d}'
        refused = self.post('/accounts/2fa/verify/', {'code': wrong}).content.decode()
        self.assertIn('That code didn’t work.', refused)
        self.assertIn('inputmode="numeric" required value=""', refused)  # the box comes back empty for the next code
        self.assertIsNone(self.signed_in_id())
        response = self.post('/accounts/2fa/verify/', {'code': self.code_for(self.device)})
        self.assertRedirects(response, '/towns/', fetch_redirect_response=False)
        self.assertEqual(self.signed_in_id(), str(self.kayden))
        self.assertEqual(self.browser.session[twostep.PASSED], self.device.persistent_id)
        self.assertEqual(self.visit('/staff/').status_code, 200)

    def test_a_code_works_once(self):
        code = self.code_for(self.device)
        self.sign_in('kayden@example.org')
        self.post('/accounts/2fa/verify/', {'code': code})
        self.browser = Client()
        self.sign_in('kayden@example.org')
        self.assertContains(self.post('/accounts/2fa/verify/', {'code': code}), 'That code didn’t work.')

    def test_five_wrong_codes_mean_the_password_again(self):
        self.sign_in('kayden@example.org')
        wrong = f'{(int(self.code_for(self.device)) + 1) % 1_000_000:06d}'
        for _ in range(4):
            self.assertEqual(self.post('/accounts/2fa/verify/', {'code': wrong}).status_code, 200)
        response = self.post('/accounts/2fa/verify/', {'code': wrong})
        self.assertRedirects(response, '/accounts/login/', fetch_redirect_response=False)
        self.assertContains(self.visit('/accounts/login/'), 'Too many wrong codes. Sign in again with your password.')
        self.assertRedirects(self.post('/accounts/2fa/verify/', {'code': self.code_for(self.device)}),
                             '/accounts/login/', fetch_redirect_response=False)
        self.assertIsNone(self.signed_in_id())

    def test_a_recovery_code_works_once_whatever_its_case_or_spacing(self):
        self.recovery_codes('abcd2345', 'efgh6723')
        self.sign_in('kayden@example.org')
        html = self.visit('/accounts/2fa/verify/?recovery=1').content.decode()
        self.assertIn('<h1 id="verify-title">Enter a recovery code</h1>', html)
        response = self.post('/accounts/2fa/verify/?recovery=1', {'code': 'ABCD-2345'})
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        self.assertEqual(self.signed_in_id(), str(self.kayden))
        self.assertContains(self.visit('/'), 'You used a recovery code. 1 recovery code left.')
        self.browser = Client()
        self.sign_in('kayden@example.org')
        self.assertContains(self.post('/accounts/2fa/verify/?recovery=1', {'code': 'abcd 2345'}), 'That code didn’t work.')
        self.assertEqual(self.post('/accounts/2fa/verify/?recovery=1', {'code': 'efgh6723'}).status_code, 302)

    def test_the_second_step_must_come_within_10_minutes(self):
        self.sign_in('kayden@example.org')
        session = self.browser.session
        session[twostep.PENDING]['started'] = time.time() - 601
        session.save()
        self.assertRedirects(self.post('/accounts/2fa/verify/', {'code': self.code_for(self.device)}),
                             '/accounts/login/', fetch_redirect_response=False)
        self.assertIsNone(self.signed_in_id())

    def change_kayden_between_the_steps(self, sql, params):
        self.sign_in('kayden@example.org')
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        self.assertRedirects(self.post('/accounts/2fa/verify/', {'code': self.code_for(self.device)}),
                             '/accounts/login/', fetch_redirect_response=False)
        self.assertIsNone(self.signed_in_id())

    def test_a_password_change_between_the_steps_ends_it(self):
        self.change_kayden_between_the_steps('UPDATE auth_user SET password = %s WHERE id = %s',
                                             [make_password('Hb6^Rn1*Gc5!'), self.kayden])

    def test_deactivation_between_the_steps_ends_it(self):
        # The database keeps one active Admin at all times (protect_last_admin), so Sam becomes one first.
        connections[DB].cursor().execute('INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)',
                                         [self.sam, self.groups['Admin']])
        self.change_kayden_between_the_steps('UPDATE auth_user SET is_active = false WHERE id = %s', [self.kayden])

    def test_losing_the_admin_role_between_the_steps_ends_it(self):
        connections[DB].cursor().execute('INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)',
                                         [self.sam, self.groups['Admin']])
        self.change_kayden_between_the_steps('DELETE FROM auth_user_groups WHERE user_id = %s AND group_id = %s',
                                             [self.kayden, self.groups['Admin']])


@override_settings(OTP_TOTP_THROTTLE_FACTOR=1)
class ThrottleTests(TwoStepTestCase):
    def test_after_a_wrong_code_a_pause_is_asked_and_that_try_is_not_counted(self):
        device = self.authenticator()
        self.sign_in('kayden@example.org')
        wrong = f'{(int(self.code_for(device)) + 1) % 1_000_000:06d}'
        self.post('/accounts/2fa/verify/', {'code': wrong})
        html = self.post('/accounts/2fa/verify/', {'code': self.code_for(device)}).content.decode()
        self.assertIn('Too many tries in a row. Wait 1 second, then enter the newest code.', html)
        self.assertIsNone(self.signed_in_id())
        self.assertEqual(self.browser.session[twostep.PENDING]['wrong'], 1)  # the refused try didn't count
        self.assertEqual(self.kayden_devices().get().throttling_failure_count, 1)  # kept on the device


class AdminSessionTests(TwoStepTestCase):
    def test_an_admin_session_without_the_second_step_is_signed_out(self):
        # A session from before two-step sign-in, or someone made an Admin while signed in.
        connections[DB].cursor().execute('RESET ROLE')
        from django.contrib.auth import get_user_model
        self.browser.force_login(get_user_model().objects.get(pk=self.kayden))
        response = self.visit('/towns/')
        self.assertRedirects(response, '/accounts/login/?next=%2Ftowns%2F', fetch_redirect_response=False)
        self.assertIsNone(self.signed_in_id())

    def test_reset_2fa_removes_the_devices_ends_the_session_and_forces_setup_again(self):
        self.recovery_codes('abcd2345')
        self.assertRedirects(self.sign_in_admin(), '/', fetch_redirect_response=False)
        self.assertEqual(self.visit('/staff/').status_code, 200)
        out = StringIO()
        with self.logged_in_as_migrator():
            call_command('reset_2fa', email=' Kayden@Example.org ', database=DB, stdout=out)
        self.assertIn('Removed two-step sign-in for kayden@example.org.', out.getvalue())
        self.assertFalse(self.kayden_devices().exists() or self.kayden_devices(StaticDevice).exists())
        self.assertEqual(self.visit('/staff/').status_code, 302)  # the session ended at its next request
        self.assertIsNone(self.signed_in_id())
        self.browser = Client()
        self.assertRedirects(self.sign_in('kayden@example.org'), '/accounts/2fa/setup/', fetch_redirect_response=False)

    def test_reset_2fa_for_an_unknown_email_or_an_account_without_it(self):
        out = StringIO()
        with self.logged_in_as_migrator():
            with self.assertRaisesMessage(CommandError, 'No account uses nobody@example.org.'):
                call_command('reset_2fa', email='nobody@example.org', database=DB, stdout=StringIO())
            call_command('reset_2fa', email='sam@example.org', database=DB, stdout=out)
        self.assertIn('had no two-step sign-in set up; nothing changed.', out.getvalue())


class QrCodeTests(SimpleTestCase):
    def test_the_whole_code_scales_to_fit_the_page(self):
        """accounts.css sets the size. Without a viewBox the browser crops the SVG instead of scaling it, which cut off
        two of the three corner squares a scanner needs (Nov 30: no app could scan it)."""
        link = 'otpauth://totp/Allegany%20Env%20Data%3Asam%40example.org?secret=' + 'JBSWY3DPEHPK3PXP' * 2
        tag = re.match(r'<svg[^>]*>', twostep.qr_svg(mock.Mock(config_url=link))).group(0)
        side = segno.make(link, error='m').symbol_size(border=4)[0]  # with the 4-module white border the standard asks for
        drawn = re.search(r'viewBox="0 0 (\d+) (\d+)"', tag)
        self.assertIsNotNone(drawn, tag)
        self.assertEqual({int(n) % side for n in drawn.groups()}, {0})
        self.assertNotRegex(tag, r' (width|height)=')


class TwoStepGrantTests(SecurityTestCase):
    PRIVILEGES = ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER')
    TABLES = ('otp_totp_totpdevice', 'otp_static_staticdevice', 'otp_static_statictoken')

    def privileges(self, role, table):
        cur = connections[DB].cursor()
        cur.execute('SELECT p FROM unnest(%s::text[]) AS p WHERE has_table_privilege(%s, %s, p)',
                    [list(self.PRIVILEGES), role, table])
        return {r[0] for r in cur.fetchall()}

    def test_the_web_role_gets_only_what_the_flow_uses(self):
        expected = {'otp_totp_totpdevice': {'SELECT', 'INSERT', 'UPDATE', 'DELETE'},
                    'otp_static_staticdevice': {'SELECT', 'INSERT', 'UPDATE', 'DELETE'},
                    'otp_static_statictoken': {'SELECT', 'INSERT', 'DELETE'}}
        for table, privileges in expected.items():
            with self.subTest(table=table):
                self.assertEqual(self.privileges('envdb_web', table), privileges)

    def test_import_and_readonly_get_nothing(self):
        for role in ('envdb_import', 'envdb_readonly'):
            for table in self.TABLES:
                with self.subTest(role=role, table=table):
                    self.assertEqual(self.privileges(role, table), set())

    def test_only_the_web_role_may_ask_whether_someone_is_an_admin(self):
        cur = connections[DB].cursor()
        for role, allowed in (('envdb_web', True), ('envdb_import', False), ('envdb_readonly', False),
                              ('public', False)):
            with self.subTest(role=role):
                cur.execute("SELECT has_function_privilege(%s, 'public.app_user_is_admin(bigint)', 'EXECUTE')", [role])
                self.assertIs(cur.fetchone()[0], allowed)
