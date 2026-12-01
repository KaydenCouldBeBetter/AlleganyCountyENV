"""S-12: Deactivate (review 8) and the two-step reset (A-4, U2), through the real staff pages as envdb_web."""
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connections
from django.test import Client
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts import registration
from accounts.registration import lock_user
from accounts.twostep import PASSED
from core.admin_users import UserAdmin
from core.models import Account, AccountToken

from .base import DB
from .test_users_form import UserFormCase
from .test_users_page import URL

User = get_user_model()


class DeactivateTests(UserFormCase):
    def send(self, *users, who='kayden', **extra):
        return self.post(who, URL, {'action': 'deactivate', '_selected_action': users, **extra})

    def deactivate(self, *users, who='kayden', **extra):
        return self.send(*users, who=who, confirmed='yes', **extra)

    def said(self, response):
        return ' '.join(str(m) for m in self.messages(response))

    def test_it_asks_first_naming_each_person(self):
        waiting = self.add_user('waiting', active=False, verified=False, link=True)
        response = self.send(self.morgan, waiting)
        self.assertContains(response, '<li>morgan@example.org</li>')
        self.assertContains(response, 'waiting@example.org: <strong>never confirmed their email, so this can’t be undone here')
        self.assertContains(response, 'value="Deactivate 2 users"')
        self.assertNotContains(response, 'select_across')  # only the people named are posted back
        self.assertTrue(self.active(self.morgan))
        self.assertTrue(AccountToken.objects.filter(user_id=waiting).exists())

    def test_it_switches_each_off_and_audits_it(self):
        robin = self.add_user('robin', group='Steward')
        before = len(self.audit('auth_user'))
        response = self.deactivate(self.morgan, robin)
        self.assertIn('Deactivated 2 users.', self.said(response))
        self.assertFalse(self.active(self.morgan) or self.active(robin))
        self.assertEqual(self.audit('auth_user')[before:], [('UPDATE', self.kayden)] * 2)
        self.assertIn('Deactivated 0 users.', self.said(self.deactivate(self.morgan)))

    def test_your_own_account_stops_all_of_it(self):
        self.add_user('robin', group='Admin')  # so the last-Admin rule is not what refuses it
        for send in (self.send, self.deactivate):
            response = send(self.morgan, self.kayden)
            self.assertIn('You can’t deactivate your own account. Nobody was deactivated.', self.said(response))
        self.assertTrue(self.active(self.morgan) and self.active(self.kayden))

    def test_a_refusal_part_way_through_undoes_all_of_it(self):
        robin = self.add_user('robin', group='Admin')
        self.assertLess(self.morgan, robin)  # morgan is switched off first

        def wait(user_id):
            if user_id == robin:  # Kayden's own removal has just been committed by another Admin
                cur = connections[DB].cursor()
                cur.execute('RESET ROLE')
                cur.execute('DELETE FROM auth_user_groups WHERE user_id = %s', [self.kayden])
                cur.execute('SET LOCAL ROLE envdb_web')
            return lock_user(user_id)

        real = UserAdmin.refusal_message

        def after_refusal(model_admin, request, error):
            # A refusal aborts the transaction; only going back to a savepoint lets the request use the database again.
            connections[DB].cursor().execute('SELECT 1')
            return real(model_admin, request, error)

        with (mock.patch('core.admin_users.lock_user', wait),
              mock.patch.object(UserAdmin, 'refusal_message', after_refusal)):
            response = self.deactivate(self.morgan, robin)
        self.assertIn('The last active Admin cannot be removed or deactivated.', self.said(response))
        self.assertTrue(self.active(self.morgan) and self.active(robin))

    def test_only_an_admin_can(self):
        for who in (None, 'jordan', 'sam'):
            with self.subTest(who=who):
                self.assertIn(self.deactivate(self.morgan, who=who).status_code, (302, 403))
                self.assertTrue(self.active(self.morgan))

    def test_there_is_no_delete_action(self):
        self.assertNotContains(self.get('kayden'), 'delete_selected')
        self.post('kayden', URL, {'action': 'delete_selected', '_selected_action': [self.morgan], 'post': 'yes'})
        self.assertTrue(self.active(self.morgan))

    def test_an_unconfirmed_account_stays_off_after_its_link_and_after_registering_again(self):
        """Review 8."""
        uid = self.add_user('waiting', active=False, verified=False)
        self.owner('SELECT 1')
        user = User.objects.get(pk=uid)
        token = registration.tokens.issue(user, AccountToken.VERIFY)
        self.assertIn('Deactivated 1 user.', self.said(self.deactivate(uid)))
        self.act_as('public')
        self.assertEqual(registration.confirm(token), ('invalid', None))
        request = mock.Mock(build_absolute_uri=lambda path: path)
        registration.register(request, full_name='W', email='waiting@example.org', organization='', password='Qz7!Lm2#Vp9%')
        registration.resend(request, 'waiting@example.org')
        self.assertFalse(self.active(uid))
        self.assertFalse(AccountToken.objects.filter(user_id=uid).exists())

    def test_a_link_used_while_the_action_waits_does_not_leave_the_account_on(self):
        uid = self.add_user('waiting', active=False, verified=False, link=True)

        def wait(user_id):
            """Their confirmation finishes first."""
            cur = connections[DB].cursor()
            cur.execute('UPDATE auth_user SET is_active = true WHERE id = %s', [user_id])
            cur.execute('DELETE FROM core_accounttoken WHERE user_id = %s', [user_id])
            return lock_user(user_id)

        with mock.patch('core.admin_users.lock_user', wait):
            self.deactivate(uid)
        self.assertFalse(self.active(uid))

    def test_a_password_changed_meanwhile_is_kept(self):
        def wait(user_id):
            connections[DB].cursor().execute("UPDATE auth_user SET password = 'new' WHERE id = %s", [user_id])
            return lock_user(user_id)

        with mock.patch('core.admin_users.lock_user', wait):
            self.deactivate(self.morgan)
        self.assertEqual(self.owner('SELECT password, is_active FROM auth_user WHERE id = %s', [self.morgan]).fetchone(),
                         ('new', False))


class ResetTwoStepTests(UserFormCase):
    def setUp(self):
        super().setUp()
        self.robin = self.add_user('robin', group='Admin')
        self.device = TOTPDevice.objects.create(user_id=self.robin, name='Phone', confirmed=True)
        codes = StaticDevice.objects.create(user_id=self.robin, name='Recovery codes', confirmed=True)
        StaticToken.objects.create(device=codes, token='abcd2345')
        self.reset = f'{URL}{self.robin}/reset-two-step/'

    def devices(self, user):
        self.owner('SELECT 1')
        return TOTPDevice.objects.filter(user_id=user).count() + StaticDevice.objects.filter(user_id=user).count()

    def test_it_asks_first_and_the_button_shows_only_where_it_works(self):
        self.assertContains(self.get('kayden', self.path(self.robin)), f'href="{self.reset}"')
        for user in (self.morgan, self.kayden):  # nothing set up; your own account
            self.assertNotContains(self.get('kayden', self.path(user)), 'reset-two-step')
        self.assertContains(self.get('kayden', self.reset), 'First make sure it is really them asking.')
        self.assertEqual(self.devices(self.robin), 2)

    def test_it_ends_the_session_removes_both_and_is_audited_without_a_secret(self):
        client = Client()
        client.force_login(User.objects.using(DB).get(pk=self.robin))
        session = client.session
        session[PASSED] = self.device.persistent_id
        session.save()
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        self.assertEqual(client.get('/staff/').status_code, 200)

        before = self.owner('SELECT coalesce(max(id), 0) FROM audit.audit_log').fetchone()[0]
        self.assertRedirects(self.post('kayden', self.reset, {}), self.path(self.robin), fetch_redirect_response=False)
        self.assertEqual(self.devices(self.robin), 0)
        rows = self.owner('SELECT table_name, user_id, new_row FROM audit.audit_log WHERE id > %s', [before]).fetchall()
        (table, user, new), = [r for r in rows if r[0] == 'core_account']
        self.assertEqual(user, self.kayden)
        self.assertIn('two_step_reset_at', str(new))
        for secret in (self.device.key, 'abcd2345'):
            self.assertNotIn(secret, str(rows))

        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        self.assertIn('/accounts/login/', client.get('/staff/')['Location'])
        self.assertContains(self.get('kayden', self.path(self.robin)), 'last reset')

    def test_only_another_admin_can(self):
        for who, path in ((None, self.reset), ('jordan', self.reset), ('sam', self.reset),
                          ('kayden', f'{URL}{self.kayden}/reset-two-step/')):
            for send in (self.get, lambda w, p: self.post(w, p, {})):
                with self.subTest(who=who, path=path):
                    self.assertIn(send(who, path).status_code, (302, 403) if who is None else (403,))
        self.assertEqual(self.devices(self.robin), 2)
        self.assertEqual(self.devices(self.kayden), 1)  # the harness's authenticator

    def test_a_reset_that_could_not_be_recorded_is_refused(self):
        self.owner('DELETE FROM core_account WHERE user_id = %s', [self.robin])
        response = self.post('kayden', self.reset, {})
        self.assertIn('no profile to record the reset on', ' '.join(str(m) for m in self.messages(response)))
        self.assertEqual(self.devices(self.robin), 2)

    def test_nothing_to_reset_or_nobody_there(self):
        response = self.post('kayden', f'{URL}{self.morgan}/reset-two-step/', {})
        self.assertIn('isn’t set up', ' '.join(str(m) for m in self.messages(response)))
        self.owner('SELECT 1')
        self.assertIsNone(Account.objects.get(user_id=self.morgan).two_step_reset_at)
        self.assertEqual(self.get('kayden', f'{URL}999999999/reset-two-step/').status_code, 404)

    def test_the_command_records_it_too(self):
        with self.logged_in_as_migrator():
            call_command('reset_2fa', email='robin@example.org', database=DB, stdout=StringIO())
        self.owner('SELECT 1')
        self.assertIsNotNone(Account.objects.get(user_id=self.robin).two_step_reset_at)
        self.assertEqual(self.devices(self.robin), 0)
        row = self.owner("SELECT user_id, db_role FROM audit.audit_log WHERE table_name = 'core_account' ORDER BY id DESC LIMIT 1")
        self.assertEqual(row.fetchone(), (None, 'envdb_migrator'))
