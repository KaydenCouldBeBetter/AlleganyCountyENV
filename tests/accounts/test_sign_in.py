"""Accounts step 4: G-02 Sign in, sign out, and the header's signed-out and signed-in variants (G-01).

Every request runs as envdb_web through the identity middleware (tests/pages/base.py). Real accounts use the email as
the username (create_admin, registration), so the fixture users get theirs set that way, with a real password."""
import re
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.db import connections
from django.test import Client

from tests.pages.base import DB, PageTestCase

GOOD = 'Qz7!Lm2#Vp9$'
CSRF = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')


class AccountPageTestCase(PageTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        ids = [cls.kayden, cls.pat, cls.jordan, cls.sam, cls.casey]
        cur.execute('UPDATE auth_user SET username = email, password = %s WHERE id = ANY(%s)', [make_password(GOOD), ids])
        cur.execute("INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, 'Jordan Reyes', ''), "
                    "(%s, 'Sam Okafor', '')",
                    [cls.jordan, cls.sam])

    def setUp(self):
        super().setUp()
        self.browser = Client()
        # The once-a-minute and per-network limits (accounts.emails, accounts.limits) live in the cache, which
        # outlives each test's rollback, and every test request comes from 127.0.0.1.
        cache.clear()

    def as_web(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute('SET LOCAL ROLE envdb_web')

    def visit(self, path):
        self.as_web()
        return self.browser.get(path)

    def sign_in(self, email='jordan@example.org', password=GOOD, **extra):
        """Upper-case keys (REMOTE_ADDR, HTTP_USER_AGENT) go to the request's META; the rest are form fields."""
        meta = {key: value for key, value in extra.items() if key.isupper()}
        fields = {key: value for key, value in extra.items() if not key.isupper()}
        self.as_web()
        return self.browser.post('/accounts/login/', {'username': email, 'password': password, **fields}, **meta)

    def signed_in_id(self):
        return self.browser.session.get('_auth_user_id')

    def authenticator(self, user_id=None):
        """The Admin fixture's confirmed authenticator (made once), ready for a fresh code: last_t is cleared, since
        django-otp accepts each 30-second code only once and tests sign in faster than that."""
        from django_otp.plugins.otp_totp.models import TOTPDevice
        connections[DB].cursor().execute('RESET ROLE')
        device = (TOTPDevice.objects.filter(user_id=user_id or self.kayden, confirmed=True).first()
                  or TOTPDevice.objects.create(user_id=user_id or self.kayden, name='Test app', confirmed=True))
        device.last_t = -1
        device.throttling_failure_count = 0
        device.throttling_failure_timestamp = None
        device.save()
        return device

    def code_for(self, device):
        from django_otp.oath import totp
        return f'{totp(device.bin_key, device.step, device.t0, device.digits, device.drift):06d}'

    def sign_in_admin(self, email='kayden@example.org', **extra):
        """Both steps of an Admin's sign-in (accounts.twostep): the password, then a code from their authenticator.
        Returns the second step's response."""
        device = self.authenticator()
        first = self.sign_in(email, **extra)
        assert first['Location'] == '/accounts/2fa/verify/', first['Location']
        self.as_web()
        return self.browser.post('/accounts/2fa/verify/', {'code': self.code_for(device)})


class SignInPageTests(AccountPageTestCase):
    def test_the_page_has_email_password_and_the_forgot_password_link(self):
        html = self.visit('/accounts/login/').content.decode()
        self.assertIn('<h1 id="sign-in-title">Sign in</h1>', html)
        self.assertIn('type="email" autocomplete="username"', html)
        self.assertIn('type="password" autocomplete="current-password"', html)
        self.assertIn('name="csrfmiddlewaretoken"', html)
        self.assertIn('<a href="/accounts/password-reset/">Forgot your password?</a>', html)  # step 7
        self.assertNotIn('Reset password</a>', html)  # the button is only for the locked state
        self.assertNotIn('href="/accounts/login/?next=', html)  # no Sign in link on the sign-in page itself
        self.assertIn('aria-label="Show password" hidden>Show</button>', html)  # shown only by static/js/password.js

    def test_signs_in_by_email_whatever_its_case_and_spacing(self):
        response = self.sign_in(' Jordan@Example.ORG ')
        self.assertEqual((response.status_code, response['Location']), (302, '/'))
        self.assertEqual(self.signed_in_id(), str(self.jordan))

    def test_a_wrong_password_an_unknown_email_and_an_inactive_account_read_the_same(self):
        # pat is an Admin-group member who is inactive (also what an unverified account is, A-1).
        for email, password in [('jordan@example.org', 'Qz7!Lm2#Vp9%'), ('nobody@example.org', GOOD), ('pat@example.org', GOOD)]:
            with self.subTest(email=email):
                html = self.sign_in(email, password).content.decode()
                self.assertIn('<strong>The email or password is wrong.</strong> Check both and try again.', html)
                self.assertIn('role="alert"', html)
                self.assertIn('Enter your password again.', html)
                self.assertIsNone(self.signed_in_id())

    def test_the_typed_email_is_kept_and_the_password_never_comes_back(self):
        html = self.sign_in('jordan@example.org', 'Qz7!Lm2#Vp9%').content.decode()
        self.assertIn('value="jordan@example.org"', html)
        self.assertNotIn('Qz7!Lm2#Vp9%', html)
        self.assertRegex(html, r'id="id_password"[^>]*aria-invalid="true" aria-describedby="id_password-e"')

    def test_empty_fields_say_what_to_enter(self):
        html = self.sign_in('', '').content.decode()
        self.assertIn('Enter your email.', html)
        self.assertIn('Enter your password.', html)
        self.assertNotIn('The email or password is wrong.', html)

    def test_next_is_followed_only_when_it_stays_on_this_site(self):
        for nxt, expected in [('/towns/', '/towns/'), ('https://evil.example/x', '/'), ('//evil.example/x', '/')]:
            with self.subTest(next=nxt):
                self.browser = Client()
                self.assertEqual(self.sign_in(next=nxt)['Location'], expected)

    def test_someone_already_signed_in_is_sent_on(self):
        self.sign_in()
        self.assertEqual(self.visit('/accounts/login/').status_code, 302)


class SignOutTests(AccountPageTestCase):
    def test_get_is_refused_and_signs_no_one_out(self):
        self.sign_in()
        self.assertEqual(self.visit('/accounts/logout/').status_code, 405)
        self.assertEqual(self.signed_in_id(), str(self.jordan))

    def test_post_signs_out_and_says_so(self):
        self.sign_in()
        self.as_web()
        response = self.browser.post('/accounts/logout/')
        self.assertEqual((response.status_code, response['Location']), (302, '/'))
        self.assertIsNone(self.signed_in_id())
        html = self.visit('/methods/').content.decode()
        self.assertIn('You’re signed out.', html)
        self.assertIn('href="/accounts/login/?next=/methods/"', html)

    def test_sign_out_needs_the_csrf_token(self):
        self.browser = Client(enforce_csrf_checks=True)
        token = CSRF.search(self.visit('/accounts/login/').content.decode()).group(1)
        self.sign_in(csrfmiddlewaretoken=token)
        self.assertEqual(self.signed_in_id(), str(self.jordan))
        self.as_web()
        self.assertEqual(self.browser.post('/accounts/logout/').status_code, 403)
        self.assertEqual(self.signed_in_id(), str(self.jordan))


class HeaderTests(AccountPageTestCase):
    def html(self, path, who=None):
        return self.get(path, who).content.decode()

    def test_signed_out_header_links_to_sign_in_and_back_here(self):
        html = self.html('/towns/?q=wells')
        link = re.search(r'<a href="(/accounts/login/\?next=[^"]+)" class="ae-hide-sm">Sign in</a>', html).group(1)
        self.assertEqual(parse_qs(urlsplit(link.replace('&amp;', '&')).query), {'next': ['/towns/?q=wells']})
        self.assertNotIn('site-account', html)
        self.assertEqual(html.count('>Sign in</a>'), 2)  # bar and phone menu

    def test_analyst_sees_the_account_menu_but_no_staff_link(self):
        html = self.html('/', 'jordan')
        self.assertIn('</svg>Jordan Reyes<span class="ae-role">Analyst</span>', html)
        self.assertIn('<span class="ae-caption">jordan@example.org</span>', html)
        self.assertIn('<form method="post" action="/accounts/logout/">', html)
        self.assertNotIn('>Sign in</a>', html)
        self.assertNotIn('ae-staff-link', html)
        self.assertIn('Signed in as Jordan Reyes (Analyst)', html)  # phone menu

    def test_steward_and_admin_also_see_the_staff_link(self):
        for who, role in [('sam', 'Steward'), ('kayden', 'Admin')]:
            with self.subTest(who=who):
                html = self.html('/', who)
                self.assertIn(f'<span class="ae-role">{role}</span>', html)
                self.assertIn('class="ae-staff-link ae-hide-sm"', html)

    def test_a_user_without_an_account_row_is_named_by_email(self):
        self.assertIn('</svg>kayden@example.org<span class="ae-role">Admin</span>', self.html('/', 'kayden'))

    def test_every_sign_out_form_carries_the_csrf_token(self):
        html = self.html('/', 'jordan')
        forms = re.findall(r'<form method="post" action="/accounts/logout/">(.*?)</form>', html, re.S)
        self.assertEqual(len(forms), 2)  # account menu and phone menu
        for form in forms:
            self.assertIn('name="csrfmiddlewaretoken"', form)
