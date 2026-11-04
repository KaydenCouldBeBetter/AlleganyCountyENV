from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import OperationalError
from django.test.runner import DiscoverRunner


class ExistingDatabaseRunner(DiscoverRunner):
    """No envdb role may CREATE DATABASE (NFR S5), so Django cannot make its usual throwaway test
    database. Tests run in the standing ${POSTGRES_DB}_test database instead (settings.py switches
    every alias to it). Real data lives in ${POSTGRES_DB}, which tests never touch.

    Test cases must be TestCase (every test rolls back) and declare databases = {'migrator'} or
    {'superuser'}."""

    def setup_databases(self, **kwargs):
        for alias, conf in settings.DATABASES.items():
            if not conf['NAME'].endswith('_test'):
                raise ImproperlyConfigured(
                    f"Refusing to run tests: database alias {alias!r} points at {conf['NAME']!r}, "
                    "not a *_test database. Tests write fixtures and must never share a database with real data."
                )
        try:
            # Quick no-op when current; builds the whole schema (incl. the RLS SQL) on a new test database.
            call_command('migrate', database='migrator', interactive=False, verbosity=0)
        except OperationalError as exc:
            raise ImproperlyConfigured(
                f'Could not use the test database: {exc}\n'
                'If it does not exist yet, create it with: bash db/bootstrap/test-database.sh'
            ) from exc
        return []

    def teardown_databases(self, old_config, **kwargs):
        pass
