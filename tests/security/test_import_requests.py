"""0034 import requests (S-09, US-13; docs/session-11-staff-imports.md): who may ask for an import, what the web app and
the worker may write, and that the web app no longer writes import runs."""
from core.models import ImportRequest

from .base import SecurityTestCase

ASK = 'INSERT INTO core_importrequest (importer, locality_id, requested_by_id) VALUES (%s, %s, %s)'
STAFF = ('kayden', 'casey')  # an Admin, and the county's Steward


class RequestCase(SecurityTestCase):
    def ask(self, who='casey', importer='usgs', county=None, by=None):
        return self.q(who, ASK, [importer, county or self.county, by or self.users[who]])

    def one(self, sql, params=()):
        return self.q(None, sql, params, role='envdb_migrator')[0]

    def latest(self):
        return self.one('SELECT max(id) FROM core_importrequest')[0]

    def import_run(self):
        return self.q(None, "INSERT INTO core_importrun (data_source_id, started_at, status, rows_added, rows_updated, "
                            "rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s, now(), 'running', 0, 0, 0, "
                            "0, '', '') RETURNING id", [self.source], role='envdb_import')[0][0]

    def work(self, change, params=()):
        """A change made by the worker."""
        return self.q(None, f'UPDATE core_importrequest SET {change}', params, role='envdb_import')


class AskTests(RequestCase):
    def test_an_admin_and_the_countys_steward_may_ask(self):
        for n, who in enumerate(STAFF):
            with self.subTest(who=who):
                self.assertEqual(self.ask(who, ImportRequest.IMPORTERS[n][0]), 1)
                self.assertEqual(self.one('SELECT status, requested_by_id, requested_at BETWEEN now() AND clock_timestamp(), '
                                          'started_at, finished_at, import_run_id, error_message FROM core_importrequest '
                                          'ORDER BY id DESC LIMIT 1'),
                                 ('waiting', self.users[who], True, None, None, None, ''))

    def test_nobody_else_may(self):
        for who in ('sam', 'jordan', 'pat', 'public'):
            with self.subTest(who=who), self.assertDbError('42501', 'row-level security'):
                self.ask(who, by=self.users[who] or self.sam)

    def test_every_town_is_not_the_county(self):
        for town in (self.almond, self.wellsville):  # sam already has Alfred
            self.q('kayden', 'INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s, %s, now())',
                   [self.sam, town])
        self.assertEqual(len(self.scalar('sam', 'SELECT app_localities()')), 3)
        with self.assertDbError('42501', 'row-level security'):
            self.ask('sam')

    def test_a_former_county_steward_may_not(self):
        """They keep the assignment (U3), but it has no effect."""
        self.q('kayden', 'DELETE FROM auth_user_groups WHERE user_id = %s', [self.casey])
        self.q('kayden', 'INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s, %s)', [self.casey, self.groups['Analyst']])
        with self.assertDbError('42501', 'row-level security'):
            self.ask('casey')

    def test_only_for_a_county(self):
        for who in STAFF:
            for place in (self.alfred, 999999999):
                with self.subTest(who=who, place=place), self.assertDbError('42501', 'row-level security'):
                    self.ask(who, county=place)

    def test_only_as_yourself(self):
        for who, other in (('kayden', 'casey'), ('casey', 'kayden')):
            with self.subTest(who=who), self.assertDbError('42501', 'row-level security'):
                self.ask(who, by=self.users[other])

    def test_only_the_five_importers(self):
        for importer in ('', 'usgs ', 'USGS', 'air'):
            with self.subTest(importer=importer), self.assertDbError('23514', 'import_request_importer_valid'):
                self.ask('kayden', importer)
        for n, (code, _) in enumerate(ImportRequest.IMPORTERS, start=1):
            self.assertEqual(self.ask('kayden', code), 1)
            self.assertEqual(self.one('SELECT count(*) FROM core_importrequest')[0], n)

    def test_the_web_app_can_write_only_three_columns(self):
        """So it can't forge a status, time, run or error, whatever the form does."""
        def columns(privilege):
            return {r[0] for r in self.q(None, "SELECT attname FROM pg_attribute WHERE attrelid = 'core_importrequest'::regclass "
                                               "AND attnum > 0 AND NOT attisdropped AND has_column_privilege('envdb_web', "
                                               'attrelid, attnum, %s)', [privilege])}

        self.assertEqual(columns('INSERT'), {'importer', 'locality_id', 'requested_by_id'})
        self.assertEqual(columns('UPDATE'), set())
        for column, value in (('status', "'succeeded'"), ('requested_at', "'2020-01-01'"), ('started_at', 'now()'),
                              ('finished_at', 'now()'), ('import_run_id', '1'), ('error_message', "'x'")):
            with self.subTest(column=column), self.assertDbError('42501', 'permission denied'):
                self.q('kayden', f'INSERT INTO core_importrequest (importer, locality_id, requested_by_id, {column}) '
                                 f"VALUES ('usgs', %s, %s, {value})", [self.county, self.kayden])

    def test_one_at_a_time_for_each_importer_and_county(self):
        self.ask('casey', 'usgs')
        with self.assertDbError('23505', 'import_request_one_at_a_time'):
            self.ask('kayden', 'usgs')
        self.assertEqual(self.ask('kayden', 'wqp'), 1)
        self.work("status = 'running', started_at = now() WHERE importer = 'usgs'")
        with self.assertDbError('23505', 'import_request_one_at_a_time'):
            self.ask('kayden', 'usgs')
        self.work("status = 'failed', finished_at = now() WHERE importer = 'usgs'")
        self.assertEqual(self.ask('kayden', 'usgs'), 1)


class ReadTests(RequestCase):
    def test_who_sees_which(self):
        self.ask('kayden', 'usgs')
        self.ask('casey', 'wqp')
        for who, count in (('kayden', 2), ('casey', 2), ('sam', 0), ('jordan', 0), ('pat', 0), ('public', 0)):
            with self.subTest(who=who):
                self.assertEqual(self.scalar(who, 'SELECT count(*) FROM core_importrequest'), count)

    def test_a_steward_still_sees_their_own_after_losing_the_county(self):
        self.ask('kayden', 'usgs')
        self.ask('casey', 'wqp')
        self.q('kayden', 'DELETE FROM core_stewardassignment WHERE user_id = %s', [self.casey])
        self.assertEqual(self.q('casey', 'SELECT importer FROM core_importrequest'), [('wqp',)])

    def test_nobody_changes_or_deletes_one_in_the_app(self):
        self.ask('casey')
        for who in ('kayden', 'casey', 'sam', 'jordan', 'public'):
            for sql in ("UPDATE core_importrequest SET status = 'failed'", "UPDATE core_importrequest SET importer = 'wqp'",
                        'DELETE FROM core_importrequest'):
                with self.subTest(who=who, sql=sql), self.assertDbError('42501', 'permission denied'):
                    self.q(who, sql)

    def test_readonly_sees_nothing_and_the_definer_gets_nothing(self):
        for role in ('envdb_readonly', 'envdb_definer'):
            with self.subTest(role=role), self.assertDbError('42501', 'permission denied'):
                self.q(None, 'SELECT count(*) FROM core_importrequest', role=role)


class WorkerTests(RequestCase):
    def setUp(self):
        super().setUp()
        self.ask('casey')

    def test_it_reads_and_records_every_step(self):
        self.assertEqual(self.q(None, 'SELECT importer, status FROM core_importrequest', role='envdb_import'),
                         [('usgs', 'waiting')])
        self.assertEqual(self.work("status = 'running', started_at = now()"), 1)
        self.assertEqual(self.work('import_run_id = %s', [self.import_run()]), 1)
        self.assertEqual(self.work("status = 'succeeded', finished_at = now()"), 1)

    def test_it_may_change_only_what_happened(self):
        may = {r[0] for r in self.q(None, "SELECT attname FROM pg_attribute WHERE attrelid = 'core_importrequest'::regclass "
                                          "AND attnum > 0 AND NOT attisdropped AND has_column_privilege('envdb_import', "
                                          "attrelid, attnum, 'UPDATE')")}
        self.assertEqual(may, {'status', 'started_at', 'finished_at', 'import_run_id', 'error_message'})
        for change in ("importer = 'wqp'", f'locality_id = {self.alfred}', f'requested_by_id = {self.kayden}',
                       'requested_at = now()'):
            with self.subTest(change=change), self.assertDbError('42501', 'permission denied'):
                self.work(change)

    def test_it_can_neither_add_nor_delete_one(self):
        for sql in (f"INSERT INTO core_importrequest (importer, locality_id, requested_by_id) VALUES ('wqp', {self.county}, "
                    f'{self.kayden})', 'DELETE FROM core_importrequest'):
            with self.subTest(sql=sql[:6]), self.assertDbError('42501', 'permission denied'):
                self.q(None, sql, role='envdb_import')

    def test_one_run_belongs_to_one_request(self):
        self.ask('kayden', 'wqp')
        run = self.import_run()
        self.work("status = 'running', started_at = now()")
        self.work("import_run_id = %s WHERE importer = 'usgs'", [run])
        with self.assertDbError('23505'):
            self.work("import_run_id = %s WHERE importer = 'wqp'", [run])

    def test_states_that_make_no_sense_are_refused(self):
        run = self.import_run()
        for change in ("status = 'running'", "started_at = now()", "status = 'succeeded'", "error_message = 'x'",
                       f'import_run_id = {run}', "status = 'running', started_at = now(), finished_at = now()",
                       "status = 'running', started_at = now(), error_message = 'x'",
                       "status = 'succeeded', started_at = now(), finished_at = now()",
                       f"status = 'succeeded', started_at = now(), finished_at = now(), import_run_id = {run}, error_message = 'x'",
                       f"status = 'succeeded', started_at = now(), import_run_id = {run}",
                       "status = 'failed', started_at = now()", "status = 'failed', finished_at = now()", "status = 'odd'"):
            with self.subTest(change=change), self.assertDbError('23514', 'import_request_'):
                self.work(change)
        with self.assertDbError('23514', 'import_request_times_ordered'):
            self.work("status = 'failed', started_at = now(), finished_at = now() - interval '1 second'")


class RunHistoryTests(RequestCase):
    def test_the_web_app_only_reads_import_runs(self):
        run = self.import_run()
        for privilege in ('INSERT', 'UPDATE', 'DELETE'):
            self.assertFalse(self.scalar(None, "SELECT has_any_column_privilege('envdb_web', 'core_importrun', %s)", [privilege])
                             if privilege != 'DELETE' else
                             self.scalar(None, "SELECT has_table_privilege('envdb_web', 'core_importrun', 'DELETE')"))
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_importrun WHERE id = %s', [run]), 1)
        policies = {r[0] for r in self.q(None, "SELECT policyname FROM pg_policies WHERE tablename = 'core_importrun' "
                                               "AND 'envdb_web' = ANY (roles)")}
        self.assertEqual(policies, {'staff_read'})
