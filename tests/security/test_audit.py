import json

from django.db import connections

from .base import DB, SecurityTestCase


class AuditTests(SecurityTestCase):
    def rows(self, table, action=None):
        cur = connections[DB].cursor()
        cur.execute("RESET ROLE")
        cur.execute("SELECT action, user_id, old_row, new_row, row_pk, db_role FROM audit.audit_log "
                    "WHERE table_name = %s AND (%s::text IS NULL OR action = %s) ORDER BY id", [table, action, action])
        return [(a, u, json.loads(o) if isinstance(o, str) else o, json.loads(n) if isinstance(n, str) else n, pk, r)
                for a, u, o, n, pk, r in cur.fetchall()]

    def test_insert_is_audited_with_acting_user(self):
        self.q('sam', "INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, status, reject_reason) "
                      "VALUES (%s,%s,now(),7.5,%s,%s,'provisional','')", [self.alfred_site, self.param, self.source, self.sam])
        action, uid, old, new, _, role = self.rows('core_observation', 'INSERT')[-1]
        self.assertEqual((action, uid, old), ('INSERT', self.sam, None))
        self.assertEqual(float(new['value']), 7.5)
        self.assertEqual(role, 'envdb_web')

    def test_correction_records_old_and_new_value(self):
        self.q('sam', "UPDATE core_observation SET value = 9, correction_reason = 'Field sheet shows 9' WHERE id = %s", [self.obs['alfred_V']])
        action, uid, old, new, pk, _ = self.rows('core_observation', 'UPDATE')[-1]
        self.assertEqual((action, uid, pk), ('UPDATE', self.sam, str(self.obs['alfred_V'])))
        self.assertEqual((float(old['value']), float(new['value'])), (5.0, 9.0))

    def test_status_change_is_audited(self):
        self.q('sam', "UPDATE core_observation SET status = 'rejected', reject_reason = 'spike' WHERE id = %s", [self.obs['alfred_P']])
        _, _, old, new, _, _ = self.rows('core_observation', 'UPDATE')[-1]
        self.assertEqual((old['status'], new['status'], new['reject_reason']), ('provisional', 'rejected', 'spike'))

    def test_delete_is_audited(self):
        self.q('kayden', 'DELETE FROM core_observation WHERE id = %s', [self.obs['alfred_P']], role='envdb_migrator')
        self.assertEqual(self.rows('core_observation', 'DELETE')[-1][2]['id'], self.obs['alfred_P'])

    def test_no_op_update_writes_no_row(self):
        before = len(self.rows('core_observation', 'UPDATE'))
        self.q('sam', "UPDATE core_observation SET value = value WHERE id = %s", [self.obs['alfred_P']])
        self.assertEqual(len(self.rows('core_observation', 'UPDATE')), before)

    def test_reference_and_user_tables_are_audited(self):
        self.q('kayden', "UPDATE core_parameter SET plausible_max = 30 WHERE id = %s", [self.param])
        self.assertEqual(len(self.rows('core_parameter', 'UPDATE')), 1)
        self.q('kayden', "INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s,%s)", [self.jordan, self.groups['Steward']])
        self.assertEqual(self.rows('auth_user_groups', 'INSERT')[-1][1], self.kayden)

    def test_password_never_copied_and_last_login_only_changes_skipped(self):
        """Trap 8."""
        before = len(self.rows('auth_user', 'UPDATE'))
        self.q(None, "UPDATE auth_user SET last_login = now() WHERE id = %s", [self.jordan])
        self.assertEqual(len(self.rows('auth_user', 'UPDATE')), before)
        self.q('kayden', "UPDATE auth_user SET first_name = 'J', password = 'pbkdf2$secret' WHERE id = %s", [self.jordan])
        _, _, old, new, _, _ = self.rows('auth_user', 'UPDATE')[-1]
        for snap in (old, new):
            self.assertNotIn('password', snap)
            self.assertNotIn('last_login', snap)
        self.assertNotIn('pbkdf2$secret', json.dumps(self.rows('auth_user')[-1][2:4], default=str))
        self.assertEqual(new['first_name'], 'J')

    def test_only_admins_read_the_log(self):
        self.q('sam', "UPDATE core_observation SET value = 9, correction_reason = 'Field sheet shows 9' WHERE id = %s", [self.obs['alfred_P']])
        self.assertGreater(self.scalar('kayden', 'SELECT count(*) FROM audit.audit_log'), 0)
        for who in ('sam', 'casey', 'jordan', 'public', 'pat'):
            self.assertEqual(self.scalar(who, 'SELECT count(*) FROM audit.audit_log'), 0, who)

    def test_web_cannot_write_the_log_directly(self):
        for who in ('kayden', 'sam', 'public'):
            with self.subTest(user=who), self.assertDbError('42501'):
                self.q(who, "INSERT INTO audit.audit_log (user_id, db_role, table_name, row_pk, action) VALUES (%s,'x','t','1','INSERT')", [None])

    def test_nobody_updates_deletes_or_truncates_audit_rows(self):
        self.q('sam', "UPDATE core_observation SET value = 9, correction_reason = 'Field sheet shows 9' WHERE id = %s", [self.obs['alfred_P']])
        for role in ('envdb_web', 'envdb_owner', 'envdb_migrator', 'envdb_import', 'envdb_readonly', 'envdb_backup'):
            for sql in ("UPDATE audit.audit_log SET table_name = 'x'", "DELETE FROM audit.audit_log", "TRUNCATE audit.audit_log"):
                with self.subTest(role=role, sql=sql), self.assertDbError('42501', 'permission denied'):
                    self.q('kayden', sql, role=role)

    def test_triggers_block_modification_even_where_privileges_exist(self):
        """Trap 7: row triggers do not fire on TRUNCATE, so there must be a statement trigger too."""
        cur = connections[DB].cursor()
        self.q('sam', "UPDATE core_observation SET value = 9, correction_reason = 'Field sheet shows 9' WHERE id = %s", [self.obs['alfred_P']])
        cur.execute("RESET ROLE")
        cur.execute("GRANT UPDATE, DELETE, TRUNCATE ON audit.audit_log TO envdb_owner")  # rolled back with the test
        cur.execute("SET LOCAL ROLE envdb_owner")
        # TRUNCATE ignores RLS, so the statement trigger is what stops the owner. Row statements find no
        # row the owner may see (no policy, D41), so they change nothing.
        with self.assertDbError('23001', 'append-only'):
            cur.execute("TRUNCATE audit.audit_log")
        for sql in ("UPDATE audit.audit_log SET table_name = 'x'", "DELETE FROM audit.audit_log"):
            cur.execute(sql)
            self.assertEqual(cur.rowcount, 0, sql)
        cur.execute("RESET ROLE")
        for sql in ("UPDATE audit.audit_log SET table_name = 'x'", "DELETE FROM audit.audit_log", "TRUNCATE audit.audit_log"):
            with self.subTest(superuser=sql), self.assertDbError('23001', 'append-only'):
                cur.execute(sql)

    def test_owner_cannot_read_or_insert_the_log(self):
        with self.assertDbError('42501', 'permission denied'):
            self.q('kayden', 'SELECT count(*) FROM audit.audit_log', role='envdb_owner')
        with self.assertDbError('42501', 'permission denied'):
            self.q('kayden', "INSERT INTO audit.audit_log (db_role, table_name, row_pk, action) VALUES ('x','t','1','INSERT')", role='envdb_owner')
