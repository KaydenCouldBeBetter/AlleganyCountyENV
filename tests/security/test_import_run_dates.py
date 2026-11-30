"""Session 9 Q1 / migration 0029: public.import_run_dates() tells the app the DATE each reading's import run finished,
for the provenance columns of Analyze CSV exports (A-07, US-11), never anything else about import runs, which stay
staff-only. Hardening (definer owner, pinned search_path, no PUBLIC execute) is checked for every definer function by
test_structure.StructureTests.test_definer_functions_are_hardened."""
from django.db import connections

from .base import DB, SecurityTestCase

CALL = "SELECT import_run_id, retrieved FROM public.import_run_dates(%s::bigint[]) ORDER BY 1"


class ImportRunDatesTests(SecurityTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')

        def run(days_ago, status):
            cur.execute(
                "INSERT INTO core_importrun (data_source_id, started_at, finished_at, status, rows_added, rows_updated, "
                "rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s, now() - %s * interval '1 day', "
                "CASE WHEN %s = 'running' THEN NULL ELSE now() - %s * interval '1 day' END, %s, 5, 0, 0, 0, '', %s) "
                "RETURNING id",
                [cls.source, days_ago, status, days_ago, status, 'Secret error detail' if status == 'failed' else ''])
            return cur.fetchone()[0]
        cls.old, cls.recent = run(10, 'succeeded'), run(3, 'succeeded')
        cls.failed, cls.running = run(1, 'failed'), run(0, 'running')

    def local_day(self, days_ago):
        return self.scalar(None, "SELECT ((now() - %s * interval '1 day') AT TIME ZONE 'America/New_York')::date",
                           [days_ago])

    def dates(self, who='jordan', runs=None, role='envdb_web'):
        return dict(self.q(who, CALL, [runs or [self.old, self.recent, self.failed, self.running]], role=role))

    def test_an_analyst_learns_each_run_date_without_reading_import_runs(self):
        self.assertEqual(self.dates(), {self.old: self.local_day(10), self.recent: self.local_day(3)})
        self.assertEqual(self.scalar('jordan', 'SELECT count(*) FROM core_importrun'), 0)   # still staff-only

    def test_failed_and_running_runs_have_no_date(self):
        self.assertEqual(self.dates(runs=[self.failed, self.running]), {})

    def test_only_the_runs_asked_for(self):
        self.assertEqual(self.dates(runs=[self.recent]), {self.recent: self.local_day(3)})

    def test_only_dates_come_back(self):
        names = self.scalar(None, "SELECT array_to_string(proargnames, ',') FROM pg_proc WHERE proname = 'import_run_dates'")
        self.assertEqual(names, 'p_run_ids,import_run_id,retrieved')

    def test_who_may_execute(self):
        for role, allowed in [('envdb_web', True), ('envdb_readonly', False), ('envdb_import', False),
                              ('envdb_migrator', False), ('public', False)]:
            with self.subTest(role=role):
                self.assertEqual(self.scalar(None, "SELECT has_function_privilege(%s, 'public.import_run_dates(bigint[])', 'EXECUTE')",
                                             [role]), allowed)

    def test_the_definer_still_cannot_read_any_other_column(self):
        for column in ('error_message', 'rows_added', 'run_by_id', 'locality_id', 'file_sha256'):
            with self.subTest(column=column), self.assertDbError('42501', 'permission denied'):
                self.q(None, f'SELECT {column} FROM core_importrun', role='envdb_definer')
