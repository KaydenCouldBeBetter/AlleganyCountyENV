from .base import SecurityTestCase


class OwnerOnlyTests(SecurityTestCase):
    """D26 / matrix row 7: owner only, Admins included."""

    def setUp(self):
        self.k_cmp = self.scalar('kayden', "INSERT INTO core_savedcomparison (user_id, name, measure, basis, created_at) "
                                           "VALUES (%s,'K plan','oil_gas_wells','raw',now()) RETURNING id", [self.kayden])
        self.j_cmp = self.scalar('jordan', "INSERT INTO core_savedcomparison (user_id, name, measure, basis, created_at) "
                                           "VALUES (%s,'J plan','oil_gas_wells','raw',now()) RETURNING id", [self.jordan])
        self.q('jordan', "INSERT INTO core_savedcomparisonlocality (saved_comparison_id, locality_id) VALUES (%s,%s)", [self.j_cmp, self.alfred])
        self.q('jordan', "INSERT INTO core_watch (user_id, site_id, created_at) VALUES (%s,%s,now())", [self.jordan, self.alfred_site])
        self.q('kayden', "INSERT INTO core_watch (user_id, locality_id, created_at) VALUES (%s,%s,now())", [self.kayden, self.alfred])

    def test_each_user_sees_only_their_own(self):
        for table in ('core_savedcomparison', 'core_watch'):
            self.assertEqual(self.scalar('jordan', f'SELECT count(*) FROM {table}'), 1, table)
            self.assertEqual(self.scalar('kayden', f'SELECT count(*) FROM {table}'), 1, table)
        self.assertEqual(self.scalar('jordan', 'SELECT user_id FROM core_savedcomparison'), self.jordan)
        self.assertEqual(self.scalar('kayden', 'SELECT user_id FROM core_savedcomparison'), self.kayden)

    def test_admin_does_not_see_other_users_rows(self):
        self.assertEqual(self.q('kayden', 'SELECT 1 FROM core_savedcomparison WHERE id = %s', [self.j_cmp]), [])
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_savedcomparisonlocality'), 0)

    def test_junction_follows_parent(self):
        self.assertEqual(self.scalar('jordan', 'SELECT count(*) FROM core_savedcomparisonlocality'), 1)
        with self.assertDbError('42501', 'row-level security'):
            self.q('kayden', "INSERT INTO core_savedcomparisonlocality (saved_comparison_id, locality_id) VALUES (%s,%s)", [self.j_cmp, self.almond])

    def test_cannot_create_rows_for_someone_else(self):
        with self.assertDbError('42501', 'row-level security'):
            self.q('jordan', "INSERT INTO core_savedcomparison (user_id, name, measure, basis, created_at) "
                             "VALUES (%s,'x','m','raw',now())", [self.kayden])

    def test_cannot_update_or_delete_someone_elses(self):
        self.assertEqual(self.q('kayden', "UPDATE core_savedcomparison SET name = 'x' WHERE id = %s", [self.j_cmp]), 0)
        self.assertEqual(self.q('kayden', "DELETE FROM core_savedcomparison WHERE id = %s", [self.j_cmp]), 0)
        self.assertEqual(self.q('jordan', "DELETE FROM core_savedcomparisonlocality WHERE saved_comparison_id = %s", [self.j_cmp]), 1)
        self.assertEqual(self.q('jordan', "DELETE FROM core_savedcomparison WHERE id = %s", [self.j_cmp]), 1)

    def test_public_and_inactive_user_see_and_write_nothing(self):
        for who in ('public', 'pat'):
            self.assertEqual(self.scalar(who, 'SELECT count(*) FROM core_savedcomparison'), 0, who)
            with self.assertDbError('42501'):
                self.q(who, "INSERT INTO core_watch (user_id, locality_id, created_at) VALUES (%s,%s,now())", [self.pat, self.alfred])

    def test_notifications_owner_only_and_not_insertable_by_web(self):
        self.q('kayden', "INSERT INTO core_notification (user_id, observation_id, created_at) VALUES (%s,%s,now())",
               [self.jordan, self.obs['alfred_V']], role='envdb_migrator')
        self.assertEqual(self.scalar('jordan', 'SELECT count(*) FROM core_notification'), 1)
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_notification'), 0)
        with self.assertDbError('42501'):  # created only by the notify_exceedance trigger (later session)
            self.q('jordan', "INSERT INTO core_notification (user_id, observation_id, created_at) VALUES (%s,%s,now())",
                   [self.jordan, self.obs['almond_V']])
        self.assertEqual(self.q('jordan', "UPDATE core_notification SET read_at = now()"), 1)

    def test_export_log_owner_and_admin_read(self):
        ins = ("INSERT INTO core_exportlog (user_id, role, exported_at, tool, filters, row_count, file_sha256) "
               "VALUES (%s,%s,now(),'trends','{}',1,'abc')")
        self.q('jordan', ins, [self.jordan, 'analyst'])
        self.q('sam', ins, [self.sam, 'steward'])
        self.assertEqual(self.scalar('jordan', 'SELECT count(*) FROM core_exportlog'), 1)
        self.assertEqual(self.scalar('casey', 'SELECT count(*) FROM core_exportlog'), 0)
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_exportlog'), 2)
        with self.assertDbError('42501'):
            self.q('jordan', ins, [self.sam, 'analyst'])
        with self.assertDbError('42501'):
            self.q('public', ins, [self.jordan, 'analyst'])


class OtherTableTests(SecurityTestCase):
    def test_steward_assignment_read(self):
        self.assertEqual(self.scalar('sam', 'SELECT count(*) FROM core_stewardassignment'), 1)
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_stewardassignment'), 2)
        for who in ('jordan', 'public', 'pat'):
            self.assertEqual(self.scalar(who, 'SELECT count(*) FROM core_stewardassignment'), 0, who)

    def test_steward_assignment_admin_write_only(self):
        ins = "INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s,%s,now())"
        self.assertEqual(self.q('kayden', ins, [self.sam, self.almond]), 1)
        with self.assertDbError('42501'):
            self.q('sam', ins, [self.sam, self.wellsville])
        self.assertEqual(self.q('sam', "DELETE FROM core_stewardassignment", []), 0)

    def test_steward_cannot_widen_own_scope_by_updating_assignment(self):
        self.assertEqual(self.q('sam', "UPDATE core_stewardassignment SET locality_id = %s", [self.county]), 0)

    def test_import_run_and_backup_log(self):
        ins = "INSERT INTO core_importrun (data_source_id, run_by_id, started_at, status, rows_added, rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s,%s,now(),'running',0,0,0,0,'','')"
        self.assertEqual(self.q(None, ins, [self.source, self.sam], role='envdb_import'), 1)
        # The web app only reads runs (0034), even for an Admin: the import worker and commands write them.
        for who in ('kayden', 'casey', 'sam', 'jordan', 'public'):
            with self.subTest(who=who), self.assertDbError('42501', 'permission denied'):
                self.q(who, ins, [self.source, self.users[who]])
            with self.subTest(who=who), self.assertDbError('42501', 'permission denied'):
                self.q(who, "UPDATE core_importrun SET status = 'succeeded', finished_at = now()")
        self.assertEqual(self.scalar('sam', 'SELECT count(*) FROM core_importrun'), 1)
        self.assertEqual(self.scalar('casey', 'SELECT count(*) FROM core_importrun'), 0)
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_importrun'), 1)
        blog = "INSERT INTO core_backuplog (kind, started_at, status, file_name, sha256, error_message) VALUES ('manual', now(), 'running', '', '', '')"
        self.assertEqual(self.q('kayden', blog), 1)
        for who in ('sam', 'jordan', 'public'):
            with self.assertDbError('42501'):
                self.q(who, blog)
            self.assertEqual(self.scalar(who, 'SELECT count(*) FROM core_backuplog'), 0)
