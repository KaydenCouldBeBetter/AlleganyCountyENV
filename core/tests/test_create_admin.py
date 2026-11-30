"""create_admin (A-8): the first Admin, written through the migrator in one transaction. Passwords are fed through a
patched getpass; the rows are read back as envdb_migrator, whose policy sees every membership."""
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connections
from django.test import TestCase

from core.models import Account

User = get_user_model()
GOOD = 'Qz7!Lm2#Vp9$'
GETPASS = 'core.management.commands.create_admin.getpass'


class CreateAdminTests(TestCase):
    databases = {'migrator', 'default'}

    def setUp(self):
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')  # as envdb_migrator, like the command
        self.out, self.err, self.asked = StringIO(), StringIO(), None

    def run_command(self, passwords=(GOOD, GOOD), **options):
        options.setdefault('email', ' River@Example.org ')
        options.setdefault('full_name', 'River   Song')
        with mock.patch(GETPASS, side_effect=list(passwords)) as asked:
            self.asked = asked
            call_command('create_admin', stdout=self.out, stderr=self.err, **options)

    def users(self, email='river@example.org'):
        return User.objects.using('migrator').filter(email__iexact=email)

    def add_user(self, email, group, active=True):
        user = User(username=email, email=email, is_active=active)
        user.set_unusable_password()
        user.save(using='migrator')
        user.groups.add(Group.objects.using('migrator').get(name=group))
        return user

    # --- the normal path ---------------------------------------------------------------------------------------
    def test_creates_an_active_verified_admin_and_nothing_more(self):
        self.run_command()
        user = self.users().get()
        self.assertEqual((user.username, user.email), ('river@example.org', 'river@example.org'))
        self.assertEqual((user.is_active, user.is_staff, user.is_superuser), (True, False, False))
        self.assertEqual(list(user.groups.values_list('name', flat=True)), ['Admin'])
        self.assertEqual(identify_hasher(user.password).algorithm, 'argon2')
        self.assertTrue(user.check_password(GOOD))
        account = Account.objects.using('migrator').get(user=user)
        self.assertEqual(account.full_name, 'River Song')  # spaces collapsed
        self.assertIsNotNone(account.email_verified_at)
        self.assertIn('Created Admin river@example.org (River Song).', self.out.getvalue())

    def test_the_password_is_never_printed(self):
        self.run_command()
        self.assertNotIn(GOOD, self.out.getvalue() + self.err.getvalue())

    def test_asks_for_email_and_name_when_not_given(self):
        with mock.patch('builtins.input', side_effect=['river@example.org', 'River Song']) as typed, \
                mock.patch(GETPASS, side_effect=[GOOD, GOOD]):
            call_command('create_admin', stdout=self.out, stderr=self.err)
        self.assertEqual(typed.call_count, 2)
        self.assertEqual(self.users().count(), 1)

    # --- refusals: nothing written, no password asked ----------------------------------------------------------
    def test_refuses_while_an_active_admin_exists(self):
        self.run_command()
        with self.assertRaisesMessage(CommandError, 'An active Admin already exists'):
            self.run_command(email='second@example.org')
        self.assertEqual(self.asked.call_count, 0)
        self.assertFalse(self.users('second@example.org').exists())

    def test_an_inactive_admin_does_not_count(self):
        self.add_user('former@example.org', 'Admin', active=False)
        self.run_command()
        self.assertEqual(self.users().count(), 1)

    def test_refuses_an_email_already_in_use_whatever_its_case(self):
        self.add_user('river@example.org', 'Analyst')
        with self.assertRaisesMessage(CommandError, 'An account with the email river@example.org already exists'):
            self.run_command(email='RIVER@example.org')
        self.assertEqual(self.asked.call_count, 0)
        self.assertEqual(self.users().get().groups.get().name, 'Analyst')  # untouched

    def test_refuses_a_bad_email_or_an_empty_name(self):
        with self.assertRaisesMessage(CommandError, 'is not a valid email address'):
            self.run_command(email='not-an-email')
        with self.assertRaisesMessage(CommandError, 'A full name is required'):
            self.run_command(full_name='   ')
        self.assertEqual(self.asked.call_count, 0)
        self.assertFalse(self.users().exists())

    def test_unknown_database_alias(self):
        with self.assertRaisesMessage(CommandError, "Unknown database alias 'nope'"):
            self.run_command(database='nope')

    # --- the password ------------------------------------------------------------------------------------------
    def test_a_short_password_is_explained_and_asked_again(self):
        self.run_command(passwords=[GOOD[:11], GOOD[:11], GOOD, GOOD])
        self.assertIn('too short', self.err.getvalue())
        self.assertEqual(self.asked.call_count, 4)
        self.assertTrue(self.users().get().check_password(GOOD))

    def test_mismatched_passwords_are_asked_again(self):
        self.run_command(passwords=[GOOD, 'Qz7!Lm2#Vp9%', GOOD, GOOD])
        self.assertIn('The passwords do not match.', self.err.getvalue())
        self.assertEqual(self.users().count(), 1)

    def test_a_password_like_the_email_is_refused(self):
        self.run_command(passwords=['river@example.org'] * 2 + [GOOD] * 2)
        self.assertIn('too similar', self.err.getvalue())

    def test_a_password_like_the_full_name_is_refused(self):
        # The name lives in core_account, not auth_user, so Django alone would not compare against it (review 4).
        self.run_command(passwords=['RiverSong1234'] * 2 + [GOOD] * 2)
        self.assertIn('This password is too similar to your name or email.', self.err.getvalue())
        self.assertEqual(self.asked.call_count, 4)

    def test_an_email_longer_than_the_username_column_is_refused_plainly(self):
        email = 'a' * 139 + '@example.org'  # 151 characters: a valid email, too long for auth_user.username
        with self.assertRaisesMessage(CommandError, 'That email is too long (150 characters at most).'):
            self.run_command(email=email)
        self.assertEqual(self.asked.call_count, 0)

    def test_three_bad_tries_create_nothing(self):
        with self.assertRaisesMessage(CommandError, 'No acceptable password after 3 tries; nothing was created.'):
            self.run_command(passwords=['short'] * 6)
        self.assertFalse(self.users().exists())

    # --- the database decides --------------------------------------------------------------------------------
    def test_the_web_role_cannot_create_an_admin_and_leaves_nothing_behind(self):
        # As envdb_web (signed out = Public), RLS refuses the Admin membership (join_analyst_or_admin). The user and
        # account rows written before it roll back with it: it is one transaction.
        with self.assertRaises(DatabaseError) as cm:
            self.run_command(database='default')
        self.assertEqual(getattr(cm.exception.__cause__, 'sqlstate', None), '42501')
        self.assertFalse(self.users().exists())
        self.assertFalse(Account.objects.using('migrator').filter(full_name='River Song').exists())
