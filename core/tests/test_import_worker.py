"""S-09 step 3: the import worker (core/importers/worker.py, manage.py run_import_requests). Everything runs as
envdb_import. Two workers, a killed worker and a lost connection need real connections: see the results in
docs/session-11-staff-imports.md."""
import io
import signal
from contextlib import contextmanager
from datetime import timedelta
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import DatabaseError, OperationalError, connections
from django.utils import timezone

from core.importers import registry, worker
from core.importers.runs import INTERRUPTED, ImportResult, execute_run, start_run
from core.models import DataSource, ImportRequest, ImportRun, Locality
from tests.security.base import DB, SecurityTestCase

ASK = 'INSERT INTO core_importrequest (importer, locality_id, requested_by_id) VALUES (%s, %s, %s)'


class WorkerCase(SecurityTestCase):
    def setUp(self):
        super().setUp()
        self.place = Locality.objects.using(DB).get(pk=self.county)
        self.ran = []

    def tearDown(self):
        worker.release(DB)  # a session's advisory lock outlives the rolled-back transaction
        super().tearDown()

    def ask(self, *importers, who='casey'):
        for importer in importers:
            self.q(who, ASK, [importer, self.county, self.users[who]])
        self.act_as(None, role='envdb_import')

    def request(self, importer):
        self.act_as(None, role='envdb_import')
        return ImportRequest.objects.using(DB).select_related('import_run').get(importer=importer)

    def started(self, importer, *, run=True):
        """What a worker leaves behind when it's killed during an import: (request, run or None)."""
        self.ask(importer)
        self.assertTrue(worker.acquire(DB))
        request = worker.claim(DB)
        self.assertEqual(request.importer, importer)
        started = start_run(DB, DataSource.objects.using(DB).get(pk=self.source), locality=self.place,
                            request=request) if run else None
        worker.release(DB)  # as PostgreSQL does when a killed worker's connection ends
        return request, started

    @contextmanager
    def importers(self, **work):
        """Replace the real imports. Each value is work(run), as execute_run takes it; by default it adds 3 rows."""
        def fake(code):
            def run(alias, county, request):
                self.ran.append((code, alias, county.pk, request.status))
                started = start_run(alias, DataSource.objects.using(alias).get(pk=self.source), locality=county,
                                    request=request)
                return started, execute_run(alias, started, work.get(code, lambda run: ImportResult(added=3)))
            return run

        changed = {code: registry.Importer(code, i.label, i.source_name, i.module, fake(code))
                   for code, i in registry.IMPORTERS.items()}
        with mock.patch.object(worker, 'IMPORTERS', changed):
            yield

    def work(self, **options):
        out = io.StringIO()
        call_command('run_import_requests', database=DB, once=True, stdout=out, stderr=out, **options)
        return out.getvalue()

    def locked(self):
        return worker.holds_lock(DB)


class RunTests(WorkerCase):
    def test_oldest_first_and_each_result_is_recorded(self):
        self.ask('wqp', 'usgs')
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("UPDATE core_importrequest SET requested_at = now() - interval '1 hour' WHERE importer = 'usgs'")
        self.act_as(None, role='envdb_import')
        with self.importers():
            said = self.work()
        self.assertEqual(self.ran, [(code, DB, self.county, 'running') for code in ('usgs', 'wqp')])
        for code in ('usgs', 'wqp'):
            request = self.request(code)
            self.assertEqual((request.status, request.error_message, request.import_run.status,
                              request.import_run.run_by_id, request.import_run.rows_added),
                             ('succeeded', '', 'succeeded', self.casey, 3))
            self.assertLessEqual(request.started_at, request.finished_at)
            self.assertIn(f'Import request #{request.pk}', said)
        self.assertNotIn('casey', said)

    def test_a_failed_import_changes_nothing_and_the_next_one_still_runs(self):
        def fail(run):
            DataSource.objects.using(DB).get(pk=self.source)
            ImportRun.objects.using(DB).filter(pk=run.pk).update(rows_added=99)
            raise RuntimeError('USGS said no')

        self.ask('usgs')
        self.ask('wqp')
        with self.importers(usgs=fail):
            said = self.work()
        failed = self.request('usgs')
        self.assertEqual((failed.status, failed.error_message, failed.import_run.status, failed.import_run.rows_added),
                         ('failed', 'RuntimeError: USGS said no', 'failed', 0))
        self.assertIn('USGS said no', said)
        self.assertEqual(self.request('wqp').status, 'succeeded')

    def test_an_error_before_there_is_a_run(self):
        """For example a source the migrations haven't added, or an importer this version doesn't have."""
        self.ask('usgs')
        self.ask('wqp')
        with self.importers():
            del worker.IMPORTERS['usgs']
            self.work()
        failed = self.request('usgs')
        self.assertEqual((failed.status, failed.error_message, failed.import_run), ('failed', "KeyError: 'usgs'", None))
        self.assertEqual(self.request('wqp').status, 'succeeded')

    def test_a_database_error_and_odd_text(self):
        def fail(run):
            with connections[DB].cursor() as cur:
                cur.execute('SELECT 1/0')

        def odd(run):
            raise ValueError('bad \x00 byte ' + 'x' * 9000)

        self.ask('usgs')
        self.ask('wqp')
        with self.importers(usgs=fail, wqp=odd):
            self.work()
        self.assertIn('division by zero', self.request('usgs').error_message)
        for text in (self.request('wqp').error_message, self.request('wqp').import_run.error_message):
            self.assertTrue(text.startswith('ValueError: bad  byte xxx'), text[:40])
            self.assertEqual(len(text), 4000)

    def test_an_error_after_the_data_was_saved_is_not_a_failure(self):
        """Such as a connection that drops as the result comes back."""
        self.ask('usgs')
        with self.importers():
            run = worker.IMPORTERS['usgs'].run

            def then_fail(*args):
                run(*args)
                raise OperationalError('the connection closed')

            worker.IMPORTERS['usgs'] = registry.Importer('usgs', '', '', '', then_fail)
            self.work()
        request = self.request('usgs')
        self.assertEqual((request.status, request.error_message, request.import_run.rows_added), ('succeeded', '', 3))

    def test_nothing_waiting(self):
        with self.importers():
            self.work()
        self.assertEqual(self.ran, [])
        self.assertFalse(self.locked())

    def test_finished_requests_are_left_alone(self):
        self.ask('usgs')
        with self.importers():
            self.work()
            first = self.request('usgs')
            self.work()
        self.assertEqual(len(self.ran), 1)
        self.assertEqual(self.request('usgs').finished_at, first.finished_at)

    def test_it_uses_only_the_login_it_is_given(self):
        self.ask('usgs')
        used = []

        def note(execute, sql, params, many, context):
            used.append(context['connection'].alias)
            return execute(sql, params, many, context)

        with self.importers(), connections[DB].execute_wrapper(note):
            self.work()  # TestCase also refuses a query on any other alias
        self.assertEqual(set(used), {DB})

    def test_the_command_uses_the_import_login_unless_told_otherwise(self):
        with mock.patch('core.management.commands.run_import_requests.work') as work:
            call_command('run_import_requests', once=True, stdout=io.StringIO())
        self.assertEqual(work.call_args.args[0], 'import')
        with self.assertRaisesMessage(CommandError, "Unknown database alias 'nope'"):
            call_command('run_import_requests', database='nope')


class RecoveryTests(WorkerCase):
    def test_killed_during_an_import(self):
        request, run = self.started('usgs')
        with self.importers():
            said = self.work()
        request, run = self.request('usgs'), ImportRun.objects.using(DB).get(pk=run.pk)
        self.assertEqual((request.status, request.error_message, request.import_run_id), ('failed', INTERRUPTED, run.pk))
        self.assertEqual((run.status, run.error_message), ('failed', INTERRUPTED))
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(self.ran, [])  # never started again by itself
        self.assertIn(f'Import request #{request.pk}', said)

    def test_killed_before_there_was_a_run(self):
        self.started('usgs', run=False)
        with self.importers():
            self.work()
        request = self.request('usgs')
        self.assertEqual((request.status, request.error_message, request.import_run), ('failed', INTERRUPTED, None))

    def test_killed_after_the_data_was_saved(self):
        request, run = self.started('usgs')
        execute_run(DB, run, lambda run: ImportResult(added=7))
        with self.importers():
            self.work()
        request = self.request('usgs')
        self.assertEqual((request.status, request.error_message, request.finished_at, request.import_run.rows_added),
                         ('succeeded', '', run.finished_at, 7))

    def test_killed_after_the_import_failed(self):
        request, run = self.started('usgs')
        with self.assertRaises(RuntimeError):
            execute_run(DB, run, mock.Mock(side_effect=RuntimeError('USGS said no')))
        with self.importers():
            self.work()
        request = self.request('usgs')
        self.assertEqual((request.status, request.error_message), ('failed', 'RuntimeError: USGS said no'))

    def test_a_clock_set_back_does_not_stop_the_worker_from_starting(self):
        """0034 refuses a request that finished before it started, and core_importrun does the same."""
        request, run = self.started('usgs')
        later = timezone.now() + timedelta(hours=1)
        ImportRequest.objects.using(DB).filter(pk=request.pk).update(started_at=later)
        ImportRun.objects.using(DB).filter(pk=run.pk).update(started_at=later + timedelta(minutes=1))
        without_run, _ = self.started('wqp', run=False)
        ImportRequest.objects.using(DB).filter(pk=without_run.pk).update(started_at=later)
        with self.importers():
            self.work()
        request = self.request('usgs')
        self.assertEqual((request.status, request.import_run.status), ('failed', 'failed'))
        self.assertEqual((self.request('wqp').status, self.request('wqp').finished_at), ('failed', later))

    def test_a_commands_run_is_left_alone(self):
        self.act_as(None, role='envdb_import')
        run = start_run(DB, DataSource.objects.using(DB).get(pk=self.source), locality=self.place)
        self.started('usgs')
        with self.importers():
            self.work()
        self.assertEqual(ImportRun.objects.using(DB).get(pk=run.pk).status, 'running')

    def test_the_requests_still_waiting_are_then_run(self):
        self.started('usgs')
        self.ask('wqp')
        with self.importers():
            self.work()
        self.assertEqual([code for code, *_ in self.ran], ['wqp'])


class OneWorkerTests(WorkerCase):
    def test_a_second_worker_is_refused_and_touches_nothing(self):
        self.started('usgs')
        self.ask('wqp')
        with (self.importers(), mock.patch.object(worker, 'acquire', return_value=False),
              self.assertRaisesMessage(CommandError, 'already running')):
            self.work()
        self.assertEqual((self.request('usgs').status, self.request('wqp').status, self.ran), ('running', 'waiting', []))

    def test_the_lock_is_held_while_it_works_and_released_after(self):
        held = []
        self.ask('usgs')
        with self.importers(usgs=lambda run: held.append(self.locked()) or ImportResult()):
            self.work()
        self.assertEqual((held, self.locked()), ([True], False))

    def test_the_lock_is_released_after_an_error(self):
        with mock.patch.object(worker, 'claim', side_effect=DatabaseError('gone')), self.assertRaises(CommandError):
            self.work()
        self.assertFalse(self.locked())

    def test_without_the_lock_nothing_is_claimed_recorded_or_recovered(self):
        """If the connection drops, so does the lock, and Django would quietly reconnect: another worker may be going."""
        request, run = self.started('usgs')
        self.ask('wqp')
        for call in (lambda: worker.claim(DB), lambda: worker.recover(DB), lambda: worker.settle(DB, request)):
            with self.assertRaises(worker.LockLost):
                call()
        self.assertEqual((self.request('usgs').status, self.request('wqp').status), ('running', 'waiting'))
        run.refresh_from_db()
        self.assertEqual(run.status, 'running')

    def test_losing_the_lock_during_an_import_stops_the_worker(self):
        def lose(run):
            worker.release(DB)
            raise OperationalError('the connection closed')

        self.ask('usgs')
        self.ask('wqp')
        with self.importers(usgs=lose), self.assertRaisesMessage(CommandError, 'lost its connection'):
            self.work()
        self.assertEqual([code for code, *_ in self.ran], ['usgs'])
        self.assertEqual((self.request('usgs').status, self.request('wqp').status), ('running', 'waiting'))
        with self.importers():
            self.work()  # the next start cleans up, then goes on
        self.assertEqual((self.request('usgs').status, self.request('wqp').status), ('failed', 'succeeded'))


class StopTests(WorkerCase):
    def test_stopping_during_an_import(self):
        self.ask('usgs')
        self.ask('wqp')
        with self.importers(usgs=mock.Mock(side_effect=KeyboardInterrupt)):
            said = self.work()
        request = self.request('usgs')
        self.assertEqual((request.status, request.error_message), ('failed', INTERRUPTED))
        self.assertEqual((request.import_run.status, request.import_run.error_message), ('failed', INTERRUPTED))
        self.assertEqual((self.request('wqp').status, self.locked()), ('waiting', False))
        self.assertIn('Stopped', said)

    def test_stopping_before_there_is_a_run(self):
        self.ask('usgs')
        with mock.patch.object(worker, 'run_request', side_effect=KeyboardInterrupt):
            self.work()
        self.assertEqual((self.request('usgs').status, self.request('usgs').error_message), ('failed', INTERRUPTED))

    def test_it_waits_between_looks_with_no_transaction_open_and_stops_at_once(self):
        naps = []

        def sleep(seconds):
            naps.append(seconds)
            if len(naps) == 2:
                raise KeyboardInterrupt

        depth = len(connections[DB].savepoint_ids)
        with self.importers(), mock.patch.object(worker.time, 'sleep', side_effect=lambda s: (
                self.assertEqual(len(connections[DB].savepoint_ids), depth), sleep(s))):
            worker.work(DB, once=False, log=lambda text: None)
        self.assertEqual((naps, self.locked()), ([worker.POLL_SECONDS] * 2, False))

    def test_a_request_made_while_it_waits_is_run(self):
        def sleep(seconds):
            if self.ran:
                raise KeyboardInterrupt
            self.ask('usgs')

        with self.importers(), mock.patch.object(worker.time, 'sleep', side_effect=sleep):
            worker.work(DB, once=False, log=lambda text: None)
        self.assertEqual(self.request('usgs').status, 'succeeded')

    def test_sigterm_stops_it_like_ctrl_c_and_the_old_handler_comes_back(self):
        def before(signum, frame):
            raise AssertionError('not this one')

        self.addCleanup(signal.signal, signal.SIGTERM, signal.signal(signal.SIGTERM, before))

        def terminate(*args, **kwargs):
            signal.raise_signal(signal.SIGTERM)

        with (mock.patch('core.management.commands.run_import_requests.work', side_effect=terminate),
              self.assertRaises(KeyboardInterrupt)):
            self.work()
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)


class RunResultTests(WorkerCase):
    """execute_run, for the worker and the commands."""

    def started_run(self):
        self.act_as(None, role='envdb_import')
        return start_run(DB, DataSource.objects.using(DB).get(pk=self.source), locality=self.place)

    def test_a_stop_just_after_the_data_is_saved_leaves_the_run_succeeded(self):
        """The data is in, so calling it failed ("nothing was changed") would be false."""
        run = self.started_run()
        atomic = worker.transaction.atomic

        class StopAfterSaving:
            def __init__(self, using):
                self.block = atomic(using=using)

            def __enter__(self):
                return self.block.__enter__()

            def __exit__(self, *error):
                self.block.__exit__(*error)
                if error[0] is None and not stopped:
                    stopped.append(True)
                    raise KeyboardInterrupt

        stopped = []
        with mock.patch('core.importers.runs.transaction.atomic', StopAfterSaving), self.assertRaises(KeyboardInterrupt):
            execute_run(DB, run, lambda run: ImportResult(added=5))
        run = ImportRun.objects.using(DB).get(pk=run.pk)
        self.assertEqual((run.status, run.rows_added, run.error_message), ('succeeded', 5, ''))

    def test_a_stop_is_recorded_in_plain_words(self):
        run = self.started_run()
        with self.assertRaises(KeyboardInterrupt):
            execute_run(DB, run, mock.Mock(side_effect=KeyboardInterrupt))
        self.assertEqual(ImportRun.objects.using(DB).get(pk=run.pk).error_message, INTERRUPTED)
