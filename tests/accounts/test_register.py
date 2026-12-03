"""Accounts step 6: G-03 Register, G-04 Check your email, G-05 the link (A-1, US-05), through the real pages as
envdb_web. Emails go out only after the request's transaction commits (accounts/emails.py), so each request that may
send one runs inside captureOnCommitCallbacks; mail.outbox then holds what a visitor would get."""
import re
from datetime import datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core import mail
from django.core.cache import cache
from django.db import connections
from django.utils import timezone

from accounts import registration, tokens, views
from core.models import Account, AccountToken
from tests.pages.base import DB

from .test_sign_in import GOOD, AccountPageTestCase

User = get_user_model()
OTHER = 'Wm4@Tx8!Kd3&'
LINK = re.compile(r'http://testserver/accounts/verify/([A-Za-z0-9_-]{43})/')


class RegisterTestCase(AccountPageTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()  # the "already registered" limit lives in the cache, which outlives each test's rollback

    def register(self, email='river@example.org', password=GOOD, **fields):
        data = {'full_name': 'River Stone', 'email': email, 'organization': 'Alfred State',
                'password1': password, 'password2': password, **fields}
        self.as_web()
        with self.captureOnCommitCallbacks(using=DB, execute=True):
            return self.browser.post('/accounts/register/', data)

    def resend(self, email='river@example.org'):
        self.as_web()
        with self.captureOnCommitCallbacks(using=DB, execute=True):
            return self.browser.post('/accounts/verify/resend/', {'email': email})

    def open_link(self, token):
        self.as_web()
        return self.browser.get(f'/accounts/verify/{token}/', follow=True)

    def as_owner(self):
        connections[DB].cursor().execute('RESET ROLE')  # read past row-level security to check what was written

    def user(self, email='river@example.org'):
        self.as_owner()
        return User.objects.get(email=email)

    def token_row(self, email='river@example.org'):
        self.as_owner()
        return AccountToken.objects.filter(user__email=email, purpose=AccountToken.VERIFY).first()

    def link_in(self, message):
        return LINK.search(message.body).group(1)

    def age_link(self, by, email='river@example.org'):
        """Move this address's link back in time (the 24 hours and the 60 seconds count from sent_at)."""
        self.as_owner()
        AccountToken.objects.filter(user__email=email).update(sent_at=timezone.now() - by)

    def age_session(self, by):
        session = self.browser.session
        session[views.SENT_AT] = (timezone.now() - by).isoformat()
        session.save()


class RegisterPageTests(RegisterTestCase):
    def test_the_page_has_the_g03_fields_and_no_role(self):
        html = self.visit('/accounts/register/').content.decode()
        self.assertIn('<h1 id="register-title">Create an Analyst account</h1>', html)
        for name in ('full_name', 'email', 'organization', 'password1', 'password2'):
            self.assertIn(f'name="{name}"', html)
        self.assertNotIn('name="role"', html)
        self.assertEqual(html.count('autocomplete="new-password"'), 2)
        self.assertIn('Already have an account? <a href="/accounts/login/">Sign in</a>', html)

    def test_the_sign_in_page_links_here(self):
        self.assertIn('New here? <a href="/accounts/register/">Create an Analyst account</a>',
                      self.visit('/accounts/login/').content.decode())

    def test_someone_signed_in_is_sent_to_the_map(self):
        self.sign_in()
        self.as_web()
        self.assertRedirects(self.browser.get('/accounts/register/'), '/', fetch_redirect_response=False)

    def test_mistakes_are_listed_and_the_typed_values_kept_but_never_the_password(self):
        response = self.register(email='river@', password2='Qz7!Lm2#Vp9&')
        html = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn('2 things to fix', html)
        self.assertIn('<a href="#id_email">Email: Enter an address like name@example.org.</a>', html)
        self.assertIn('The two passwords don’t match. Type the same password in both boxes.', html)
        self.assertIn('value="River Stone"', html)
        self.assertIn('value="Alfred State"', html)
        self.assertNotIn(GOOD, html)
        self.assertFalse(self.user_exists('river@'))
        self.assertEqual(mail.outbox, [])

    def test_the_password_rules_check_the_name_and_email_typed(self):
        for password in ('RiverStone12', 'river@example.org'):
            with self.subTest(password=password):
                html = self.register(password=password).content.decode()
                self.assertIn('This password is too similar to your name or email.', html)
        self.assertIn('This password is too short. It must contain at least 12 characters.',
                      self.register(password='Qz7!Lm2#').content.decode())

    def user_exists(self, email):
        self.as_owner()
        return User.objects.filter(email__iexact=email).exists()


class NewAccountTests(RegisterTestCase):
    def test_a_new_email_makes_an_inactive_analyst_and_sends_one_link(self):
        response = self.register(email=' River@Example.ORG ', full_name='  River   Stone ')
        self.assertRedirects(response, '/accounts/verify/sent/', fetch_redirect_response=False)
        user = self.user()
        self.assertEqual((user.username, user.email, user.is_active, user.is_staff, user.is_superuser),
                         ('river@example.org', 'river@example.org', False, False, False))
        self.assertTrue(check_password(GOOD, user.password))
        self.assertTrue(user.password.startswith('argon2'))
        account = Account.objects.get(user=user)
        self.assertEqual((account.full_name, account.organization, account.email_verified_at),
                         ('River Stone', 'Alfred State', None))
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Analyst'])

        [message] = mail.outbox
        self.assertEqual((message.to, message.subject), (['river@example.org'], 'Confirm your email for Allegany Env Data'))
        token = self.link_in(message)
        self.assertIn(f'/accounts/verify/{token}/', message.alternatives[0].content)  # the HTML part has it too
        self.assertTrue(message.body.startswith('Hello,'))
        self.assertNotIn('River Stone', message.body + message.alternatives[0].content)
        self.assertIn('The link works for 24 hours.', message.body)
        row = self.token_row()
        self.assertEqual(row.token_hash, tokens.hash_token(token))
        self.assertNotEqual(row.token_hash, token)

    def test_a_role_sent_with_the_form_is_ignored(self):
        self.register(role='Admin', groups='Steward', is_staff='on', is_superuser='on')
        user = self.user()
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Analyst'])
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_the_database_refuses_any_other_membership_from_a_signed_out_visitor(self):
        self.register()
        uid = self.user().pk
        for group in ('Steward', 'Admin'):
            with self.subTest(group=group), self.assertDbError('42501', 'row-level security'):
                self.q('public', 'INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)',
                       [uid, self.groups[group]])

    def test_no_email_is_sent_when_the_request_fails_after_the_link_was_made(self):
        # The account and link are written, then the request fails: everything rolls back and nothing is sent.
        with mock.patch('accounts.views._remember_send', side_effect=RuntimeError):
            self.as_web()
            with self.captureOnCommitCallbacks(using=DB, execute=True), self.assertRaises(RuntimeError):
                self.browser.post('/accounts/register/', {'full_name': 'River Stone', 'email': 'river@example.org',
                                                          'password1': GOOD, 'password2': GOOD})
        self.assertEqual(mail.outbox, [])


class SameEmailTests(RegisterTestCase):
    """US-05: the visitor can't tell from the page whether an email already had an account."""

    def sent_page(self):
        self.as_web()
        return self.browser.get('/accounts/verify/sent/').content.decode()

    def test_a_confirmed_email_gets_the_same_page_and_an_already_registered_email(self):
        new = self.register('new@example.org')
        new_page = self.sent_page().replace('new@example.org', 'EMAIL')
        self.browser = self.client_class()
        mail.outbox.clear()
        taken = self.register('Jordan@Example.org', password=OTHER)
        self.assertEqual((taken.status_code, taken['Location']), (new.status_code, new['Location']))
        self.assertEqual(self.sent_page().replace('jordan@example.org', 'EMAIL'), new_page)

        jordan = self.user('jordan@example.org')
        self.assertTrue(check_password(GOOD, jordan.password))  # nothing about the account changed
        self.assertEqual(User.objects.filter(email__iexact='jordan@example.org').count(), 1)
        [message] = mail.outbox
        self.assertEqual(message.to, ['jordan@example.org'])
        self.assertIn('an account with this address already exists', message.body)
        self.assertIn('http://testserver/accounts/login/', message.body)
        self.assertNotIn('/accounts/verify/', message.body + message.alternatives[0].content)

    def test_at_most_one_already_registered_email_a_minute(self):
        self.register('jordan@example.org')
        self.register('jordan@example.org')
        self.resend('jordan@example.org')
        self.assertEqual(len(mail.outbox), 1)
        cache.clear()  # the minute passes
        self.register('jordan@example.org')
        self.assertEqual(len(mail.outbox), 2)

    def test_every_branch_hashes_the_password_so_timing_tells_nothing(self):
        for email in ('new@example.org', 'jordan@example.org', 'new@example.org'):  # new, confirmed, still waiting
            with self.subTest(email=email), mock.patch('accounts.registration.make_password',
                                                       wraps=make_password) as hashed:
                self.register(email)
                hashed.assert_called_once_with(GOOD)

    def test_registering_again_while_waiting_replaces_the_details_and_the_link(self):
        self.register()
        first = self.link_in(mail.outbox[0])
        self.age_link(timedelta(seconds=61))
        self.register(password=OTHER, full_name='River Q. Stone', organization='')
        user = self.user()
        self.assertTrue(check_password(OTHER, user.password))
        self.assertEqual(Account.objects.get(user=user).full_name, 'River Q. Stone')
        self.assertEqual(User.objects.filter(email='river@example.org').count(), 1)
        second = self.link_in(mail.outbox[1])
        self.assertContains(self.open_link(first), 'This link doesn’t work')  # the newest link wins
        self.assertContains(self.open_link(second), 'Email confirmed')

    def test_registering_again_within_a_minute_changes_nothing(self):
        self.register()
        self.register(password=OTHER, full_name='Someone Else')
        user = self.user()
        self.assertTrue(check_password(GOOD, user.password))
        self.assertEqual(Account.objects.get(user=user).full_name, 'River Stone')
        self.assertEqual(len(mail.outbox), 1)


class SwitchedOffTests(RegisterTestCase):
    """Review 8: staff switching off an account that never confirmed remove its link row (S-12 will do this); from
    then on nothing a visitor does switches it back on."""

    def test_an_unconfirmed_account_without_its_link_row_stays_off(self):
        self.register()
        token = self.link_in(mail.outbox[0])
        self.as_owner()
        AccountToken.objects.filter(user__email='river@example.org').delete()  # what switching it off does
        self.assertContains(self.open_link(token), 'This link doesn’t work')
        mail.outbox.clear()
        self.register(password=OTHER, full_name='Someone Else')
        self.age_session(timedelta(seconds=61))
        cache.clear()
        self.resend()
        user = self.user()
        self.assertFalse(user.is_active)
        self.assertTrue(check_password(GOOD, user.password))  # registering again changed nothing
        self.assertEqual(Account.objects.get(user=user).full_name, 'River Stone')
        self.assertIsNone(self.token_row())
        self.assertEqual(len(mail.outbox), 2)
        for message in mail.outbox:  # only "already registered", never a new link
            self.assertIn('an account with this address already exists', message.body)
            self.assertIsNone(LINK.search(message.body))


class SendFailureTests(RegisterTestCase):
    def test_a_failed_send_is_logged_without_the_address_and_the_page_is_the_same(self):
        with mock.patch('django.core.mail.EmailMultiAlternatives.send', side_effect=OSError('mail server down')), \
                self.assertLogs('accounts.emails', 'ERROR') as logs:
            response = self.register()
        self.assertRedirects(response, '/accounts/verify/sent/', fetch_redirect_response=False)
        self.assertEqual(logs.output[0].splitlines()[0], 'ERROR:accounts.emails:Could not send the verify email (OSError); delivery failed.')
        self.assertNotIn('river@example.org', '\n'.join(logs.output))
        self.assertFalse(self.user().is_active)  # the account exists; "Send the link again" covers the lost email


class CheckYourEmailTests(RegisterTestCase):
    def test_only_reached_after_registering(self):
        self.assertRedirects(self.visit('/accounts/verify/sent/'), '/accounts/register/', fetch_redirect_response=False)

    def test_names_the_address_and_waits_60_seconds_before_another_send(self):
        self.register()
        html = self.visit('/accounts/verify/sent/').content.decode()
        self.assertIn('We sent a confirmation link to <b>river@example.org</b>. Open it within 24 hours', html)
        self.assertIn('disabled>Send again in 60 seconds</button>', html)
        self.assertNotIn('action="/accounts/verify/resend/"', html)
        self.age_session(timedelta(seconds=59))
        self.assertIn('Send again in 1 second</button>', self.visit('/accounts/verify/sent/').content.decode())
        self.age_session(timedelta(seconds=61))
        html = self.visit('/accounts/verify/sent/').content.decode()
        self.assertIn('action="/accounts/verify/resend/"', html)
        self.assertIn('value="river@example.org"', html)

    def test_resending_too_soon_sends_nothing(self):
        self.register()
        self.assertRedirects(self.resend(), '/accounts/verify/sent/', fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_resend_replaces_the_link_and_says_so_once(self):
        self.register()
        first = self.link_in(mail.outbox[0])
        self.age_link(timedelta(seconds=61))
        self.age_session(timedelta(seconds=61))
        self.resend()
        self.assertEqual(len(mail.outbox), 2)
        html = self.visit('/accounts/verify/sent/').content.decode()
        self.assertRegex(html, r'<strong>Sent again at \d{1,2}:\d\d [AP]M ET\.</strong> Links in earlier emails no longer work')
        self.assertIn('Send again in 60 seconds', html)
        self.assertNotIn('Sent again', self.visit('/accounts/verify/sent/').content.decode())  # once
        self.assertContains(self.open_link(first), 'This link doesn’t work')
        self.assertContains(self.open_link(self.link_in(mail.outbox[1])), 'Email confirmed')

    def test_the_server_keeps_its_own_minute_whatever_the_browser_says(self):
        self.register()
        self.browser = self.client_class()  # a fresh browser has no cooldown of its own
        self.resend()
        self.assertEqual(len(mail.outbox), 1)

    def test_an_address_with_no_account_gets_the_same_page_and_nothing_is_sent(self):
        self.assertRedirects(self.resend('nobody@example.org'), '/accounts/verify/sent/', fetch_redirect_response=False)
        self.assertIn('<b>nobody@example.org</b>', self.visit('/accounts/verify/sent/').content.decode())
        self.assertEqual(mail.outbox, [])

    def test_resend_is_post_only(self):
        self.assertEqual(self.visit('/accounts/verify/resend/').status_code, 405)


class LinkTests(RegisterTestCase):
    def setUp(self):
        super().setUp()
        self.register()
        self.token = self.link_in(mail.outbox[0])

    def test_the_link_switches_the_account_on_once(self):
        response = self.open_link(self.token)
        self.assertEqual(response.redirect_chain, [('/accounts/verify/result/', 302)])  # the token leaves the URL
        self.assertContains(response, '<h1 id="verify-result-title">Email confirmed</h1>')
        self.assertContains(response, '<a class="ae-btn ae-btn--primary" href="/accounts/login/">Sign in</a>')
        user = self.user()
        self.assertTrue(user.is_active)
        self.assertIsNotNone(Account.objects.get(user=user).email_verified_at)
        self.assertIsNone(self.token_row())
        self.assertContains(self.visit('/accounts/verify/result/'), 'Email confirmed')  # a reload still says so
        self.assertContains(self.open_link(self.token), 'This link doesn’t work')       # the link is used up
        self.assertEqual(self.sign_in('river@example.org', GOOD).status_code, 302)

    def test_before_the_link_the_account_cannot_sign_in(self):
        self.assertContains(self.sign_in('river@example.org', GOOD), 'The email or password is wrong.')

    def test_a_link_works_for_24_hours(self):
        self.age_link(timedelta(hours=23, minutes=59))
        self.assertContains(self.open_link(self.token), 'Email confirmed')

    def test_an_expired_link_offers_a_new_one_to_its_address(self):
        self.age_link(timedelta(hours=24))
        response = self.open_link(self.token)
        self.assertContains(response, '<h1 id="verify-result-title">This link has expired</h1>')
        self.assertContains(response, 'We can send a fresh link to <b>river@example.org</b>.')
        self.assertContains(response, '<input type="hidden" name="email" value="river@example.org">')
        self.assertFalse(self.user().is_active)
        self.age_session(timedelta(seconds=61))
        self.resend()
        self.assertContains(self.open_link(self.link_in(mail.outbox[-1])), 'Email confirmed')

    def test_wrong_links_name_no_address(self):
        for token in ('x' * 43, 'short', self.token[:-1] + ('A' if self.token[-1] != 'A' else 'B')):
            with self.subTest(token=token):
                response = self.open_link(token)
                self.assertContains(response, '<h1 id="verify-result-title">This link doesn’t work</h1>')
                self.assertNotContains(response, 'river@example.org')
        self.assertFalse(self.user().is_active)

    def test_the_result_page_alone_is_the_doesnt_work_page(self):
        self.browser = self.client_class()
        self.assertContains(self.visit('/accounts/verify/result/'), 'This link doesn’t work')

    def test_someone_signed_in_is_offered_the_map_not_sign_in(self):
        self.open_link(self.token)
        self.sign_in('river@example.org', GOOD)
        html = self.visit('/accounts/verify/result/').content.decode()
        self.assertIn('Back to the map', html)
        self.assertNotIn('href="/accounts/login/">Sign in</a>', html)


class SessionTimeTests(RegisterTestCase):
    def test_the_session_keeps_an_iso_time_the_cooldown_reads_back(self):
        self.register()
        sent_at = datetime.fromisoformat(self.browser.session[views.SENT_AT])
        self.assertLess(abs((timezone.now() - sent_at).total_seconds()), 5)


class DeactivatedMeanwhileTests(RegisterTestCase):
    """Staff deactivate an unconfirmed account by deleting its link (review 8, S-12). A request that had already found
    the account waiting must not switch it back on or send another link."""

    def setUp(self):
        super().setUp()
        self.register()
        self.token = self.link_in(mail.outbox[0])
        self.age_link(timedelta(seconds=61))
        self.age_session(timedelta(seconds=61))  # or the page stops at this browser's own 60 seconds
        mail.outbox.clear()
        real, self.waited = registration.lock_user, False

        def wait(user_id):
            self.waited = True
            AccountToken.objects.filter(user_id=user_id).delete()  # the deactivation that finished meanwhile
            return real(user_id)

        patch = mock.patch('accounts.registration.lock_user', wait)
        patch.start()
        self.addCleanup(patch.stop)

    def assertStaysOff(self):
        self.assertTrue(self.waited, 'the request never reached the lock')
        self.assertFalse(self.user().is_active)
        self.assertIsNone(self.token_row())
        self.assertNotIn('/accounts/verify/', ''.join(m.body for m in mail.outbox))

    def test_the_link(self):
        self.assertContains(self.open_link(self.token), 'This link doesn’t work')
        self.assertStaysOff()

    def test_registering_again(self):
        before = self.user().password
        self.register(password=OTHER)
        self.assertStaysOff()
        self.assertEqual(self.user().password, before)

    def test_sending_the_link_again(self):
        self.resend()
        self.assertStaysOff()
