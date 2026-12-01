"""S-09 step 2: the importers the staff site can ask for, and the link between a request and its run
(core/importers/registry.py, core/importers/runs.py; docs/session-11-staff-imports.md). Everything runs as envdb_import."""
from unittest import mock

from django.db import IntegrityError, connections

from core.importers import registry
from core.importers.runs import ImportResult, execute_run, start_run
from core.models import DataSource, ImportRequest, ImportRun, Locality
from tests.security.base import DB, SecurityTestCase


class RegistryCase(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.place = Locality.objects.using(DB).get(pk=self.county)

    def asked(self, importer='usgs', who='casey', running=True):
        """A request from `who`, claimed by the worker unless running=False."""
        self.q(who, 'INSERT INTO core_importrequest (importer, locality_id, requested_by_id) VALUES (%s, %s, %s)',
               [importer, self.county, self.users[who]])
        self.as_worker()
        request = ImportRequest.objects.using(DB).get(importer=importer)
        if running:
            ImportRequest.objects.using(DB).filter(pk=request.pk).update(
                status=ImportRequest.RUNNING, started_at=request.requested_at)
            request.refresh_from_db()
        return request

    def as_worker(self):
        self.act_as(None, role='envdb_import')


class RegistryTests(RegistryCase):
    def test_it_has_exactly_the_importers_a_request_may_name(self):
        self.assertEqual([(i.code, i.label) for i in registry.IMPORTERS.values()], ImportRequest.IMPORTERS)
        self.assertEqual(list(registry.IMPORTERS), [code for code, _ in ImportRequest.IMPORTERS])

    def test_each_source_exists(self):
        self.as_worker()
        for importer in registry.IMPORTERS.values():
            with self.subTest(importer=importer.code):
                self.assertTrue(DataSource.objects.using(DB).filter(name=importer.source_name).exists())

    def test_each_one_starts_its_own_import_linked_before_any_work(self):
        """The link has to be there before the download starts: a worker can be killed at any moment after that."""
        for code, importer in registry.IMPORTERS.items():
            request = self.asked(code)
            seen = {}

            def work(alias, run, load):
                current = ImportRequest.objects.using(DB).get(pk=request.pk)
                seen.update(alias=alias, linked=current.import_run_id == run.pk, status=run.status, by=run.run_by_id,
                            source=run.data_source.name, place=run.locality_id)
                return ImportResult()

            with self.subTest(importer=code):
                with mock.patch(f'core.importers.{importer.module}.execute_run', work):
                    run, _ = importer.run(DB, self.place, request)
                self.assertEqual(seen, {'alias': DB, 'linked': True, 'status': 'running', 'by': self.casey,
                                        'source': importer.source_name, 'place': self.county})
                self.assertEqual(run.request.pk, request.pk)


class StartRunTests(RegistryCase):
    def source_row(self):
        return DataSource.objects.using(DB).get(pk=self.source)

    def test_a_failed_import_keeps_its_link(self):
        request = self.asked()

        def fail(run):
            raise RuntimeError('the download stopped')

        run = start_run(DB, self.source_row(), locality=self.place, request=request)
        with self.assertRaisesMessage(RuntimeError, 'the download stopped'):
            execute_run(DB, run, fail)
        run.refresh_from_db()
        self.assertEqual((run.status, run.run_by_id, run.request.pk), ('failed', self.casey, request.pk))

    def test_a_command_has_no_request_and_nobody(self):
        self.as_worker()
        run = start_run(DB, self.source_row(), locality=self.place)
        self.assertIsNone(run.run_by_id)
        self.assertFalse(ImportRequest.objects.using(DB).filter(import_run=run).exists())

    def test_a_request_that_is_not_running_gets_no_run(self):
        """The run and the link are one transaction, so there is never a run without its request."""
        waiting = self.asked('usgs', running=False)
        linked = self.asked('wqp')
        start_run(DB, self.source_row(), locality=self.place, request=linked)
        before = ImportRun.objects.using(DB).count()
        for request in (waiting, linked):  # not claimed, and already linked to a run
            with self.subTest(status=request.status), self.assertRaisesMessage(RuntimeError, 'not ready to start'):
                start_run(DB, self.source_row(), locality=self.place, request=request)
            self.assertEqual(ImportRun.objects.using(DB).count(), before)

    def test_if_the_link_is_refused_there_is_no_run(self):
        request = self.asked()
        before = ImportRun.objects.using(DB).count()
        with (mock.patch('core.importers.runs.link_request', side_effect=IntegrityError('refused')),
              self.assertRaises(IntegrityError)):
            start_run(DB, self.source_row(), locality=self.place, request=request)
        self.assertEqual(ImportRun.objects.using(DB).count(), before)

    def test_it_really_runs_as_the_import_role(self):
        self.as_worker()
        cur = connections[DB].cursor()
        cur.execute('SELECT current_user')
        self.assertEqual(cur.fetchone()[0], 'envdb_import')
