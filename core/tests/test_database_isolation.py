from django.db import connections
from django.test import TestCase


class TestsRunInTheTestDatabase(TestCase):
    """Tests assert exact row counts and write fixtures, so they must never share a database with
    real data (towns, sites, observations). settings.py switches every alias to <POSTGRES_DB>_test
    and test_runner.py refuses to start otherwise; this asks Postgres itself where we really are."""
    databases = {'migrator', 'superuser'}

    def test_connections_are_on_a_test_database(self):
        for alias in ('migrator', 'superuser'):
            with self.subTest(alias=alias):
                cursor = connections[alias].cursor()
                cursor.execute('SELECT current_database()')
                self.assertTrue(cursor.fetchone()[0].endswith('_test'))
