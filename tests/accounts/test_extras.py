"""Review extras (Nov 28): the per-network email cap (review 9, accounts/limits.py), purge_unconfirmed (review 10) and
"Haven't confirmed your email?" on the sign-in page."""
import re
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import Client, override_settings
from django.utils import timezone

from accounts.limits import TOO_MANY
from core.models import Account, AccountToken
from tests.pages.base import DB

from .test_register import RegisterTestCase
from .test_sign_in import GOOD

User = get_user_model()


@override_settings(ACCOUNTS_EMAILS_PER_IP_PER_HOUR=3)
class NetworkCapTests(RegisterTestCase):
    def post(self, path, data, address='10.1.1.1'):
        self.as_web()
        with self.captureOnCommitCallbacks(using=DB, execute=True):
            return self.browser.post(path, data, REMOTE_ADDR=address)

    def register_as(self, email, address='10.1.1.1'):
        return self.post('/accounts/register/', {'full_name': 'River Stone', 'email': email, 'password1': GOOD,
                                                 'password2': GOOD}, address)

    def test_register_resend_and_reset_share_one_budget_per_network(self):
        self.assertEqual(self.register_as('a@example.org').status_code, 302)
        self.browser = Client()
        self.assertEqual(self.post('/accounts/password-reset/', {'email': 'jordan@example.org'}).status_code, 302)
        self.browser = Client()
        self.assertEqual(self.post('/accounts/verify/resend/', {'email': 'nobody@example.org'}).status_code, 302)
        sent = len(mail.outbox)

        refused = self.register_as('b@example.org')
        self.assertEqual(refused.status_code, 429)
        self.assertIn(TOO_MANY, refused.content.decode())
        self.as_owner()
        self.assertFalse(User.objects.filter(email='b@example.org').exists())
        reset = self.post('/accounts/password-reset/', {'email': 'sam@example.org'})
        self.assertEqual(reset.status_code, 429)
        self.assertIn(TOO_MANY, reset.content.decode())
        self.browser = Client()
        self.post('/accounts/verify/resend/', {'email': 'jordan@example.org'})
        self.assertContains(self.visit('/accounts/login/'), TOO_MANY)
        self.assertEqual(len(mail.outbox), sent)  # nothing past the cap

    def test_another_network_has_its_own_budget(self):
        for n in range(3):
            self.browser = Client()
            self.register_as(f'r{n}@example.org')
        self.browser = Client()
        self.assertEqual(self.register_as('r3@example.org').status_code, 429)
        self.browser = Client()
        self.assertEqual(self.register_as('r3@example.org', address='10.2.2.2').status_code, 302)

    def test_mistakes_in_the_form_do_not_use_the_budget(self):
        for _ in range(5):
            self.post('/accounts/register/', {'full_name': 'x', 'email': 'bad@', 'password1': GOOD, 'password2': GOOD})
        self.assertEqual(self.register_as('ok@example.org').status_code, 302)


class ResendFromSignInTests(RegisterTestCase):
    def test_everyone_sees_it_and_it_reaches_check_your_email(self):
        html = self.visit('/accounts/login/').content.decode()
        self.assertIn('<summary>Haven’t confirmed your email?</summary>', html)
        self.assertIn('<form method="post" action="/accounts/verify/resend/"', html)
        self.register()
        self.browser = Client()
        self.age_link(timedelta(seconds=61))
        response = self.resend()
        self.assertRedirects(response, '/accounts/verify/sent/', fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 2)  # the registration link, then a fresh one

    def test_it_keeps_the_email_typed_into_the_sign_in_form(self):
        html = self.sign_in('river@example.org', GOOD).content.decode()
        self.assertIn('id="id_resend_email" name="email" type="email" autocomplete="email" maxlength="150" required '
                      'value="river@example.org"', html)

    def test_a_bad_address_is_explained(self):
        self.as_web()
        self.browser.post('/accounts/verify/resend/', {'email': 'river@'})
        self.assertContains(self.visit('/accounts/login/'), 'Enter an address like name@example.org.')


class PurgeTests(RegisterTestCase):
    def purge(self, *args, **options):
        out = StringIO()
        with self.logged_in_as_migrator():
            call_command('purge_unconfirmed', *args, database=DB, stdout=out, **options)
        return out.getvalue()

    def test_the_command_really_runs_as_the_migrator(self):
        with self.logged_in_as_migrator():
            cur = connections[DB].cursor()
            cur.execute('SET LOCAL ROLE NONE')
            cur.execute('SELECT current_user, rolsuper FROM pg_roles WHERE rolname = current_user')
            self.assertEqual(cur.fetchone(), ('envdb_migrator', False))

    def emails_in_use(self):
        self.as_owner()
        return set(User.objects.values_list('email', flat=True))

    def test_only_old_never_confirmed_registrations_go(self):
        for email in ('old@example.org', 'recent@example.org', 'confirmed@example.org', 'off@example.org'):
            self.register(email)
            self.browser = Client()
        self.age_link(timedelta(days=8), email='old@example.org')
        self.age_link(timedelta(days=8), email='off@example.org')
        token = re.search(r'/accounts/verify/([A-Za-z0-9_-]{43})/', mail.outbox[2].body).group(1)
        self.open_link(token)  # confirmed@ confirms
        self.as_owner()
        AccountToken.objects.filter(user__email='off@example.org').delete()  # staff switched it off (review 8)
        before = self.emails_in_use()

        out = self.purge()
        self.assertEqual(out.strip(), 'Removed 1 never-confirmed registration and 0 expired email-change links '
                                      '(older than 7 days).')
        self.assertEqual(before - self.emails_in_use(), {'old@example.org'})
        self.assertFalse(Account.objects.filter(user__email='old@example.org').exists())
        self.assertNotIn('@', out)  # counts only, never addresses

    def test_a_dry_run_changes_nothing(self):
        self.register('old@example.org')
        self.age_link(timedelta(days=8), email='old@example.org')
        before = self.emails_in_use()
        self.assertIn('Would remove 1 never-confirmed registration', self.purge('--dry-run'))
        self.assertEqual(self.emails_in_use(), before)

    def test_old_expired_email_change_links_go_and_recent_ones_stay(self):
        self.as_owner()
        now = timezone.now()
        for uid, age in ((self.jordan, timedelta(days=9)), (self.sam, timedelta(days=2))):
            AccountToken.objects.create(user_id=uid, purpose=AccountToken.EMAIL_CHANGE, new_email=f'{uid}@example.net',
                                        token_hash=f'{uid:064x}', sent_at=now - age)
        self.assertIn('and 1 expired email-change link ', self.purge())
        self.assertEqual(list(AccountToken.objects.values_list('user_id', flat=True)), [self.sam])

    def test_days_must_be_at_least_one(self):
        with self.assertRaisesMessage(CommandError, '--days must be at least 1'):
            self.purge('--days', '0')
