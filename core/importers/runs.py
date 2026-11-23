"""Import run lifecycle (US-13, D56), shared by every importer.

    run = start_run(alias, source, county)            # committed at once: a failure still leaves a record
    result = execute_run(alias, run, work)            # work(run) -> ImportResult, all in one transaction

On success the run is marked 'succeeded' in the same transaction as the data. On any error the data rolls back,
the run is marked 'failed' with the message in a separate transaction, and the error is re-raised.
"""
from dataclasses import dataclass, field

from django.db import DatabaseError, transaction
from django.utils import timezone

from core.models import ImportRun

MAX_MESSAGE = 4000  # characters kept in ImportRun.error_message


@dataclass
class ImportResult:
    added: int = 0
    updated: int = 0
    skipped: int = 0       # reviewed by a person; left alone (D49)
    rejected: int = 0      # unusable values; not written
    unchanged: int = 0     # reported only, not stored
    warnings: list = field(default_factory=list)  # stored on the run as "Warning: ..." lines
    notes: list = field(default_factory=list)     # printed only
    sha256: str = ''
    size_bytes: int | None = None


def start_run(alias, data_source, locality=None, run_by=None):
    with transaction.atomic(using=alias):
        return ImportRun.objects.using(alias).create(
            data_source=data_source, locality=locality, run_by=run_by, started_at=timezone.now(), status='running')


def execute_run(alias, run, work):
    try:
        with transaction.atomic(using=alias):
            result = work(run)
            run.status = 'succeeded'
            run.finished_at = timezone.now()
            run.rows_added, run.rows_updated = result.added, result.updated
            run.rows_skipped, run.rows_rejected = result.skipped, result.rejected
            run.file_sha256, run.file_size_bytes = result.sha256, result.size_bytes
            run.error_message = '\n'.join(f'Warning: {w}' for w in result.warnings)[:MAX_MESSAGE]
            run.save(using=alias, update_fields=[
                'status', 'finished_at', 'rows_added', 'rows_updated', 'rows_skipped', 'rows_rejected',
                'file_sha256', 'file_size_bytes', 'error_message'])
    except BaseException as exc:  # includes Ctrl-C, so an interrupted run is not left 'running'
        mark_failed(alias, run, exc)
        raise
    return result


def mark_failed(alias, run, exc):
    run.status = 'failed'
    run.finished_at = timezone.now()
    run.error_message = (f'{type(exc).__name__}: {exc}' if str(exc) else type(exc).__name__)[:MAX_MESSAGE]
    try:
        with transaction.atomic(using=alias):
            ImportRun.objects.using(alias).filter(pk=run.pk).update(
                status=run.status, finished_at=run.finished_at, error_message=run.error_message)
    except DatabaseError as db_exc:
        exc.add_note(f'Could not mark import run #{run.pk} as failed: {db_exc}')
