"""Accounts step 2 (migration 0026, A-2): core_account and core_accounttoken sit outside RLS like auth_user, so their
grants, constraints and audit are what protect them. Registration runs signed out, so it is tested as Public."""
import hashlib
import json

from django.db import connections

from .base import DB, SecurityTestCase

TABLES = ('core_account', 'core_accounttoken')
PRIVILEGES = ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER')


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class AccountGrantTests(SecurityTestCase):
    def privileges(self, role, table):
        cur = connections[DB].cursor()
        cur.execute('SELECT p FROM unnest(%s::text[]) AS p WHERE has_table_privilege(%s, %s, p)',
                    [list(PRIVILEGES), role, table])
        return {r[0] for r in cur.fetchall()}

    def test_web_role_may_read_add_and_change_but_never_delete_an_account(self):
        self.assertEqual(self.privileges('envdb_web', 'core_account'), {'SELECT', 'INSERT', 'UPDATE'})

    def test_web_role_may_also_delete_a_used_link(self):
        self.assertEqual(self.privileges('envdb_web', 'core_accounttoken'), {'SELECT', 'INSERT', 'UPDATE', 'DELETE'})

    def test_import_and_readonly_roles_get_nothing(self):
        for role in ('envdb_import', 'envdb_readonly'):
            for table in TABLES:
                with self.subTest(role=role, table=table):
                    self.assertEqual(self.privileges(role, table), set())

    def test_backup_can_read_both(self):
        for table in TABLES:
            with self.subTest(table=table):
                self.assertEqual(self.privileges('envdb_backup', table), {'SELECT'})

    def test_the_owner_did_not_keep_execute_on_the_audit_function(self):
        # 0026 grants it for one CREATE TRIGGER and must take it back.
        cur = connections[DB].cursor()
        cur.execute("SELECT has_function_privilege('envdb_owner', 'audit.log_change()', 'EXECUTE'), "
                    "pg_get_userbyid(proowner) FROM pg_proc WHERE oid = 'audit.log_change()'::regprocedure")
        self.assertEqual(cur.fetchone(), (False, 'envdb_definer'))


class RegistrationPathTests(SecurityTestCase):
    """What registration and the verification link do, signed out (app.user_id empty = Public)."""

    def register(self, email='river@example.org'):
        uid = self.q(None, "INSERT INTO auth_user (password, is_superuser, username, first_name, last_name, email, "
                           "is_staff, is_active, date_joined) VALUES ('!', false, %s, '', '', %s, false, false, now()) "
                           "RETURNING id", [email, email])[0][0]
        self.q(None, "INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, 'River Song', '')", [uid])
        self.q(None, "INSERT INTO core_accounttoken (user_id, purpose, token_hash, new_email, sent_at) "
                     "VALUES (%s, 'verify', %s, '', now())", [uid, sha('first link')])
        return uid

    def test_public_can_create_an_account_with_its_verification_link(self):
        uid = self.register()
        self.assertEqual(self.q(None, 'SELECT full_name FROM core_account WHERE user_id = %s', [uid]), [('River Song',)])
        self.assertEqual(self.q(None, 'SELECT purpose FROM core_accounttoken WHERE user_id = %s', [uid]), [('verify',)])

    def test_a_new_link_replaces_the_old_one_and_a_used_link_is_deleted(self):
        uid = self.register()
        self.assertEqual(self.q(None, 'UPDATE core_accounttoken SET token_hash = %s, sent_at = now() WHERE user_id = %s',
                                [sha('second link'), uid]), 1)
        self.assertEqual(self.q(None, 'SELECT count(*) FROM core_accounttoken WHERE token_hash = %s', [sha('first link')]),
                         [(0,)])
        self.assertEqual(self.q(None, 'DELETE FROM core_accounttoken WHERE user_id = %s', [uid]), 1)

    def test_verifying_records_the_time(self):
        uid = self.register()
        self.assertEqual(self.q(None, 'UPDATE core_account SET email_verified_at = now() WHERE user_id = %s', [uid]), 1)

    def test_nobody_on_the_web_can_delete_an_account(self):
        uid = self.register()
        for who in (None, 'kayden'):
            with self.subTest(who=who), self.assertDbError('42501', 'permission denied for table core_account'):
                self.q(who, 'DELETE FROM core_account WHERE user_id = %s', [uid])


class AccountConstraintTests(SecurityTestCase):
    def account(self, uid, name='Jordan Reyes'):
        return self.q(None, "INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, %s, '')", [uid, name])

    def token(self, uid, purpose='verify', token_hash=None, new_email=''):
        return self.q(None, 'INSERT INTO core_accounttoken (user_id, purpose, token_hash, new_email, sent_at) '
                            'VALUES (%s, %s, %s, %s, now())', [uid, purpose, token_hash or sha(f'{uid}{purpose}'), new_email])

    def test_full_name_is_required(self):
        with self.assertDbError('23514', 'account_full_name_present'):
            self.account(self.jordan, '')

    def test_one_account_per_user(self):
        self.account(self.jordan)
        with self.assertDbError('23505', 'core_account_user_id_key'):
            self.account(self.jordan)

    def test_one_link_per_user_and_purpose_but_both_purposes_may_coexist(self):
        self.token(self.jordan)
        self.token(self.jordan, 'email_change', new_email='jordan.new@example.org')
        with self.assertDbError('23505', 'accounttoken_one_per_purpose'):
            self.token(self.jordan, token_hash=sha('another'))

    def test_a_hash_is_never_shared(self):
        self.token(self.jordan, token_hash=sha('same'))
        with self.assertDbError('23505', 'token_hash'):
            self.token(self.sam, token_hash=sha('same'))

    def test_only_an_email_change_carries_a_new_address(self):
        with self.assertDbError('23514', 'accounttoken_new_email_only_for_email_change'):
            self.token(self.jordan, 'verify', new_email='jordan.new@example.org')
        with self.assertDbError('23514', 'accounttoken_new_email_only_for_email_change'):
            self.token(self.jordan, 'email_change')

    def test_unknown_purpose_is_refused(self):
        with self.assertDbError('23514'):
            self.token(self.jordan, 'password_reset')

    def test_the_stored_value_must_be_a_sha256_hex_digest(self):
        for bad in ('raw-token-value', sha('x').upper(), sha('x')[:63]):
            with self.subTest(bad=bad), self.assertDbError('23514', 'accounttoken_hash_is_sha256_hex'):
                self.token(self.jordan, token_hash=bad)


class AccountAuditTests(SecurityTestCase):
    def audit_rows(self, table):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute('SELECT action, user_id, db_role, new_row::text FROM audit.audit_log WHERE table_name = %s ORDER BY id',
                    [table])
        return [(action, uid, role, json.loads(new)) for action, uid, role, new in cur.fetchall()]

    def test_account_changes_are_audited_with_who_made_them(self):
        self.q(None, "INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, 'Jordan Reyes', '')",
               [self.jordan])
        self.q('jordan', "UPDATE core_account SET organization = 'Alfred State' WHERE user_id = %s", [self.jordan])
        rows = self.audit_rows('core_account')
        self.assertEqual([(r[0], r[1], r[2]) for r in rows],
                         [('INSERT', None, 'envdb_web'), ('UPDATE', self.jordan, 'envdb_web')])  # registration is Public
        self.assertEqual(rows[1][3]['organization'], 'Alfred State')

    def test_links_are_never_audited(self):
        self.q(None, "INSERT INTO core_accounttoken (user_id, purpose, token_hash, new_email, sent_at) "
                     "VALUES (%s, 'verify', %s, '', now())", [self.jordan, sha('link')])
        self.q(None, 'UPDATE core_accounttoken SET token_hash = %s WHERE user_id = %s', [sha('newer'), self.jordan])
        self.q(None, 'DELETE FROM core_accounttoken WHERE user_id = %s', [self.jordan])
        self.assertEqual(self.audit_rows('core_accounttoken'), [])
