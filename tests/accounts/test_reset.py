"""Accounts step 7: G-06 Password reset (Django's views with the project's forms, templates and emails), through the
real pages as envdb_web. Django sends the reset email during the request (no database write to wait for), so
mail.outbox has it straight away."""
import re
from datetime import datetime, timedelta
from unittest import mock

from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import mail
from django.core.cache import cache
from django.test import Client

from accounts import tokens
from core.models import AccountToken

from .test_lockout import WRONG
from .test_register import OTHER, RegisterTestCase

User = get_user_model()
LINK = re.compile(r'http://testserver(/accounts/reset/[A-Za-z0-9_-]+/[A-Za-z0-9-]+/)')
NEW = 'Hb6^Rn1*Gc5!'


class ResetTestCase(RegisterTestCase):
    def ask(self, email='jordan@example.org'):
        self.as_web()
        return self.browser.post('/accounts/password-reset/', {'email': email})

    def link(self, message=None):
        return LINK.search((message or mail.outbox[-1]).body).group(1)

    def open(self, path):
        self.as_web()
        return self.browser.get(path, follow=True)

    def set_password(self, path, password=NEW, again=None):
        """Open the emailed link and submit the new password; returns the POST's response."""
        form_url = self.open(path).redirect_chain[-1][0]
        self.as_web()
        return self.browser.post(form_url, {'new_password1': password, 'new_password2': password if again is None else again})


class ResetRequestTests(ResetTestCase):
    def test_the_page_asks_for_an_email(self):
        html = self.visit('/accounts/password-reset/').content.decode()
        self.assertIn('<h1 id="reset-title">Reset your password</h1>', html)
        self.assertIn('name="email"', html)
        self.assertIn('href="/accounts/login/">Cancel</a>', html)

    def test_an_account_gets_one_link_in_both_parts(self):
        response = self.ask(' Jordan@Example.ORG ')
        self.assertRedirects(response, '/accounts/password-reset/sent/', fetch_redirect_response=False)
        [message] = mail.outbox
        self.assertEqual((message.to, message.subject), (['jordan@example.org'], 'Reset your Allegany Env Data password'))
        path = self.link(message)
        self.assertIn(path, message.alternatives[0].content)
        self.assertIn('The link works for 24 hours and can be used once.', message.body)

    def test_the_answer_is_the_same_for_any_address_and_only_accounts_get_mail(self):
        self.register('waiting@example.org')  # registered, never confirmed: inactive
        mail.outbox.clear()
        pages = {}
        for email in ('jordan@example.org', 'nobody@example.org', 'pat@example.org', 'waiting@example.org'):
            with self.subTest(email=email):
                self.browser = Client()
                response = self.ask(email)
                self.assertRedirects(response, '/accounts/password-reset/sent/', fetch_redirect_response=False)
                pages[email] = self.visit('/accounts/password-reset/sent/').content.decode().replace(email, 'EMAIL')
        self.assertEqual(len(set(pages.values())), 1)
        self.assertIn('If an account uses <b>EMAIL</b>, we’ve sent it a reset link. The link works for 24 hours.',
                      pages['nobody@example.org'])
        self.assertEqual([m.to for m in mail.outbox], [['jordan@example.org']])  # pat is inactive, waiting unconfirmed

    def test_at_most_one_reset_email_a_minute_per_address(self):
        self.ask()
        self.ask('JORDAN@example.org')
        self.assertEqual(len(mail.outbox), 1)
        cache.clear()  # the minute passes
        self.ask()
        self.assertEqual(len(mail.outbox), 2)

    def test_a_bad_address_is_explained(self):
        html = self.ask('jordan@').content.decode()
        self.assertIn('Enter an address like name@example.org.', html)
        self.assertEqual(mail.outbox, [])

    def test_the_already_registered_email_links_here(self):
        self.register('jordan@example.org')
        self.assertIn('http://testserver/accounts/password-reset/', mail.outbox[-1].body)


class ResetLinkTests(ResetTestCase):
    def setUp(self):
        super().setUp()
        self.ask()
        self.path = self.link()

    def test_the_link_opens_the_form_without_the_token_in_the_address(self):
        response = self.open(self.path)
        final = response.redirect_chain[-1][0]
        self.assertTrue(final.endswith('/set-password/'))
        self.assertNotIn(self.path.rstrip('/').rsplit('/', 1)[1], final)
        self.assertContains(response, '<h1 id="reset-confirm-title">Set a new password</h1>')
        self.assertContains(response, 'autocomplete="new-password"', count=2)

    def test_a_new_password_works_and_the_old_one_and_the_link_stop(self):
        response = self.set_password(self.path)
        self.assertRedirects(response, '/accounts/reset/done/', fetch_redirect_response=False)
        self.assertContains(self.visit('/accounts/reset/done/'), 'you were signed out on other devices')
        self.assertContains(self.sign_in('jordan@example.org', OTHER), 'The email or password is wrong.')
        self.browser = Client()
        self.assertEqual(self.sign_in('jordan@example.org', NEW).status_code, 302)
        self.browser = Client()
        self.assertContains(self.open(self.path), 'This reset link doesn’t work')  # used once

    def test_resetting_signs_out_every_other_session(self):
        other = self.browser
        self.assertEqual(self.sign_in().status_code, 302)  # jordan signed in on another device
        # Signing in ends links sent before it (Django's token includes the last sign-in), so ask again now.
        self.assertContains(self.open(self.path), 'This reset link doesn’t work')
        self.browser = Client()
        cache.clear()
        self.ask()
        self.set_password(self.link())
        self.browser = other
        self.as_web()
        self.assertNotIn('_auth_user_id', self.browser.get('/').wsgi_request.session)

    def test_resetting_cancels_a_waiting_email_change(self):
        # Someone who knew the old password asked to move the account to their own address; the notice told the owner
        # to reset the password, so that has to stop the link.
        self.as_owner()
        token = tokens.issue(User.objects.get(pk=self.jordan), AccountToken.EMAIL_CHANGE, new_email='thief@example.net')
        before = User.objects.values_list('email', 'username').get(pk=self.jordan)
        self.set_password(self.path)
        self.browser = Client()
        self.assertContains(self.open(f'/accounts/email/{token}/'), 'This link doesn’t work')
        self.as_owner()
        self.assertEqual(User.objects.values_list('email', 'username').get(pk=self.jordan), before)

    def test_the_rules_check_this_accounts_name_and_email(self):
        # Jordan Reyes's name is in core_account, not auth_user: the case the review found Django would miss.
        for password in ('JordanReyes12', 'jordan@example.org'):
            with self.subTest(password=password):
                self.assertContains(self.set_password(self.path, password),
                                    'This password is too similar to your name or email.')
        self.assertContains(self.set_password(self.path, NEW, again=NEW + 'x'),
                            '<a href="#id_new_password2">Confirm new password: The two passwords don’t match. '
                            'Type the same password in both boxes.</a>', html=False)
        self.assertContains(self.set_password(self.path, 'Qz7!Lm2#'), 'This password is too short.')
        self.assertEqual(self.set_password(self.path).status_code, 302)  # the link still works after mistakes

    def test_a_link_works_for_24_hours(self):
        with mock.patch.object(PasswordResetTokenGenerator, '_now',
                               return_value=datetime.now() + timedelta(hours=23, minutes=59)):
            self.assertContains(self.open(self.path), 'Set a new password')

    def test_an_expired_or_mistyped_link_offers_a_new_one(self):
        with mock.patch.object(PasswordResetTokenGenerator, '_now',
                               return_value=datetime.now() + timedelta(hours=24, seconds=1)):
            expired = self.open(self.path)
        mistyped = self.open(self.path[:-2] + ('a/' if self.path[-2] != 'a' else 'b/'))
        for response in (expired, mistyped):
            self.assertContains(response, '<h1 id="reset-confirm-title">This reset link doesn’t work</h1>')
            self.assertContains(response, 'links last 24 hours')
            self.assertContains(response, 'href="/accounts/password-reset/">Request a new link</a>')

    def test_a_reset_lifts_a_lockout_at_once(self):
        for _ in range(5):
            locked = self.sign_in('jordan@example.org', WRONG)
        html = locked.content.decode()
        self.assertEqual(locked.status_code, 429)
        self.assertIn('Wait until then, or reset your password to get back in now.', html)
        self.assertIn('<a class="ae-btn ae-btn--secondary ae-btn--sm" href="/accounts/password-reset/">Reset password</a>', html)
        self.set_password(self.path)
        self.as_owner()
        self.assertFalse(AccessAttempt.objects.filter(username='jordan@example.org').exists())
        self.browser = Client()
        self.assertEqual(self.sign_in('jordan@example.org', NEW).status_code, 302)
