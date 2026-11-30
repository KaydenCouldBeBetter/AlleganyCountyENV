"""Accounts step 1 (docs/session-8-accounts-plan.md): password hashing and rules (NFR S1), cookie flags (NFR S2)
and session length (A-6). No database: these check settings and Django's password functions only."""
import os
import runpy
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

STRONG = 'Qz7!Lm2#Vp9$'  # 12 characters, not common, not numeric


class PasswordHashingTests(SimpleTestCase):
    def test_new_passwords_are_hashed_with_argon2(self):
        encoded = make_password(STRONG)
        self.assertEqual(identify_hasher(encoded).algorithm, 'argon2')
        self.assertTrue(check_password(STRONG, encoded))

    def test_a_password_hashed_before_the_switch_still_works_and_is_rehashed(self):
        # Django calls the setter with the raw password when the stored hash should be upgraded;
        # User.check_password's setter then saves an Argon2 hash.
        old = make_password(STRONG, hasher='pbkdf2_sha256')
        upgrades = []
        self.assertTrue(check_password(STRONG, old, setter=upgrades.append))
        self.assertEqual(upgrades, [STRONG])

    def test_a_current_argon2_hash_is_not_rehashed(self):
        upgrades = []
        self.assertTrue(check_password(STRONG, make_password(STRONG), setter=upgrades.append))
        self.assertEqual(upgrades, [])

    def test_a_wrong_password_fails_and_upgrades_nothing(self):
        upgrades = []
        self.assertFalse(check_password('Qz7!Lm2#Vp9%', make_password(STRONG, hasher='pbkdf2_sha256'),
                                        setter=upgrades.append))
        self.assertEqual(upgrades, [])


class PasswordRuleTests(SimpleTestCase):
    def codes(self, password, user=None):
        try:
            validate_password(password, user=user)
        except ValidationError as exc:
            return {e.code for e in exc.error_list}
        return set()

    def test_twelve_characters_pass(self):
        self.assertEqual(self.codes(STRONG), set())

    def test_eleven_characters_are_too_short(self):
        self.assertEqual(self.codes(STRONG[:11]), {'password_too_short'})

    def test_common_and_numeric_passwords_are_still_refused(self):
        self.assertIn('password_too_common', self.codes('password1234'))
        self.assertIn('password_entirely_numeric', self.codes('480219375516'))

    def test_a_password_like_the_email_is_refused(self):
        user = get_user_model()(username='jordan.reyes@example.org', email='jordan.reyes@example.org')
        self.assertIn('password_too_similar', self.codes('jordan.reyes@example.org', user=user))


class CookieSettingsTests(SimpleTestCase):
    """config/settings.py is run again in isolation with DJANGO_HTTPS set each way; the running settings are untouched.
    An explicit value is always passed, because load_dotenv() fills in any variable that is missing from .env."""

    def load(self, https):
        with mock.patch.dict(os.environ, {'DJANGO_HTTPS': https}):
            return runpy.run_path(str(Path(settings.BASE_DIR) / 'config' / 'settings.py'))

    def test_development_cookies_are_httponly_and_lax_but_not_secure(self):
        conf = self.load('')
        for prefix in ('SESSION_COOKIE', 'CSRF_COOKIE'):
            self.assertIs(conf[f'{prefix}_HTTPONLY'], True)
            self.assertEqual(conf[f'{prefix}_SAMESITE'], 'Lax')
            self.assertIs(conf[f'{prefix}_SECURE'], False)
        self.assertEqual(conf['SECURE_HSTS_SECONDS'], 0)

    def test_https_switch_turns_on_secure_cookies_and_a_year_of_hsts(self):
        conf = self.load('1')
        self.assertIs(conf['SESSION_COOKIE_SECURE'], True)
        self.assertIs(conf['CSRF_COOKIE_SECURE'], True)
        self.assertEqual(conf['SECURE_HSTS_SECONDS'], 365 * 24 * 60 * 60)
        self.assertIs(conf['SESSION_COOKIE_HTTPONLY'], True)  # unchanged by the switch

    def test_only_the_value_1_turns_https_on(self):
        for value in ('0', 'true', 'yes', ' 1'):
            with self.subTest(value=value):
                self.assertIs(self.load(value)['SESSION_COOKIE_SECURE'], False)


class SessionSettingsTests(SimpleTestCase):
    def test_sign_in_url_and_two_week_sessions(self):
        self.assertEqual(settings.LOGIN_URL, '/accounts/login/')
        self.assertEqual(settings.SESSION_COOKIE_AGE, 14 * 24 * 60 * 60)
