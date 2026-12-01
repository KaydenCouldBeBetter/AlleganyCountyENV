"""Accounts step 10: G-08 My account (accounts/profile.py), with the email change (A-7) and the current-password checks
(review findings 2 and 5), through the real pages as envdb_web."""
import re
from datetime import timedelta
from unittest import mock

from axes.models import AccessAttempt
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connections
from django.test import Client
from django.utils import timezone

from accounts import profile
from accounts.profile import lock_user
from core.models import Account, AccountToken
from tests.pages.base import DB

from .test_register import OTHER, RegisterTestCase
from .test_sign_in import GOOD

User = get_user_model()
WRONG = 'Qz7!Lm2#Vp9%'
NEW_PASSWORD = 'Hb6^Rn1*Gc5!'
LINK = re.compile(r'http://testserver(/accounts/email/[A-Za-z0-9_-]{43}/)')


class ProfileTestCase(RegisterTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in('jordan@example.org')

    def save_profile(self, **fields):
        data = {'action': 'profile', 'full_name': 'Jordan Reyes', 'email': 'jordan@example.org', 'organization': '',
                **fields}
        self.as_web()
        with self.captureOnCommitCallbacks(using=DB, execute=True):
            return self.browser.post('/accounts/profile/', data)

    def change_password(self, old=GOOD, new=NEW_PASSWORD, again=None):
        self.as_web()
        return self.browser.post('/accounts/profile/', {'action': 'password', 'old_password': old,
                                                        'new_password1': new, 'new_password2': again or new})

    def open_email_link(self, path):
        self.as_web()
        return self.browser.get(path, follow=True)

    def email_link(self):
        return LINK.search(next(m for m in mail.outbox if 'confirm the change' in m.body).body).group(1)


class PageTests(ProfileTestCase):
    def test_signed_out_visitors_go_to_sign_in(self):
        self.browser = Client()
        self.assertRedirects(self.visit('/accounts/profile/'), '/accounts/login/?next=/accounts/profile/',
                             fetch_redirect_response=False)

    def test_the_page_shows_the_account_and_its_role(self):
        html = self.visit('/accounts/profile/').content.decode()
        self.assertIn('<h1>My account</h1>', html)
        self.assertIn('value="Jordan Reyes"', html)
        self.assertIn('value="jordan@example.org"', html)
        self.assertIn('<span class="ae-badge ae-badge--neutral">Analyst</span>', html)
        self.assertIn('Run exceedance, proximity, trend and comparison tools', html)
        self.assertIn('Needed only to change your email.', html)
        box = re.search(r'<input[^>]*id="id_current_password"[^>]*>', html).group(0)
        self.assertNotIn(' required', box)  # needed only for an email change

    def test_the_header_links_here(self):
        html = self.visit('/').content.decode()
        self.assertIn('<a class="ae-dropdown-item" href="/accounts/profile/">My account</a>', html)
        self.assertIn('<a href="/accounts/profile/">My account</a>', html)  # the phone menu

    def test_staff_roles_are_described(self):
        self.browser = Client()
        self.sign_in('sam@example.org')
        html = self.visit('/accounts/profile/').content.decode()
        self.assertIn('<span class="ae-badge ae-badge--neutral">Steward</span>', html)
        self.assertIn('<li>Open the staff site</li>', html)
        self.browser = Client()
        self.sign_in_admin()
        html = self.visit('/accounts/profile/').content.decode()
        self.assertIn('<span class="ae-badge ae-badge--neutral">Admin</span>', html)
        self.assertIn('<li>Open the staff site, with two-step sign-in</li>', html)


class ProfileFormTests(ProfileTestCase):
    def test_name_and_organization_save_at_once(self):
        response = self.save_profile(full_name='  Jordan  Q. Reyes ', organization='Alfred State')
        self.assertRedirects(response, '/accounts/profile/', fetch_redirect_response=False)
        self.assertContains(self.visit('/accounts/profile/'), 'Profile saved. Your changes are live.')
        self.as_owner()
        account = Account.objects.get(user_id=self.jordan)
        self.assertEqual((account.full_name, account.organization), ('Jordan Q. Reyes', 'Alfred State'))
        self.assertEqual(mail.outbox, [])

    def test_a_blank_name_is_refused(self):
        html = self.save_profile(full_name='   ').content.decode()
        self.assertIn('Enter your full name.', html)

    def test_an_account_without_a_row_gets_one(self):
        self.browser = Client()
        self.sign_in_admin()  # the Admin fixture has no core_account row
        self.save_profile(full_name='Kayden Admin', email='kayden@example.org')
        self.as_owner()
        self.assertEqual(Account.objects.get(user_id=self.kayden).full_name, 'Kayden Admin')


class EmailChangeTests(ProfileTestCase):
    def test_a_new_email_needs_the_current_password(self):
        self.assertContains(self.save_profile(email='j@example.net'), 'Enter your current password to change your email.')
        self.assertContains(self.save_profile(email='j@example.net', current_password=WRONG),
                            'Your current password is wrong.')
        self.as_owner()
        self.assertEqual(User.objects.get(pk=self.jordan).email, 'jordan@example.org')
        self.assertEqual(AccessAttempt.objects.get(username='jordan@example.org').failures_since_start, 1)  # review 5
        self.assertEqual(mail.outbox, [])

    def test_the_link_goes_to_the_new_address_and_a_masked_notice_to_the_old(self):
        response = self.save_profile(email=' J.Reyes@Example.NET ', current_password=GOOD)
        self.assertRedirects(response, '/accounts/profile/', fetch_redirect_response=False)
        html = self.visit('/accounts/profile/').content.decode()
        self.assertIn('Check j.reyes@example.net for a link to confirm your new email.', html)
        self.assertIn('<strong>Confirm your new email.</strong> We sent a link to <b>j.reyes@example.net</b>.', html)
        confirm, notice = sorted(mail.outbox, key=lambda m: 'confirm the change' not in m.body)
        self.assertEqual(confirm.to, ['j.reyes@example.net'])
        self.assertEqual(notice.to, ['jordan@example.org'])
        self.assertIn('to j***@example.net', notice.body)
        self.assertNotIn('j.reyes@example.net', notice.body + notice.alternatives[0].content)
        self.assertIn('http://testserver/accounts/password-reset/', notice.body)
        self.as_owner()
        self.assertEqual(User.objects.get(pk=self.jordan).email, 'jordan@example.org')  # nothing changes yet

    def test_the_link_changes_email_and_username_and_the_new_one_signs_in(self):
        self.save_profile(email='j.reyes@example.net', current_password=GOOD)
        result = self.open_email_link(self.email_link())
        self.assertEqual(result.redirect_chain, [('/accounts/email/result/', 302)])
        self.assertContains(result, '<h1 id="email-change-title">Email changed</h1>')
        self.as_owner()
        user = User.objects.get(pk=self.jordan)
        self.assertEqual((user.email, user.username), ('j.reyes@example.net', 'j.reyes@example.net'))
        self.assertFalse(AccountToken.objects.filter(user=user).exists())
        self.assertEqual(self.signed_in_id(), str(self.jordan))  # this session stays signed in
        self.browser = Client()
        self.assertContains(self.sign_in('jordan@example.org'), 'The email or password is wrong.')
        self.assertEqual(self.sign_in('j.reyes@example.net').status_code, 302)

    def test_an_address_in_use_gets_the_same_page_and_no_link(self):
        self.save_profile(email='SAM@example.org', current_password=GOOD)
        self.assertIn('We sent a link to <b>sam@example.org</b>', self.visit('/accounts/profile/').content.decode())
        self.assertEqual([m.to for m in mail.outbox], [['jordan@example.org']])  # only the notice

    def test_an_address_taken_before_the_link_is_used_is_refused(self):
        self.save_profile(email='new@example.net', current_password=GOOD)
        self.as_owner()
        # Sam takes it as a username differing only in case: Django's own check would miss this (review 2).
        User.objects.filter(pk=self.sam).update(username='NEW@example.net')
        self.assertContains(self.open_email_link(self.email_link()), 'That email is already in use')
        self.as_owner()
        self.assertEqual(User.objects.get(pk=self.jordan).email, 'jordan@example.org')
        self.assertFalse(AccountToken.objects.filter(user_id=self.jordan).exists())  # the link is used up

    def test_a_second_request_within_a_minute_changes_nothing(self):
        self.save_profile(email='first@example.net', current_password=GOOD)
        self.save_profile(email='second@example.net', current_password=GOOD)
        self.assertContains(self.visit('/accounts/profile/'), 'You asked for an email change less than a minute ago')
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn('We sent a link to <b>first@example.net</b>', self.visit('/accounts/profile/').content.decode())

    def test_a_newer_request_replaces_the_link_and_an_old_one_expires(self):
        self.save_profile(email='first@example.net', current_password=GOOD)
        first = self.email_link()
        self.as_owner()
        AccountToken.objects.filter(user_id=self.jordan).update(sent_at=timezone.now() - timedelta(seconds=61))
        mail.outbox.clear()
        self.save_profile(email='second@example.net', current_password=GOOD)
        self.assertContains(self.open_email_link(first), 'This link doesn’t work')
        second = self.email_link()
        self.as_owner()
        AccountToken.objects.filter(user_id=self.jordan).update(sent_at=timezone.now() - timedelta(hours=24))
        self.assertContains(self.open_email_link(second), 'This link has expired')
        self.assertNotIn('We sent a link', self.visit('/accounts/profile/').content.decode())  # nothing pending
        self.as_owner()
        self.assertEqual(User.objects.get(pk=self.jordan).email, 'jordan@example.org')


class PasswordTests(ProfileTestCase):
    def test_a_new_password_keeps_this_session_and_ends_the_others(self):
        other = Client()
        current = self.browser
        self.browser = other
        self.sign_in('jordan@example.org')
        self.browser = current
        response = self.change_password()
        self.assertRedirects(response, '/accounts/profile/', fetch_redirect_response=False)
        self.assertContains(self.visit('/accounts/profile/'), 'Password changed. You were signed out on your other devices.')
        self.assertEqual(self.signed_in_id(), str(self.jordan))
        self.browser = other
        self.as_web()
        self.assertNotIn('_auth_user_id', self.browser.get('/').wsgi_request.session)
        self.browser = Client()
        self.assertEqual(self.sign_in('jordan@example.org', NEW_PASSWORD).status_code, 302)

    def test_a_new_password_cancels_a_waiting_email_change(self):
        self.save_profile(email='thief@example.net', current_password=GOOD)
        link = self.email_link()
        self.as_owner()
        before = User.objects.values_list('email', 'username').get(pk=self.jordan)
        self.change_password()
        html = self.visit('/accounts/profile/').content.decode()
        self.assertIn('Your pending email change was cancelled.', html)
        self.assertNotIn('We sent a link to', html)
        self.assertContains(self.open_email_link(link), 'This link doesn’t work')
        self.as_owner()
        self.assertEqual(User.objects.values_list('email', 'username').get(pk=self.jordan), before)

    def test_a_password_change_that_finishes_first_stops_the_link(self):
        """The link's request found its row, then waited for the lock while a new password was saved."""
        self.save_profile(email='thief@example.net', current_password=GOOD)
        link = self.email_link()

        def wait(user_id):
            user = lock_user(user_id)
            profile.cancel_email_change(user)
            return user

        with mock.patch('accounts.profile.lock_user', wait):
            self.assertContains(self.open_email_link(link), 'This link doesn’t work')
        self.as_owner()
        self.assertEqual(User.objects.get(pk=self.jordan).email, 'jordan@example.org')

    def test_a_password_change_that_finishes_first_stops_a_request_with_the_old_password(self):
        def wait(user_id):
            user = lock_user(user_id)
            user.set_password(NEW_PASSWORD)
            user.save(update_fields=['password'])
            return user

        with mock.patch('accounts.profile.lock_user', wait):
            self.assertContains(self.save_profile(email='thief@example.net', current_password=GOOD),
                                'Your current password is wrong.')
        self.as_owner()
        self.assertFalse(AccountToken.objects.filter(user_id=self.jordan).exists())
        self.assertEqual(mail.outbox, [])

    def test_mistakes_are_explained(self):
        self.assertContains(self.change_password(old=WRONG), 'Your current password is wrong.')
        self.assertContains(self.change_password(again=NEW_PASSWORD + 'x'), 'The two passwords don’t match.')
        self.assertContains(self.change_password(new='JordanReyes12'), 'This password is too similar to your name or email.')
        self.as_owner()
        self.assertTrue(User.objects.get(pk=self.jordan).check_password(GOOD))

    def test_five_wrong_current_passwords_sign_out_and_pause_sign_in(self):
        for _ in range(4):
            self.assertEqual(self.change_password(old=WRONG).status_code, 200)
        response = self.change_password(old=WRONG)
        self.assertEqual(response.status_code, 429)  # django-axes's locked page, as after 5 failed sign-ins
        self.assertRegex(response.content.decode(), r'Sign-in is paused for this account until \d{1,2}:\d\d [AP]M ET')
        self.assertIsNone(self.signed_in_id())
        self.assertEqual(self.sign_in('jordan@example.org', GOOD).status_code, 429)

    def test_wrong_passwords_count_across_both_forms(self):
        for _ in range(2):
            self.save_profile(email='j@example.net', current_password=WRONG)
        for _ in range(2):
            self.change_password(old=WRONG)
        self.assertEqual(self.change_password(old=WRONG).status_code, 429)
        self.assertIsNone(self.signed_in_id())

    def test_an_admin_keeps_their_second_step_after_a_password_change(self):
        self.browser = Client()
        self.sign_in_admin()
        self.assertRedirects(self.change_password(new=OTHER), '/accounts/profile/', fetch_redirect_response=False)
        self.assertEqual(self.visit('/staff/').status_code, 200)
