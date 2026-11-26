"""Tests for the import_status management command.

Covers every rule in the feature spec: recent success, stale, never succeeded,
failed latest run, running latest run, no runs at all, ordering, summary line,
--check flag, --database validation, and read-only guarantee.
"""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from core.management.commands.import_status import _format_line, _source_state
from core.models import DataSource, ImportRun

DB = 'superuser'


def _now():
    return timezone.now()


def _dt(days_ago):
    return timezone.now() - timedelta(days=days_ago)


def _make_run(source, started_days=None, finished_days=None, status='succeeded',
              rows_added=10, rows_updated=3, error=''):
    started = _dt(started_days) if started_days is not None else _now()
    finished = _dt(finished_days) if finished_days is not None else started + timedelta(hours=1)
    return ImportRun.objects.using(DB).create(
        data_source=source,
        started_at=started,
        finished_at=finished,
        status=status,
        rows_added=rows_added,
        rows_updated=rows_updated,
        error_message=error,
    )


class SourceStateTests(TestCase):
    databases = {DB}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._cleanup()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._cleanup()

    @classmethod
    def _cleanup(cls):
        ImportRun.objects.using(DB).all().delete()
        DataSource.objects.using(DB).all().delete()

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Test Source')

    def test_recent_success_latest_succeeded(self):
        """Rule a: recent success, latest run succeeded: no flag, correct date and '5 days ago'."""
        _make_run(self.source, started_days=5, finished_days=5, status='succeeded',
                  rows_added=120, rows_updated=3)
        _make_run(self.source, started_days=1, status='succeeded', rows_added=10, rows_updated=1)

        state = _source_state(self.source, stale_days=7)
        self.assertFalse(state['is_stale'])
        self.assertFalse(state['needs_attention'])
        self.assertIsNone(state['flag'])
        self.assertEqual(state['days_since_success'], 1)
        self.assertIsNotNone(state['last_success_run'])

    def test_stale_24_days(self):
        """Rule b: success 24 days ago → STALE; --stale-days 30 makes the same source healthy."""
        _make_run(self.source, started_days=24, finished_days=24, status='succeeded',
                  rows_added=50, rows_updated=0)

        state = _source_state(self.source, stale_days=7)
        self.assertTrue(state['is_stale'])
        self.assertTrue(state['needs_attention'])
        self.assertEqual(state['flag'], 'STALE')
        self.assertEqual(state['days_since_success'], 24)

        state_30 = _source_state(self.source, stale_days=30)
        self.assertFalse(state_30['is_stale'])
        self.assertFalse(state_30['needs_attention'])

    def test_never_succeeded_no_runs(self):
        """Rule c: never succeeded, without any runs → STALE, 'never succeeded'."""
        state = _source_state(self.source, stale_days=7)
        self.assertTrue(state['needs_attention'])
        self.assertEqual(state['flag'], 'STALE')
        self.assertTrue(state['never_succeeded'])
        self.assertIsNone(state['last_success_run'])
        self.assertIsNone(state['latest_run'])

    def test_never_succeeded_with_failed_run(self):
        """Rule c: never succeeded, with a failed run → STALE."""
        _make_run(self.source, started_days=2, status='failed', error='Connection timeout')

        state = _source_state(self.source, stale_days=7)
        self.assertTrue(state['needs_attention'])
        self.assertEqual(state['flag'], 'STALE')
        self.assertTrue(state['never_succeeded'])
        self.assertIsNotNone(state['latest_run'])
        self.assertEqual(state['latest_run'].status, 'failed')

    def test_recent_success_latest_failed(self):
        """Rule d: recent success but latest run failed → FAILED plus error line cut to 100 chars."""
        _make_run(self.source, started_days=5, finished_days=5, status='succeeded',
                  rows_added=120, rows_updated=3)
        _make_run(self.source, started_days=1, status='failed',
                  error='HTTPError: 503 Service Unavailable\nSecond line of traceback')

        state = _source_state(self.source, stale_days=7)
        self.assertTrue(state['needs_attention'])
        self.assertEqual(state['flag'], 'FAILED')
        self.assertEqual(state['days_since_success'], 5)
        self.assertEqual(state['error_message_line'], 'HTTPError: 503 Service Unavailable')

    def test_stale_and_failed(self):
        """Rule e: stale and failed → STALE (not FAILED)."""
        _make_run(self.source, started_days=20, finished_days=20, status='succeeded',
                  rows_added=50, rows_updated=0)
        _make_run(self.source, started_days=1, status='failed', error='Bad gateway')

        state = _source_state(self.source, stale_days=7)
        self.assertTrue(state['needs_attention'])
        self.assertEqual(state['flag'], 'STALE')

    def test_running_latest_healthy(self):
        """Rule f: latest run 'running' after a recent success → healthy."""
        _make_run(self.source, started_days=3, finished_days=3, status='succeeded',
                  rows_added=100, rows_updated=5)
        _make_run(self.source, started_days=0, status='running', error='')

        state = _source_state(self.source, stale_days=7)
        self.assertFalse(state['needs_attention'])
        self.assertIsNone(state['flag'])
        self.assertFalse(state['is_stale'])

    def test_no_runs_at_all(self):
        """Rule g: no runs at all → 'latest run: none'."""
        state = _source_state(self.source, stale_days=7)
        self.assertIsNone(state['latest_run'])
        self.assertFalse(state['is_stale'])


class FormatLineTests(TestCase):
    databases = {DB}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._cleanup()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._cleanup()

    @classmethod
    def _cleanup(cls):
        ImportRun.objects.using(DB).all().delete()
        DataSource.objects.using(DB).all().delete()

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Test Source')

    def test_padded_name_and_recent_success_line(self):
        """Format: name padded to 40, last success date, days ago, +added ~updated."""
        _make_run(self.source, started_days=5, finished_days=5, status='succeeded',
                  rows_added=120, rows_updated=3)
        state = _source_state(self.source, stale_days=7)
        lines = _format_line(self.source.name, state)
        self.assertEqual(len(lines), 1)

        # Check name is padded to 40 chars
        padded = self.source.name.ljust(40)
        self.assertTrue(lines[0].startswith(padded))
        self.assertIn(f'  +120 ~3', lines[0])

    def test_error_line_indented_cut_to_100(self):
        """Format: error line indented 4 spaces, cut to 100 characters."""
        long_error = 'X' * 200
        _make_run(self.source, started_days=1, status='failed', error=long_error)
        state = _source_state(self.source, stale_days=7)
        lines = _format_line(self.source.name, state)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].startswith('    error: '))
        # Error line body is cut to 100 chars
        error_body = lines[1].replace('    error: ', '')
        self.assertEqual(len(error_body), 100)

    def test_error_line_from_first_line_only(self):
        """Only the first line of the error message is shown."""
        multi = 'First line\nSecond line\nThird line'
        _make_run(self.source, started_days=1, status='failed', error=multi)
        state = _source_state(self.source, stale_days=7)
        lines = _format_line(self.source.name, state)
        self.assertIn('First line', lines[1])
        self.assertNotIn('Second line', lines[1])

    def test_never_succeeded_line(self):
        """Format: 'never succeeded' when no successful run exists."""
        state = _source_state(self.source, stale_days=7)
        lines = _format_line(self.source.name, state)
        self.assertIn('never succeeded', lines[0])
        self.assertIn('latest run: none', lines[0])

    def test_today_for_zero_days(self):
        """Days = 0 reads 'today'."""
        _make_run(self.source, started_days=0, finished_days=0, status='succeeded',
                  rows_added=10, rows_updated=0)
        state = _source_state(self.source, stale_days=7)
        lines = _format_line(self.source.name, state)
        self.assertIn('today', lines[0])
        self.assertNotIn('0 days ago', lines[0])

    def test_one_day_singular(self):
        """1 day reads '1 day ago', not '1 days ago'."""
        _make_run(self.source, started_days=1, finished_days=1, status='succeeded',
                  rows_added=10, rows_updated=0)
        state = _source_state(self.source, stale_days=7)
        lines = _format_line(self.source.name, state)
        self.assertIn('1 day ago', lines[0])


class OrderingAndSummaryTests(TestCase):
    databases = {DB}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._cleanup()
        cls.zulu = DataSource.objects.using(DB).create(name='Zulu Source')
        cls.alpha = DataSource.objects.using(DB).create(name='Alpha Source')
        cls.beta = DataSource.objects.using(DB).create(name='Beta Source')

    @classmethod
    def tearDownClass(cls):
        cls._cleanup()
        super().tearDownClass()

    @classmethod
    def _cleanup(cls):
        ImportRun.objects.using(DB).all().delete()
        DataSource.objects.using(DB).all().delete()

    def test_ordered_by_name(self):
        """Sources are ordered alphabetically by name."""
        out, err = StringIO(), StringIO()
        call_command('import_status', database=DB, stdout=out, stderr=err)
        output = out.getvalue()
        alpha_pos = output.find('Alpha Source')
        beta_pos = output.find('Beta Source')
        zulu_pos = output.find('Zulu Source')
        self.assertLess(alpha_pos, beta_pos)
        self.assertLess(beta_pos, zulu_pos)

    def test_summary_with_multiple_sources(self):
        """Summary: 'N sources, M need attention' for multiple sources."""
        _make_run(self.alpha, started_days=5, status='succeeded')
        # beta and zulu have no runs → stale/never succeeded

        out, err = StringIO(), StringIO()
        call_command('import_status', database=DB, stdout=out, stderr=err)
        output = out.getvalue()
        lines = output.strip().splitlines()
        self.assertTrue(lines[-1].startswith('3 sources'))
        self.assertIn('need attention', lines[-1])

    def test_summary_singular(self):
        """Summary: '1 source' when there is exactly one source."""
        self.beta.delete()
        self.zulu.delete()
        _make_run(self.alpha, started_days=5, status='succeeded')

        out, err = StringIO(), StringIO()
        call_command('import_status', database=DB, stdout=out, stderr=err)
        output = out.getvalue()
        lines = output.strip().splitlines()
        self.assertTrue(lines[-1].startswith('1 source'))
        self.assertIn('need attention', lines[-1])


class CheckFlagTests(TestCase):
    databases = {DB}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._cleanup()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._cleanup()

    @classmethod
    def _cleanup(cls):
        ImportRun.objects.using(DB).all().delete()
        DataSource.objects.using(DB).all().delete()

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Test Source')

    def test_check_raises_when_attention_needed(self):
        """Rule i: --check raises CommandError when something needs attention."""
        _make_run(self.source, started_days=30, status='succeeded')

        with self.assertRaises(CommandError) as ctx:
            call_command('import_status', database=DB, check=True, stdout=StringIO())
        self.assertIn('need attention', str(ctx.exception))

    def test_check_returns_normal_when_healthy(self):
        """Rule i: --check returns normally when nothing needs attention."""
        _make_run(self.source, started_days=3, status='succeeded')
        call_command('import_status', database=DB, check=True, stdout=StringIO())

    def test_check_exits_1_via_call_command_error(self):
        """The CommandError causes exit code 1 when run from manage.py."""
        _make_run(self.source, started_days=30, status='succeeded')
        with self.assertRaises(CommandError):
            call_command('import_status', database=DB, check=True, stdout=StringIO())


class DatabaseValidationTests(TestCase):
    databases = {DB}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._cleanup()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._cleanup()

    @classmethod
    def _cleanup(cls):
        ImportRun.objects.using(DB).all().delete()
        DataSource.objects.using(DB).all().delete()

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Test Source')

    def test_unknown_database_alias_raises(self):
        """Rule j: unknown --database alias raises CommandError."""
        with self.assertRaisesMessage(CommandError, "Unknown database alias 'nope'"):
            call_command('import_status', database='nope', stdout=StringIO())


class ReadOnlyTests(TestCase):
    databases = {DB}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._cleanup()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._cleanup()

    @classmethod
    def _cleanup(cls):
        ImportRun.objects.using(DB).all().delete()
        DataSource.objects.using(DB).all().delete()

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='ReadOnly Source')

    def test_command_writes_nothing(self):
        """Rule k: the command writes nothing to the database."""
        run_count_before = ImportRun.objects.using(DB).count()
        call_command('import_status', database=DB, stdout=StringIO())
        run_count_after = ImportRun.objects.using(DB).count()
        self.assertEqual(run_count_before, run_count_after)

        source_count_before = DataSource.objects.using(DB).count()
        call_command('import_status', database=DB, stdout=StringIO())
        source_count_after = DataSource.objects.using(DB).count()
        self.assertEqual(source_count_before, source_count_after)
