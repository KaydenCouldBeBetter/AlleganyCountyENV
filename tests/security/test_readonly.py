"""envdb_readonly (psql, QGIS, hand checks) sees exactly what Public sees, and nothing about people (D50)."""
from .base import SecurityTestCase


class ReadonlyRoleTests(SecurityTestCase):
    def test_validated_only_whatever_identity_it_claims(self):
        """Its policy does not use app_role(): any session can set app.user_id, so claiming an Admin changes nothing."""
        for who in ('public', 'jordan', 'casey', 'kayden'):
            with self.subTest(claims=who):
                cur = self.act_as(who, 'envdb_readonly')
                cur.execute("SELECT set_config('app.include_provisional', 'on', true)")
                cur.execute('SELECT status, count(*) FROM core_observation GROUP BY status')
                self.assertEqual(cur.fetchall(), [('validated', 2)])

    def test_reads_places_and_reference_data(self):
        for table in ('core_locality', 'core_site', 'core_parameter', 'core_sitetype', 'core_datasource'):
            with self.subTest(table=table):
                self.assertGreater(self.scalar(None, f'SELECT count(*) FROM {table}', role='envdb_readonly'), 0)

    def test_cannot_read_people_or_logs(self):
        for table in ('auth_user', 'auth_user_groups', 'core_account', 'core_accounttoken', 'core_stewardassignment',
                      'core_savedcomparison', 'core_watch', 'core_notification', 'core_exportlog', 'core_importrun',
                      'core_backuplog', 'audit.audit_log', 'otp_totp_totpdevice', 'otp_static_staticdevice',
                      'otp_static_statictoken'):
            with self.subTest(table=table), self.assertDbError('42501', 'permission denied'):
                self.q(None, f'SELECT count(*) FROM {table}', role='envdb_readonly')

    def test_cannot_write(self):
        for sql in ("INSERT INTO core_unit (name, symbol) VALUES ('x', 'x')",
                    'UPDATE core_observation SET value = value',
                    'UPDATE core_site SET name = name'):
            with self.subTest(sql=sql), self.assertDbError('42501', 'permission denied'):
                self.q(None, sql, role='envdb_readonly')
