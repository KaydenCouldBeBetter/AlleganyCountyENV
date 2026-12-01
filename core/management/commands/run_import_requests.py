"""Run the imports people ask for in the staff site (S-09), until stopped.

    manage.py run_import_requests          # look for requests every 5 seconds; Ctrl-C or SIGTERM stops it
    manage.py run_import_requests --once   # run the requests that are waiting, then stop

Signs in as envdb_import. Only one can run at a time. Stopping it during an import undoes that import and marks it
failed. Exit code 1 if another worker is running or the database connection is lost; start it again to clean up.
"""
import signal

from django.core.management.base import BaseCommand, CommandError
from django.db import Error, connections

from core.importers.worker import AlreadyRunning, LockLost, work


def _stop(signum, frame):
    raise KeyboardInterrupt


class Command(BaseCommand):
    help = 'Run the imports people ask for in the staff site.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Run the requests that are waiting, then stop.')
        parser.add_argument('--database', default='import', help='Database alias to use (default: import).')

    def handle(self, *args, **options):
        alias = options['database']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')
        self.stdout.write('Import worker: running what is waiting.' if options['once'] else
                          'Import worker: waiting for requests. Ctrl-C stops it.')
        before = signal.signal(signal.SIGTERM, _stop)
        try:
            work(alias, once=options['once'], log=self.log)
        except (AlreadyRunning, LockLost) as exc:
            raise CommandError(str(exc)) from exc
        except Error as exc:  # Django's base class for database errors
            raise CommandError(f'Database error: {exc}\nStart the worker again; it will clean up first.') from exc
        finally:
            signal.signal(signal.SIGTERM, before)

    def log(self, text):
        self.stdout.write(text)
        self.stdout.flush()  # so a service log shows it at once
