"""Show import status for all data sources.

    manage.py import_status                  # plain summary
    manage.py import_status --check          # exit 1 if any source needs attention
    manage.py import_status --stale-days 14  # 14-day stale threshold
    manage.py import_status --database import

Read-only. Does not write to the database.
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

from core.models import DataSource, ImportRun

# Days are counted and dates shown in Eastern time, as on every page. TIME_ZONE is UTC, so Django's local date runs
# a day ahead from 7 PM (8 PM in summer) to midnight, and a source could be called STALE a day early.
EASTERN = ZoneInfo('America/New_York')


def _source_state(source, stale_days):
    """Decide the state of a single DataSource.

    Returns a dict with keys:
        name, latest_run, last_success_run, is_stale, needs_attention, flag,
        days_since_success, error_message_line
    """
    runs = list(source.import_runs.all())
    # The queryset is preloaded via prefetch_related in handle(); no extra query here.

    latest_run = max(runs, key=lambda r: r.started_at) if runs else None
    last_success = (
        max((r for r in runs if r.status == 'succeeded'), key=lambda r: r.finished_at)
        if any(r.status == 'succeeded' for r in runs)
        else None
    )

    today = timezone.localdate(timezone=EASTERN)
    days_since_success = None
    is_stale = False

    if last_success is not None:
        success_date = timezone.localtime(last_success.finished_at, EASTERN).date()
        days_since_success = (today - success_date).days
        if days_since_success > stale_days:
            is_stale = True

    never_succeeded = last_success is None

    # Flag determination (Rule 4)
    flag = None
    if is_stale:
        flag = 'STALE'
    elif never_succeeded:
        flag = 'STALE'
    elif latest_run is not None and latest_run.status == 'failed':
        flag = 'FAILED'

    needs_attention = flag is not None

    # Error message line (Rule 5)
    error_message_line = ''
    if latest_run is not None and latest_run.status == 'failed' and latest_run.error_message:
        first_line = latest_run.error_message.splitlines()[0]
        error_message_line = first_line[:100]

    return {
        'latest_run': latest_run,
        'last_success_run': last_success,
        'is_stale': is_stale,
        'needs_attention': needs_attention,
        'never_succeeded': never_succeeded,
        'days_since_success': days_since_success,
        'flag': flag,
        'error_message_line': error_message_line,
    }


def _format_line(name, state):
    """Format a single source line (Rule 1-6).

    Returns a list of strings (one per output line, including the error line if any).
    """
    pad = 40
    padded_name = f'{name:<{pad}}'
    parts = []

    # Last success info
    if state['last_success_run'] is not None:
        last_success = state['last_success_run']
        success_date = timezone.localtime(last_success.finished_at, EASTERN).date()
        days = state['days_since_success']
        if days == 0:
            days_str = 'today'
        elif days == 1:
            days_str = '1 day ago'
        else:
            days_str = f'{days} days ago'
        parts.append(f'{padded_name}  last success {success_date} ({days_str})')

        # +added ~updated (Rule 3)
        parts[-1] += f'  +{last_success.rows_added} ~{last_success.rows_updated}'
    else:
        parts.append(f'{padded_name}  never succeeded')

    # Latest run info
    latest = state['latest_run']
    if latest is None:
        parts[-1] += '  latest run: none'
    else:
        parts[-1] += f'  latest run: {latest.status}'

    # Flag
    if state['flag'] == 'STALE':
        parts[-1] += '  STALE'
    elif state['flag'] == 'FAILED':
        parts[-1] += '  FAILED'

    lines = [parts[-1]]

    # Error message (Rule 5)
    if state['error_message_line']:
        lines.append(f'    error: {state["error_message_line"]}')

    return lines


def _summary(total, attention):
    """Return the summary string for the given counts."""
    if total == 1:
        return f'1 source, {attention} need attention'
    else:
        return f'{total} sources, {attention} need attention'


class Command(BaseCommand):
    help = 'Show import status for all data sources.'

    def add_arguments(self, parser):
        parser.add_argument('--database', default='import',
                            help='Database alias to read from (default: import).')
        parser.add_argument('--stale-days', type=int, default=7,
                            help='A source is stale when its last successful run finished '
                                 'more than N days ago (default: 7).')
        parser.add_argument('--check', action='store_true',
                            help='Exit with status 1 if any source needs attention.')

    def handle(self, *args, **options):
        alias = options['database']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')

        stale_days = options['stale_days']
        check = options['check']

        # Manual entry (0030) is never imported, so it would always be STALE.
        sources = list(DataSource.objects.using(alias).exclude(name=DataSource.MANUAL).order_by('name')
                       .prefetch_related('import_runs'))
        attention_count = 0
        all_lines = []

        for source in sources:
            state = _source_state(source, stale_days)
            lines = _format_line(source.name, state)
            all_lines.extend(lines)
            if state['needs_attention']:
                attention_count += 1

        # Summary line (Rule 7)
        total = len(sources)
        all_lines.append(_summary(total, attention_count))

        for line in all_lines:
            self.stdout.write(line)

        if check and attention_count > 0:
            raise CommandError(f'{attention_count} source(s) need attention.')



