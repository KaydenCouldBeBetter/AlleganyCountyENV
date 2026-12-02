"""Tests for the import_status management command.

Covers every rule in the feature spec: recent success, stale, never succeeded,
failed latest run, running latest run, no runs at all, ordering, summary line,
--check flag, --database validation, and read-only guarantee.
"""
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock
from zoneinfo import ZoneInfo
import re

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from core.management.commands.import_status import (
    _format_line,
    _source_state,
    _summary,
)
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


class SummaryTests(TestCase):
    databases = {DB}

    def test_summary_zero(self):
        self.assertEqual(_summary(0, 0), '0 sources, 0 need attention')

    def test_summary_one_healthy(self):
        self.assertEqual(_summary(1, 0), '1 source, 0 need attention')

    def test_summary_one_needs_attention(self):
        self.assertEqual(_summary(1, 2), '1 source, 2 need attention')

    def test_summary_multiple_healthy(self):
        self.assertEqual(_summary(5, 0), '5 sources, 0 need attention')

    def test_summary_multiple_some_attention(self):
        self.assertEqual(_summary(3, 1), '3 sources, 1 need attention')


class SourceStateTests(TestCase):
    databases = {DB}

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Qwen test recent success')

    def test_recent_success_latest_succeeded(self):
        """Rule a: recent success, latest run succeeded: no flag, correct date and '5 days ago'."""
        _make_run(self.source, started_days=5, finished_days=5, status='succeeded',
                  rows_added=120, rows_updated=3)
        # finished_days too: by default a run finishes an hour after it starts, which is today in the day's last hour.
        _make_run(self.source, started_days=1, finished_days=1, status='succeeded', rows_added=10, rows_updated=1)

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


class StaleBoundaryTests(TestCase):
    """Tests for the off-by-one fix: stale is strictly MORE THAN N days, not N or more."""
    databases = {DB}

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Qwen test stale boundary')

    def test_exact_7_days_not_stale(self):
        """A success exactly 7 days ago is NOT stale when stale_days=7."""
        _make_run(self.source, started_days=7, finished_days=7, status='succeeded',
                  rows_added=10, rows_updated=0)
        state = _source_state(self.source, stale_days=7)
        self.assertFalse(state['is_stale'])
        self.assertFalse(state['needs_attention'])
        self.assertEqual(state['flag'], None)

    def test_8_days_is_stale(self):
        """A success 8 days ago is stale when stale_days=7."""
        _make_run(self.source, started_days=8, finished_days=8, status='succeeded',
                  rows_added=10, rows_updated=0)
        state = _source_state(self.source, stale_days=7)
        self.assertTrue(state['is_stale'])
        self.assertTrue(state['needs_attention'])
        self.assertEqual(state['flag'], 'STALE')

    def test_stale_days_zero_today_not_stale(self):
        """With --stale-days 0, a success today is not stale."""
        _make_run(self.source, started_days=0, finished_days=0, status='succeeded',
                  rows_added=10, rows_updated=0)
        state = _source_state(self.source, stale_days=0)
        self.assertFalse(state['is_stale'])

    def test_stale_days_zero_yesterday_is_stale(self):
        """With --stale-days 0, a success yesterday is stale."""
        _make_run(self.source, started_days=1, finished_days=1, status='succeeded',
                  rows_added=10, rows_updated=0)
        state = _source_state(self.source, stale_days=0)
        self.assertTrue(state['is_stale'])
        self.assertTrue(state['needs_attention'])


class FormatLineTests(TestCase):
    databases = {DB}

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Qwen test format')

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

    def setUp(self):
        self.zulu = DataSource.objects.using(DB).create(name='Qwen test Zulu')
        self.alpha = DataSource.objects.using(DB).create(name='Qwen test Alpha')
        self.beta = DataSource.objects.using(DB).create(name='Qwen test Beta')

    def test_ordered_by_name(self):
        """Sources are ordered alphabetically by name."""
        out, err = StringIO(), StringIO()
        call_command('import_status', database=DB, stdout=out, stderr=err)
        output = out.getvalue()
        alpha_pos = output.find('Qwen test Alpha')
        beta_pos = output.find('Qwen test Beta')
        zulu_pos = output.find('Qwen test Zulu')
        self.assertLess(alpha_pos, beta_pos)
        self.assertLess(beta_pos, zulu_pos)

    def test_summary_regex(self):
        """The last output line matches the summary regex and count matches actual DataSource count."""
        out, err = StringIO(), StringIO()
        call_command('import_status', database=DB, stdout=out, stderr=err)
        output = out.getvalue()
        lines = output.strip().splitlines()
        last_line = lines[-1]
        self.assertRegex(last_line, r'^\d+ sources?, \d+ need attention$')
        count_match = re.match(r'^(\d+)', last_line)
        imported = DataSource.objects.using(DB).exclude(name=DataSource.MANUAL).count()
        self.assertEqual(int(count_match.group(1)), imported)

    def test_manual_entry_is_left_out(self):
        """It is never imported, so it would always be STALE and --check could never pass."""
        self.assertTrue(DataSource.objects.using(DB).filter(name=DataSource.MANUAL).exists())
        out = StringIO()
        call_command('import_status', database=DB, stdout=out)
        self.assertNotIn(DataSource.MANUAL, out.getvalue())

    def test_qwen_sources_appear_in_output(self):
        """Qwen-prefixed sources appear in the output alongside seed sources."""
        _make_run(self.alpha, started_days=5, status='succeeded')

        out, err = StringIO(), StringIO()
        call_command('import_status', database=DB, stdout=out, stderr=err)
        output = out.getvalue()
        self.assertIn('Qwen test Alpha', output)
        self.assertIn('Qwen test Beta', output)
        self.assertIn('Qwen test Zulu', output)


class CheckFlagTests(TestCase):
    databases = {DB}

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Qwen test check flag')

    def test_check_raises_when_attention_needed(self):
        """Rule i: --check raises CommandError when something needs attention."""
        _make_run(self.source, started_days=30, status='succeeded')

        with self.assertRaises(CommandError) as ctx:
            call_command('import_status', database=DB, check=True, stdout=StringIO())
        self.assertIn('need attention', str(ctx.exception))

    def test_check_returns_normal_when_healthy(self):
        """Rule i: --check returns normally when nothing needs attention.

        Give every existing DataSource a recent successful run (no deletions).
        """
        _make_run(self.source, started_days=3, status='succeeded')
        # Also give seed sources recent runs so none need attention
        for ds in DataSource.objects.using(DB).all():
            if not ds.import_runs.filter(status='succeeded').exists():
                _make_run(ds, started_days=1, status='succeeded')

        call_command('import_status', database=DB, check=True, stdout=StringIO())

    def test_check_exits_1_via_call_command_error(self):
        """The CommandError causes exit code 1 when run from manage.py."""
        _make_run(self.source, started_days=30, status='succeeded')
        with self.assertRaises(CommandError):
            call_command('import_status', database=DB, check=True, stdout=StringIO())


class DatabaseValidationTests(TestCase):
    databases = {DB}

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Qwen test db validation')

    def test_unknown_database_alias_raises(self):
        """Rule j: unknown --database alias raises CommandError."""
        with self.assertRaisesMessage(CommandError, "Unknown database alias 'nope'"):
            call_command('import_status', database='nope', stdout=StringIO())


class ReadOnlyTests(TestCase):
    databases = {DB}

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Qwen test readonly')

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


class EasternDayTests(TestCase):
    """Days count Eastern midnights, as the pages do: TIME_ZONE is UTC, whose date runs ahead in the evening."""
    databases = {DB}

    def setUp(self):
        self.source = DataSource.objects.using(DB).create(name='Eastern day test')

    def at(self, eastern):
        return datetime.fromisoformat(eastern).replace(tzinfo=ZoneInfo('America/New_York'))

    def test_an_evening_run_is_still_today_in_the_evening(self):
        """At 11:30 PM Eastern (04:30 UTC the next day), a run at 9 AM Eastern the same day is 0 days ago."""
        ImportRun.objects.using(DB).create(data_source=self.source, started_at=self.at('2026-12-01 09:00'),
                                           finished_at=self.at('2026-12-01 09:05'), status='succeeded')
        with mock.patch('django.utils.timezone.now', return_value=self.at('2026-12-01 23:30')):
            state = _source_state(self.source, stale_days=0)
        self.assertEqual(state['days_since_success'], 0)
        self.assertFalse(state['is_stale'])

    def test_a_late_evening_run_is_shown_on_its_eastern_date(self):
        """A run at 10 PM Eastern on Dec 1 is 03:00 UTC on Dec 2: it is Dec 1's, and 1 day ago on Dec 2."""
        ImportRun.objects.using(DB).create(data_source=self.source, started_at=self.at('2026-12-01 22:00'),
                                           finished_at=self.at('2026-12-01 22:05'), status='succeeded')
        with mock.patch('django.utils.timezone.now', return_value=self.at('2026-12-02 08:00')):
            state = _source_state(self.source, stale_days=7)
        self.assertEqual(state['days_since_success'], 1)

