from .base import SecurityTestCase

INS = "INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s,%s)"


class AuthUserGroupsTests(SecurityTestCase):
    """D39 / US-19."""

    def new_user(self, name='newbie'):
        return self.scalar('kayden', "INSERT INTO auth_user (password, is_superuser, username, first_name, last_name, email, is_staff, is_active, date_joined) "
                                     "VALUES ('!', false, %s, '', '', %s, false, true, now()) RETURNING id", [name, name + '@example.org'])

    def test_self_registration_as_analyst_works_without_identity(self):
        uid = self.new_user()
        self.assertEqual(self.q(None, INS, [uid, self.groups['Analyst']]), 1)

    def test_nobody_can_self_grant_steward_or_admin(self):
        uid = self.new_user()
        for who, target in [(None, uid), ('jordan', self.jordan), ('sam', self.sam), ('casey', self.casey), ('pat', self.pat)]:
            for group in ('Steward', 'Admin'):
                with self.subTest(user=who, group=group), self.assertDbError('42501', 'row-level security'):
                    self.q(who, INS, [target, self.groups[group]])

    def test_admin_grants_and_removes_roles(self):
        self.assertEqual(self.q('kayden', INS, [self.jordan, self.groups['Steward']]), 1)
        self.assertEqual(self.scalar('jordan', 'SELECT app_role()'), 'steward')
        self.assertEqual(self.q('kayden', "DELETE FROM auth_user_groups WHERE user_id = %s AND group_id = %s", [self.jordan, self.groups['Steward']]), 1)
        self.assertEqual(self.scalar('jordan', 'SELECT app_role()'), 'analyst')

    def test_non_admin_cannot_remove_memberships(self):
        self.assertEqual(self.q('sam', "DELETE FROM auth_user_groups WHERE user_id = %s", [self.sam]), 0)
        self.assertEqual(self.q('jordan', "DELETE FROM auth_user_groups WHERE user_id = %s", [self.kayden]), 0)

    def test_users_see_only_their_own_memberships_admin_sees_all(self):
        self.assertEqual(self.scalar('jordan', 'SELECT count(*) FROM auth_user_groups'), 1)
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM auth_user_groups'), 5)
        self.assertEqual(self.scalar('public', 'SELECT count(*) FROM auth_user_groups'), 0)

    def test_membership_cannot_be_moved_to_another_user_or_group(self):
        with self.assertDbError('42501', 'permission denied'):  # no UPDATE grant at all: change = delete + insert
            self.q('jordan', "UPDATE auth_user_groups SET group_id = %s WHERE user_id = %s", [self.groups['Admin'], self.jordan])

    def test_last_active_admin_cannot_be_removed(self):
        with self.assertDbError('23001', 'last active Admin'):
            self.q('kayden', "DELETE FROM auth_user_groups WHERE user_id = %s AND group_id = %s", [self.kayden, self.groups['Admin']])

    def test_last_active_admin_cannot_be_deactivated(self):
        with self.assertDbError('23001', 'last active Admin'):
            self.q('kayden', "UPDATE auth_user SET is_active = false WHERE id = %s", [self.kayden])

    def test_last_active_admin_cannot_be_deleted(self):
        with self.assertDbError('42501', 'permission denied'):  # the web role cannot delete users at all
            self.q('kayden', "DELETE FROM auth_user WHERE id = %s", [self.kayden])
        with self.assertDbError('23001', 'last active Admin'):  # and the trigger holds for roles that can
            self.q('kayden', "DELETE FROM auth_user WHERE id = %s", [self.kayden], role='envdb_migrator')

    def test_inactive_admin_does_not_count_as_an_active_admin(self):
        # Pat is an inactive Admin-group member, so Kayden is still the only active Admin.
        with self.assertDbError('23001', 'last active Admin'):
            self.q('kayden', "DELETE FROM auth_user_groups WHERE user_id = %s AND group_id = %s", [self.kayden, self.groups['Admin']])

    def test_second_admin_makes_removal_possible(self):
        self.q('kayden', INS, [self.jordan, self.groups['Admin']])
        self.assertEqual(self.q('kayden', "UPDATE auth_user SET is_active = false WHERE id = %s", [self.kayden]), 1)

    def test_removing_an_admin_waits_for_any_other_removal(self):
        """0031: without this lock, two Admins demoting each other at once each still count the other, and nobody is
        left. It can't be shown on one connection; docs/session-11-staff-users.md records the two-connection check."""
        def locks():
            return self.scalar('kayden', "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()")

        self.q('kayden', INS, [self.jordan, self.groups['Admin']])
        self.q('kayden', 'DELETE FROM auth_user_groups WHERE user_id = %s', [self.sam])  # not an Admin: no need to wait
        self.assertEqual(locks(), 0)
        self.q('kayden', 'UPDATE auth_user SET is_active = false WHERE id = %s', [self.jordan])
        self.assertEqual(locks(), 1)

    def test_deactivated_user_loses_all_access_immediately(self):
        self.q('kayden', INS, [self.jordan, self.groups['Admin']])
        self.q('kayden', "UPDATE auth_user SET is_active = false WHERE id = %s", [self.kayden])
        self.assertEqual(self.scalar('kayden', 'SELECT app_role()'), 'public')
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_observation'), 2)
