"""S-12 Change user (US-19): role, Active and a Steward's localities, through the real staff page as envdb_web.
Kayden's answers U1 and U3 and the risks named here are in docs/session-11-staff-users.md."""
import html
import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client
from django.test.utils import CaptureQueriesContext

from accounts.registration import lock_user
from core import admin_users
from core.models import AccountToken, StewardAssignment

from .base import DB
from .test_users_page import URL, UsersPageCase

User = get_user_model()


class UserFormCase(UsersPageCase):
    def setUp(self):
        super().setUp()
        self.morgan = self.add_user('morgan')

    def path(self, user):
        return f'{URL}{user}/change/'

    def form(self, user, who='kayden', **changes):
        """The page's own fields as a browser would send them, with `changes` made. towns=[...] adds localities and
        remove=[...] ticks Delete for localities already there."""
        page = self.get(who, self.path(user)).content.decode()
        add, remove = changes.pop('towns', []), changes.pop('remove', [])
        self.owner('SELECT 1')
        rows = list(StewardAssignment.objects.filter(user_id=user).order_by('locality__name'))
        opened = re.search(r'name="opened" value="([^"]*)"', page)
        role = re.search(r'name="role" value="(\w+)"[^>]*\bchecked', page)
        data = {'role': role.group(1) if role else '', 'opened': html.unescape(opened.group(1)) if opened else ''}
        if re.search(r'name="is_active"[^>]*\bchecked', page):
            data['is_active'] = 'on'
        data.update({'steward_assignments-TOTAL_FORMS': len(rows) + len(add), 'steward_assignments-INITIAL_FORMS': len(rows),
                     'steward_assignments-MIN_NUM_FORMS': 0, 'steward_assignments-MAX_NUM_FORMS': 1000})
        for n, row in enumerate(rows):
            data.update({f'steward_assignments-{n}-id': row.pk, f'steward_assignments-{n}-user': user})
            if row.locality_id in remove:
                data[f'steward_assignments-{n}-DELETE'] = 'on'
        for n, town in enumerate(add, start=len(rows)):
            data.update({f'steward_assignments-{n}-id': '', f'steward_assignments-{n}-user': user,
                         f'steward_assignments-{n}-locality': town})
        data.update(changes)
        return {k: v for k, v in data.items() if v is not None}

    def save(self, user, who='kayden', **changes):
        return self.post(who, self.path(user), self.form(user, who, **changes))

    def assertSaved(self, response):
        errors = re.findall(r'class="error(?:list|note)[^>]*>(.*?)</', response.content.decode(), re.S)
        self.assertEqual((response.status_code, errors), (302, []))

    def roles(self, user):
        return sorted(r[0] for r in self.owner(
            'SELECT g.name FROM auth_user_groups ug JOIN auth_group g ON g.id = ug.group_id WHERE ug.user_id = %s', [user]))

    def towns(self, user):
        return sorted(r[0] for r in self.owner('SELECT locality_id FROM core_stewardassignment WHERE user_id = %s', [user]))

    def active(self, user):
        return self.owner('SELECT is_active FROM auth_user WHERE id = %s', [user]).fetchone()[0]

    def audit(self, table):
        return self.owner('SELECT action, user_id FROM audit.audit_log WHERE table_name = %s ORDER BY id', [table]).fetchall()

    def access(self, user):
        """(role, localities) as the database answers for this user."""
        return (self.scalar(user, 'SELECT app_role()'), sorted(self.scalar(user, 'SELECT app_localities()')))

    def messages(self, response):
        return response.wsgi_request._messages._queued_messages


class RoleTests(UserFormCase):
    def test_each_change_leaves_exactly_one_role_and_is_audited(self):
        # Start with two memberships, as older data might have.
        self.owner('INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)', [self.morgan, self.groups['Steward']])
        for role in ('Admin', 'Analyst', 'Steward', 'Analyst'):
            with self.subTest(role=role):
                before = len(self.audit('auth_user_groups'))
                self.assertSaved(self.save(self.morgan, role=role))
                self.assertEqual(self.roles(self.morgan), [role])
                self.assertEqual(self.scalar(self.morgan, 'SELECT app_role()'), role.lower())
                new = self.audit('auth_user_groups')[before:]
                self.assertTrue(new)
                self.assertEqual({user for _, user in new}, {self.kayden})

    def test_saving_without_changes_writes_nothing(self):
        for user in (self.morgan, self.sam):
            tables = ('auth_user', 'auth_user_groups', 'core_stewardassignment', 'core_account')
            before = [self.audit(t) for t in tables]
            data, client = self.form(user), self.client_for('kayden')
            with CaptureQueriesContext(connections[DB]) as queries:
                self.assertSaved(client.post(self.path(user), data))
            self.assertEqual([self.audit(t) for t in tables], before)
            self.assertEqual([q['sql'] for q in queries if q['sql'].startswith(('UPDATE "auth_user"', 'DELETE FROM "auth_user',
                                                                                'INSERT INTO "auth_user'))], [])

    def test_a_role_is_required_and_must_be_one_of_the_three(self):
        for role in ('', 'Superuser', 'admin'):
            with self.subTest(role=role):
                self.assertEqual(self.save(self.morgan, role=role).status_code, 200)
        self.assertEqual(self.roles(self.morgan), ['Analyst'])

    def test_fields_the_form_does_not_have_are_ignored(self):
        before = self.owner('SELECT * FROM auth_user WHERE id = %s', [self.morgan]).fetchall()
        self.assertSaved(self.save(self.morgan, email='x@example.net', username='x', password='x', is_staff='on',
                                   is_superuser='on', groups=str(self.groups['Admin']), full_name='X'))
        self.assertEqual(self.owner('SELECT * FROM auth_user WHERE id = %s', [self.morgan]).fetchall(), before)
        self.assertEqual(self.roles(self.morgan), ['Analyst'])


class WhoMaySaveTests(UserFormCase):
    def test_only_an_admin_saves(self):
        data = self.form(self.morgan, role='Admin')
        for who, status in ((None, 302), ('jordan', 403), ('sam', 403)):
            with self.subTest(who=who):
                self.assertEqual(self.post(who, self.path(self.morgan), data).status_code, status)
        self.assertEqual(self.roles(self.morgan), ['Analyst'])

    def test_nobody_changes_their_own_account(self):
        second = self.add_user('robin', group='Admin')  # so the last-Admin rule is not what refuses it
        page = self.get('kayden', self.path(self.kayden)).content.decode()
        self.assertIn('This is your own account.', page)
        self.assertNotIn('name="role"', page)
        self.assertNotIn('name="is_active"', page)
        data = self.form(second, role='Analyst', towns=[self.alfred])
        data.pop('is_active')
        data['opened'] = 'Admin|1|'
        self.assertEqual(self.post('kayden', self.path(self.kayden), data).status_code, 403)
        self.assertEqual((self.roles(self.kayden), self.active(self.kayden), self.towns(self.kayden)), (['Admin'], True, []))

    def test_an_unconfirmed_account_cannot_be_switched_on_promoted_or_given_localities(self):
        for name, link in (('waiting', True), ('blocked', False)):
            user = self.add_user(name, active=False, verified=False, link=link)
            with self.subTest(name):
                page = self.get('kayden', self.path(user)).content.decode()
                self.assertIn('has not confirmed their email', page)
                self.assertNotIn('name="role"', page)
                data = self.form(self.morgan, role='Steward', is_active='on', opened='Analyst|0|', towns=[self.alfred])
                self.assertEqual(self.post('kayden', self.path(user), data).status_code, 403)
                self.assertEqual((self.roles(user), self.active(user), self.towns(user)), (['Analyst'], False, []))


class ActiveTests(UserFormCase):
    def test_deactivating_ends_access_links_and_is_audited_and_can_be_undone(self):
        self.owner('SELECT 1')
        AccountToken.objects.create(user_id=self.morgan, purpose=AccountToken.EMAIL_CHANGE, new_email='m@example.net',
                                    token_hash='a' * 64, sent_at='2026-11-30T12:00Z')
        self.assertSaved(self.save(self.morgan, is_active=None))
        self.assertFalse(self.active(self.morgan))
        self.assertEqual(self.scalar(self.morgan, 'SELECT app_role()'), 'public')
        self.assertEqual(self.audit('auth_user')[-1], ('UPDATE', self.kayden))
        self.owner('SELECT 1')
        self.assertFalse(AccountToken.objects.filter(user_id=self.morgan).exists())
        self.assertSaved(self.save(self.morgan, is_active='on'))
        self.assertEqual(self.scalar(self.morgan, 'SELECT app_role()'), 'analyst')

    def test_a_password_or_email_changed_meanwhile_is_kept(self):
        """The save must not write back the row it read. Both change here after the page has read the account."""
        real = admin_users.UserAdmin.save_model

        def save_model(model_admin, request, obj, form, change):
            connections[DB].cursor().execute("UPDATE auth_user SET password = 'new', email = 'new@example.org' WHERE id = %s",
                                             [obj.pk])
            return real(model_admin, request, obj, form, change)

        with mock.patch.object(admin_users.UserAdmin, 'save_model', save_model):
            self.assertSaved(self.save(self.morgan, is_active=None, role='Steward'))
        self.assertEqual(self.owner('SELECT password, email, is_active FROM auth_user WHERE id = %s', [self.morgan]).fetchone(),
                         ('new', 'new@example.org', False))


class OverlappingSaveTests(UserFormCase):
    def test_a_form_opened_before_another_change_is_refused(self):
        def role():
            self.owner('DELETE FROM auth_user_groups WHERE user_id = %s', [self.morgan])
            self.owner('INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)', [self.morgan, self.groups['Steward']])

        def towns():
            self.owner('INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s, %s, now())',
                       [self.morgan, self.almond])

        def active():
            self.owner('UPDATE auth_user SET is_active = false WHERE id = %s', [self.morgan])

        for change in (role, towns, active):
            with self.subTest(change.__name__):
                data = self.form(self.morgan, role='Admin')
                change()
                before = (self.roles(self.morgan), self.towns(self.morgan), self.active(self.morgan))
                response = self.post('kayden', self.path(self.morgan), data)
                self.assertContains(response, 'Someone else changed this account while you had it open.')
                self.assertEqual((self.roles(self.morgan), self.towns(self.morgan), self.active(self.morgan)), before)

    def test_without_the_opened_value_nothing_is_saved(self):
        for opened in (None, '', 'x'):
            with self.subTest(opened=opened):
                self.assertEqual(self.save(self.morgan, role='Admin', opened=opened).status_code, 200)
        self.assertEqual(self.roles(self.morgan), ['Analyst'])

    def test_the_checks_use_what_is_there_after_waiting_for_the_lock(self):
        def wait(user_id):
            """Another Admin's save finishes while this one waits."""
            cur = connections[DB].cursor()
            cur.execute('INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s, %s, now())',
                        [user_id, self.almond])
            return lock_user(user_id)

        data = self.form(self.morgan, role='Admin')
        with mock.patch('core.admin_users.lock_user', wait):
            response = self.post('kayden', self.path(self.morgan), data)
        self.assertContains(response, 'Someone else changed this account')
        self.assertEqual(self.roles(self.morgan), ['Analyst'])

    def test_the_last_admin_refusal_is_a_form_error(self):
        """Nobody can change their own account, so this happens only when two Admins act at once: the other one has
        just been deactivated by the time this save runs. 0031 makes the trigger count right; the page has to say it."""
        robin = self.add_user('robin', group='Admin')
        for changes in ({'role': 'Analyst'}, {'is_active': None}):
            with self.subTest(changes=changes):
                real = admin_users.UserAdmin.save_model

                def save_model(model_admin, request, obj, form, change):
                    # As if Kayden's own removal had committed first (the session still carries Kayden's identity).
                    cur = connections[DB].cursor()
                    cur.execute('RESET ROLE')
                    cur.execute('DELETE FROM auth_user_groups WHERE user_id = %s', [self.kayden])
                    cur.execute('SET LOCAL ROLE envdb_migrator')  # past row-level security, so only the trigger can refuse
                    return real(model_admin, request, obj, form, change)

                with mock.patch.object(admin_users.UserAdmin, 'save_model', save_model):
                    response = self.save(robin, **changes)
                self.assertContains(response, 'The last active Admin cannot be removed or deactivated. Nothing was saved.')
                self.assertEqual((self.roles(robin), self.active(robin), self.roles(self.kayden)),
                                 (['Admin'], True, ['Admin']))


class LocalityTests(UserFormCase):
    def test_a_steward_gets_towns_and_loses_them(self):
        self.assertSaved(self.save(self.morgan, role='Steward', towns=[self.alfred, self.almond]))
        self.assertEqual(self.access(self.morgan), ('steward', sorted([self.alfred, self.almond])))
        self.assertEqual(self.audit('core_stewardassignment')[-2:], [('INSERT', self.kayden)] * 2)
        self.assertSaved(self.save(self.morgan, remove=[self.alfred]))
        self.assertEqual(self.access(self.morgan), ('steward', [self.almond]))
        self.assertEqual(self.audit('core_stewardassignment')[-1], ('DELETE', self.kayden))

    def test_a_county_covers_its_towns(self):
        self.assertSaved(self.save(self.morgan, role='Steward', towns=[self.county]))
        self.assertLessEqual({self.alfred, self.almond, self.wellsville}, set(self.access(self.morgan)[1]))
        self.assertContains(self.get('kayden', self.path(self.morgan)), 'County · FIPS 99001 · covers all its towns')

    def test_the_same_town_twice_is_a_form_error(self):
        for user, towns in ((self.morgan, [self.alfred, self.alfred]), (self.sam, [self.alfred])):
            with self.subTest(user=user):
                before = self.towns(user)
                self.assertEqual(self.save(user, role='Steward', towns=towns).status_code, 200)
                self.assertEqual(self.towns(user), before)

    def test_only_a_steward_is_given_towns(self):
        for role in ('Analyst', 'Admin'):
            with self.subTest(role=role):
                response = self.save(self.morgan, role=role, towns=[self.alfred])
                self.assertContains(response, 'Only a Steward can be given localities.')
        self.assertEqual((self.roles(self.morgan), self.towns(self.morgan)), (['Analyst'], []))

    def test_a_town_already_there_cannot_be_swapped_for_another(self):
        data = self.form(self.sam)
        data['steward_assignments-0-locality'] = self.wellsville
        self.post('kayden', self.path(self.sam), data)
        self.assertEqual(self.towns(self.sam), [self.alfred])

    def test_another_persons_town_cannot_be_removed_through_this_form(self):
        casey = self.owner('SELECT id FROM core_stewardassignment WHERE user_id = %s', [self.casey]).fetchone()[0]
        data = self.form(self.sam, remove=[self.alfred])
        data['steward_assignments-0-id'] = casey
        self.post('kayden', self.path(self.sam), data)
        self.assertEqual(self.towns(self.casey), [self.county])

    def test_a_former_steward_keeps_towns_with_no_effect_until_they_are_one_again(self):
        """U3: they are kept, so becoming a Steward again has to say which ones apply."""
        self.assertSaved(self.save(self.sam, role='Analyst'))
        self.assertEqual((self.access(self.sam), self.towns(self.sam)), (('analyst', []), [self.alfred]))
        response = self.save(self.sam, role='Steward')
        self.assertSaved(response)
        self.assertIn('have access to them again: Alfred.', ' '.join(str(m) for m in self.messages(response)))
        self.assertEqual(self.access(self.sam), ('steward', [self.alfred]))

    def test_kept_towns_can_be_removed_while_not_a_steward_and_are_then_not_regained(self):
        self.assertSaved(self.save(self.sam, role='Analyst'))
        self.assertSaved(self.save(self.sam, remove=[self.alfred]))
        self.assertEqual(self.towns(self.sam), [])
        response = self.save(self.sam, role='Steward')
        said = ' '.join(str(m) for m in self.messages(response))
        self.assertIn('has no assigned localities', said)
        self.assertNotIn('access to them again', said)

    def test_towns_added_now_are_not_called_regained(self):
        response = self.save(self.morgan, role='Steward', towns=[self.alfred])
        self.assertNotIn('access to them again', ' '.join(str(m) for m in self.messages(response)))

    def test_only_an_admin_can_search_the_localities(self):
        query = {'app_label': 'core', 'model_name': 'stewardassignment', 'field_name': 'locality', 'term': 'Alf'}
        found = self.get('kayden', '/staff/autocomplete/', **query).json()['results']
        self.assertIn(str(self.alfred), [r['id'] for r in found])
        for who, status in ((None, 302), ('jordan', 403), ('sam', 403)):
            with self.subTest(who=who):
                self.assertEqual(self.get(who, '/staff/autocomplete/', **query).status_code, status)


class SessionTests(UserFormCase):
    """What a person who is already signed in can do at their next request."""

    def visit(self, client, path='/staff/'):
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        return client.get(path)

    def signed_in(self, user):
        self.owner('SELECT 1')
        client = Client()
        client.force_login(User.objects.using(DB).get(pk=user))
        return client

    def test_access_changes_at_the_next_request(self):
        client = self.signed_in(self.morgan)
        self.assertEqual(self.visit(client).status_code, 403)
        self.assertSaved(self.save(self.morgan, role='Steward'))
        self.assertEqual(self.visit(client).status_code, 200)
        self.assertSaved(self.save(self.morgan, role='Analyst'))
        self.assertEqual(self.visit(client).status_code, 403)
        self.assertSaved(self.save(self.morgan, is_active=None))
        self.assertEqual(self.visit(client).status_code, 302)

    def test_someone_made_an_admin_while_signed_in_must_sign_in_again(self):
        client = self.signed_in(self.morgan)
        self.assertSaved(self.save(self.morgan, role='Admin'))
        self.assertIn('/accounts/login/', self.visit(client)['Location'])
        self.assertNotIn('_auth_user_id', client.session)


class PersonTests(UserFormCase):
    def test_two_step_shows_its_state_and_no_secret(self):
        self.assertContains(self.get('kayden', self.path(self.morgan)), 'Not set up (only required for Admins)')
        page = self.get('kayden', self.path(self.kayden)).content.decode()  # the harness gave Kayden an authenticator
        self.assertRegex(page, r'Two-step sign-in:?</label>\s*<div class="readonly">On</div>')
        self.owner('SELECT 1')
        key = connections[DB].cursor()
        key.execute('SELECT key FROM otp_totp_totpdevice WHERE user_id = %s', [self.kayden])
        self.assertNotIn(key.fetchone()[0], page)
