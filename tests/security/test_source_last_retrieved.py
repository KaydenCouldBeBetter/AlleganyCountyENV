"""D81 / migration 0025: public.source_last_retrieved() tells any caller the DATE each data source was last imported
successfully ("retrieved <date>" on the site pages, US-03), never anything else about import runs, which stay
staff-only. Hardening (definer owner, pinned search_path, no PUBLIC execute) is checked for every definer function by
test_structure.StructureTests.test_definer_functions_are_hardened."""
from django.db import connections

from .base import DB, SecurityTestCase

CALL = "SELECT data_source_id, last_retrieved FROM public.source_last_retrieved(%s::bigint[]) ORDER BY 1"


class SourceLastRetrievedTests(SecurityTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_datasource (name, attribution, home_url, terms, terms_url) "
                    "VALUES ('Failing source', 'Test', '', '', '') RETURNING id")
        cls.failing = cur.fetchone()[0]

        def run(source, days_ago, status):
            finished = None if status == 'running' else days_ago
            cur.execute(
                "INSERT INTO core_importrun (data_source_id, started_at, finished_at, status, rows_added, rows_updated, "
                "rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s, now() - %s * interval '1 day', "
                "now() - %s * interval '1 day', %s, 5, 0, 0, 0, '', %s)",
                [source, days_ago, finished, status, 'Secret error detail' if status == 'failed' else ''])
        # The test source: two successes, then a failure and a run still going. Another source has only a failure.
        run(cls.source, 10, 'succeeded')
        run(cls.source, 3, 'succeeded')
        run(cls.source, 1, 'failed')
        run(cls.source, 0, 'running')
        run(cls.failing, 2, 'failed')

    def local_day(self, days_ago):
        return self.scalar(None, "SELECT ((now() - %s * interval '1 day') AT TIME ZONE 'America/New_York')::date",
                           [days_ago])

    def retrieved(self, who=None, sources=None, role='envdb_web'):
        return dict(self.q(who, CALL, [sources or [self.source, self.failing]], role=role))

    def test_public_learns_the_date_without_reading_import_runs(self):
        self.assertEqual(self.retrieved(), {self.source: self.local_day(3)})
        self.assertEqual(self.scalar(None, 'SELECT count(*) FROM core_importrun'), 0)   # still staff-only

    def test_failed_and_running_runs_do_not_count(self):
        """The latest run failed and another is running: the date stays at the last success. A source that never
        succeeded has no date at all."""
        self.assertNotIn(self.failing, self.retrieved())

    def test_only_dates_come_back(self):
        # One input (source ids) and exactly two outputs: no count, error, user or locality can leak.
        names = self.scalar(None, "SELECT array_to_string(proargnames, ',') FROM pg_proc WHERE proname = 'source_last_retrieved'")
        self.assertEqual(names, 'p_source_ids,data_source_id,last_retrieved')

    def test_only_the_sources_asked_for(self):
        self.assertEqual(self.retrieved(sources=[self.failing]), {})

    def test_readonly_may_call_it_like_public(self):
        self.assertEqual(self.retrieved(role='envdb_readonly'), {self.source: self.local_day(3)})

    def test_who_may_execute(self):
        for role, allowed in [('envdb_web', True), ('envdb_readonly', True), ('envdb_import', False),
                              ('envdb_migrator', False), ('public', False)]:
            with self.subTest(role=role):
                self.assertEqual(self.scalar(None, "SELECT has_function_privilege(%s, 'public.source_last_retrieved(bigint[])', 'EXECUTE')",
                                             [role]), allowed)

    def test_the_definer_sees_only_succeeded_runs(self):
        self.assertEqual(self.scalar(None, 'SELECT count(finished_at) FROM core_importrun', role='envdb_definer'), 2)

    def test_the_definer_cannot_read_any_other_column(self):
        """Column grants (0025): even a mistake in the function could not expose an error message or a row count."""
        for column in ('error_message', 'rows_added', 'run_by_id', 'locality_id'):
            with self.subTest(column=column), self.assertDbError('42501', 'permission denied'):
                self.q(None, f'SELECT {column} FROM core_importrun', role='envdb_definer')
