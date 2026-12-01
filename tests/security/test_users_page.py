"""S-12 Users list (US-19): Admins only, through the real staff pages as envdb_web."""
from datetime import datetime, timezone

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connections
from django.test.utils import CaptureQueriesContext
from django.urls import NoReverseMatch, reverse

from core.models import Account, AccountToken

from .base import DB
from .staff_page import StaffPageCase

URL = '/staff/auth/user/'
User = get_user_model()


class UsersPageCase(StaffPageCase):
    url = URL

    def owner(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur

    def add_user(self, name, group='Analyst', active=True, verified=True, link=False, full_name=None):
        self.owner('SELECT 1')
        user = User.objects.create(username=f'{name}@example.org', email=f'{name}@example.org', is_active=active, password='!')
        Account.objects.create(user=user, full_name=full_name or name.title(),
                               email_verified_at=datetime(2026, 11, 1, tzinfo=timezone.utc) if verified else None)
        self.owner('INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)', [user.pk, self.groups[group]])
        if link:
            AccountToken.objects.create(user=user, purpose=AccountToken.VERIFY, token_hash=f'{user.pk:064x}',
                                        sent_at=datetime.now(timezone.utc))
        return user.pk

    def listed(self, who='kayden', **params):
        """{email: {column: text}} for the rows shown."""
        response = self.get(who, **params)
        self.assertEqual(response.status_code, 200)
        names = ('email_text', 'full_name', 'role_text', 'localities_text', 'status_badge', 'last_sign_in')
        columns = [self.col(response, name) for name in names]
        return {row[0]: dict(zip(names, row)) for row in zip(*columns)}


class AccessTests(UsersPageCase):
    def test_only_an_active_admin_sees_the_list_or_a_person(self):
        person = f'{URL}{self.jordan}/change/'
        for path in (URL, person):
            with self.subTest(path=path):
                self.assertEqual(self.get('kayden', path).status_code, 200)
                self.assertEqual(self.get(None, path).status_code, 302)
                for who in ('jordan', 'sam'):
                    self.assertEqual(self.get(who, path).status_code, 403)

    def test_is_staff_gives_nothing(self):
        self.owner('UPDATE auth_user SET is_staff = true WHERE id = %s', [self.sam])
        self.assertEqual(self.get('sam').status_code, 403)

    def test_djangos_own_user_and_group_pages_are_gone(self):
        self.assertNotIn(Group, admin.site._registry)
        self.assertEqual(self.get('kayden', '/staff/auth/group/').status_code, 404)
        with self.assertRaises(NoReverseMatch):
            reverse('admin:auth_user_password_change', args=[self.jordan])
        before = self.owner('SELECT password FROM auth_user WHERE id = %s', [self.jordan]).fetchone()
        self.post('kayden', f'{URL}{self.jordan}/password/', {'password1': 'Qz7!Lm2#Vp9%', 'password2': 'Qz7!Lm2#Vp9%'})
        self.assertEqual(self.owner('SELECT password FROM auth_user WHERE id = %s', [self.jordan]).fetchone(), before)

    def test_nobody_adds_or_deletes(self):
        for path in (f'{URL}add/', f'{URL}{self.jordan}/delete/'):
            with self.subTest(path=path):
                self.assertEqual(self.get('kayden', path).status_code, 403)
                self.assertEqual(self.post('kayden', path, {'post': 'yes'}).status_code, 403)
        self.assertTrue(self.owner('SELECT 1 FROM auth_user WHERE id = %s', [self.jordan]).fetchone())

    def test_the_url_cannot_filter_by_field(self):
        """Or an Admin could read a password hash one character at a time."""
        for lookup in ({'password__startswith': '!'}, {'password__startswith': 'x'}, {'is_superuser__exact': '0'},
                       {'account_tokens__token_hash__startswith': '0'}, {'password': '!'}, {'email__startswith': 'j'},
                       {'role__password__startswith': '!'}):
            with self.subTest(lookup=lookup):
                response = self.get('kayden', **lookup)
                self.assertNotEqual(response.status_code, 200)
                self.assertNotIn('example.org', response.content.decode().split('id="changelist', 1)[-1])

    def test_no_secret_is_on_the_page(self):
        self.owner("UPDATE auth_user SET password = 'argon2$secret-hash' WHERE id = %s", [self.jordan])
        for path in (URL, f'{URL}{self.jordan}/change/'):
            self.assertNotIn('secret-hash', self.get('kayden', path).content.decode())


class ListTests(UsersPageCase):
    def test_each_column(self):
        self.add_user('morgan', full_name='Morgan Chen')
        self.owner("UPDATE auth_user SET last_login = '2026-11-02 03:30+00' WHERE email = 'morgan@example.org'")
        people = self.listed()
        self.assertEqual(people['morgan@example.org'], {
            'email_text': 'morgan@example.org', 'full_name': 'Morgan Chen', 'role_text': 'Analyst', 'localities_text': '—',
            'status_badge': 'Active', 'last_sign_in': '2026-11-01 22:30'})
        self.assertEqual(people['sam@example.org']['localities_text'], 'Alfred')
        self.assertEqual(people['sam@example.org']['full_name'], '—')  # made outside registration: no account row
        self.assertEqual(people['kayden@example.org']['localities_text'], '— (all)')
        self.assertEqual(people['pat@example.org']['status_badge'], 'Inactive')

    def test_towns_kept_by_someone_who_is_not_a_steward_have_no_effect(self):
        for who, text in ((self.jordan, 'Almond (no effect)'), (self.kayden, '— (all; Almond have no effect)')):
            self.owner('INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s, %s, now())',
                       [who, self.almond])
            email = self.owner('SELECT email FROM auth_user WHERE id = %s', [who]).fetchone()[0]
            self.assertEqual(self.listed()[email]['localities_text'], text)

    def test_status_and_its_filter(self):
        self.add_user('waiting', active=False, verified=False, link=True)
        self.add_user('blocked', active=False, verified=False)        # unconfirmed, then deactivated by staff
        self.add_user('off', active=False)
        self.add_user('odd', active=False, verified=True, link=True)  # confirmed: a leftover link changes nothing
        waiting, inactive = {'waiting@example.org'}, {f'{n}@example.org' for n in ('blocked', 'off', 'odd', 'pat')}
        self.assertEqual(set(self.listed(status='waiting')), waiting)
        self.assertEqual(set(self.listed(status='inactive')), inactive)
        active = set(self.listed(status='active'))
        self.assertEqual(active | waiting | inactive, set(self.listed()))
        self.assertFalse(active & (waiting | inactive))
        shown = {email: row['status_badge'] for email, row in self.listed().items()}
        self.assertEqual({e for e, s in shown.items() if s == 'Waiting for email confirmation'}, waiting)
        self.assertEqual({e for e, s in shown.items() if s == 'Inactive'}, inactive)

    def test_the_role_column_and_filter_use_the_highest_role(self):
        self.owner('INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)', [self.sam, self.groups['Analyst']])
        self.assertEqual(self.listed()['sam@example.org']['role_text'], 'Steward')
        self.assertEqual(self.scalar('sam', 'SELECT app_role()'), 'steward')
        for role in ('analyst', 'steward', 'admin'):
            with self.subTest(role=role):
                self.assertEqual({r['role_text'].lower() for r in self.listed(role=role).values()}, {role})
        self.assertNotIn('sam@example.org', self.listed(role='analyst'))

    def test_search_by_email_or_name(self):
        self.add_user('morgan', full_name='Robin Example')
        self.assertEqual(set(self.listed(q='robin')), {'morgan@example.org'})
        self.assertEqual(set(self.listed(q='jordan@')), {'jordan@example.org'})

    def test_names_are_escaped(self):
        self.add_user('morgan', full_name='<script>x()</script>')
        for path in (URL, f'{URL}{User.objects.using(DB).get(email="morgan@example.org").pk}/change/'):
            html = self.get('kayden', path).content.decode()
            self.assertNotIn('<script>x()', html)
            self.assertIn('&lt;script&gt;x()', html)

    def test_more_users_do_not_mean_more_queries(self):
        def queries():
            client = self.client_for('kayden')
            with CaptureQueriesContext(connections[DB]) as captured:
                self.assertEqual(client.get(URL).status_code, 200)
            return len(captured)

        before = queries()
        for n in range(8):
            uid = self.add_user(f'person{n}', group='Steward')
            self.owner('INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s, %s, now())',
                       [uid, self.almond])
        self.assertEqual(queries(), before)
