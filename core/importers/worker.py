"""Runs the imports people ask for in the staff site (S-09; docs/session-11-staff-imports.md), as envdb_import. Started by
manage.py run_import_requests.

One worker at a time: it holds a PostgreSQL advisory lock for as long as its connection lasts. So once a worker has the
lock, any request still marked running was left by one that stopped, and PostgreSQL has already undone whatever that
worker hadn't saved. If the connection drops, the lock goes too, and Django would quietly reconnect without it. Every
change to a request therefore checks for the lock first, in the same transaction.
"""
import time
from contextlib import suppress

from django.db import Error, connections, transaction
from django.utils import timezone

from core.models import ImportRequest, ImportRun

from .registry import IMPORTERS
from .runs import INTERRUPTED, describe

LOCK = (20261, 9)   # any two numbers nothing else in this database uses
POLL_SECONDS = 5


class LockLost(Exception):
    def __init__(self):
        super().__init__('The worker lost its connection to the database. Start it again; it will clean up first.')


class AlreadyRunning(Exception):
    def __init__(self):
        super().__init__('An import worker is already running.')


def _ask(alias, sql):
    with connections[alias].cursor() as cur:
        cur.execute(sql, LOCK)
        return cur.fetchone()[0]


def acquire(alias):
    return _ask(alias, 'SELECT pg_try_advisory_lock(%s, %s)')


def holds_lock(alias):
    return _ask(alias, "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid() "
                       'AND granted AND classid = %s AND objid = %s AND objsubid = 2)')


def release(alias):
    with suppress(Error):  # a lost connection has already released it
        if holds_lock(alias):
            _ask(alias, 'SELECT pg_advisory_unlock(%s, %s)')


def _require_lock(alias):
    if not holds_lock(alias):
        raise LockLost


def claim(alias):
    """Mark the oldest waiting request running and return it, or None. It's saved before the import starts, so no row
    stays locked during the download."""
    with transaction.atomic(using=alias):
        _require_lock(alias)
        request = (ImportRequest.objects.using(alias).select_for_update(skip_locked=True)
                   .filter(status=ImportRequest.WAITING).order_by('requested_at', 'pk').first())
        if request is not None:
            request.status, request.started_at = ImportRequest.RUNNING, timezone.now()
            request.save(using=alias, update_fields=['status', 'started_at'])
        return request


def settle(alias, request, error=''):
    """Record how a claimed request ended, and return it. Its run decides: a run marked succeeded has saved its data,
    whatever went wrong afterwards. Call it only when the import is no longer going."""
    with transaction.atomic(using=alias):
        _require_lock(alias)
        request = ImportRequest.objects.using(alias).select_for_update().get(pk=request.pk)
        run = request.import_run
        if run is not None and run.status == 'running':
            # It ended without recording a result, so nothing was saved.
            run.status, run.error_message = 'failed', error or INTERRUPTED
            run.finished_at = max(timezone.now(), run.started_at)  # the clock may have been set back
            ImportRun.objects.using(alias).filter(pk=run.pk).update(
                status=run.status, error_message=run.error_message, finished_at=run.finished_at)
        if run is not None and run.status == 'succeeded':
            request.status, request.error_message = ImportRequest.SUCCEEDED, ''
        else:
            request.status = ImportRequest.FAILED
            request.error_message = error or (run.error_message if run else '') or INTERRUPTED
        request.finished_at = max(run.finished_at if run else timezone.now(), request.started_at)
        request.save(using=alias, update_fields=['status', 'finished_at', 'error_message'])
        return request


def recover(alias):
    """Settle the requests a stopped worker left marked running. Runs started by a command have no request, so they're
    never touched: they may still be going."""
    with transaction.atomic(using=alias):
        _require_lock(alias)
        left = ImportRequest.objects.using(alias).filter(status=ImportRequest.RUNNING).order_by('pk')
        return [settle(alias, request) for request in left]


def run_request(alias, request):
    error = ''
    try:
        IMPORTERS[request.importer].run(alias, request.locality, request)
    except Exception as exc:  # whatever went wrong, the worker goes on to the next request
        error = describe(exc)
    return settle(alias, request, error)


def _outcome(request):
    return f'Import request #{request.pk} ({request.importer}): {request.status}. {request.error_message}'.rstrip()


def work(alias, *, once, log):
    """Run waiting requests until stopped (Ctrl-C or SIGTERM, which arrive as KeyboardInterrupt), or until none are left
    with `once`."""
    if not acquire(alias):
        raise AlreadyRunning
    try:
        for request in recover(alias):
            log(f'Left by a worker that stopped: {_outcome(request)}')
        while True:
            request = claim(alias)
            if request is not None:
                log(f'Import request #{request.pk} ({request.importer}): started.')
                log(_outcome(run_request(alias, request)))
            elif once:
                return
            else:
                time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        for request in recover(alias):  # the import was rolled back
            log(_outcome(request))
        log('Stopped.')
    finally:
        release(alias)
