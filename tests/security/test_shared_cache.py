"""Phase 7: production's shared cache (migration 0035, docs/session-11-deployment.md).

Production runs several Gunicorn processes, so the email limits must count in the database, not in each process. Two
DatabaseCache objects here stand for two processes; both use the web login, inside this test's transaction."""
from django.core.cache.backends.db import DatabaseCache
from django.db import connections
from django.test import RequestFactory, TestCase, override_settings

from accounts.emails import once_a_minute
from accounts.limits import network_allows_email

from .base import DB
from .test_production_settings import PRODUCTION, load

PRODUCTION_CACHES = load(PRODUCTION).get('CACHES')        # None if production had no shared cache


def process():
    return DatabaseCache('django_cache', {})


class SettingsTests(TestCase):
    databases = {DB}

    def test_production_uses_the_database_and_development_does_not(self):
        self.assertEqual(PRODUCTION_CACHES, {'default': {'BACKEND': 'accounts.cache.AccountDatabaseCache',
                                                         'LOCATION': 'django_cache'}})
        self.assertNotIn('CACHES', load({'DJANGO_DEBUG': '1'}))
        self.assertNotIn('CACHES', load({'DJANGO_DEBUG': ''}, argv=('manage.py', 'test')))

    def test_only_the_web_login_may_use_the_table_and_it_is_outside_rls(self):
        cur = connections[DB].cursor()
        cur.execute("SELECT pg_get_userbyid(relowner), relrowsecurity FROM pg_class WHERE relname = 'django_cache'")
        self.assertEqual(cur.fetchone(), ('envdb_owner', False))
        cur.execute("SELECT r.rolname, p.privilege FROM pg_roles r "
                    "CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) AS p(privilege) "
                    "WHERE r.rolname LIKE 'envdb\\_%%' AND r.rolname NOT IN ('envdb_owner', 'envdb_migrator') "
                    "AND has_table_privilege(r.rolname, 'django_cache', p.privilege) ORDER BY 1, 2")
        self.assertEqual(cur.fetchall(), [('envdb_backup', 'SELECT'), ('envdb_web', 'DELETE'), ('envdb_web', 'INSERT'),
                                          ('envdb_web', 'SELECT'), ('envdb_web', 'UPDATE')])


class SharedBetweenProcessesTests(TestCase):
    databases = {'default'}      # the web login, as production's web app uses it

    def test_a_key_added_by_one_process_is_seen_by_another(self):
        first, second = process(), process()
        self.assertTrue(first.add('k', 1, 60))
        self.assertFalse(second.add('k', 1, 60))
        self.assertEqual(second.incr('k'), 2)
        self.assertEqual(first.get('k'), 2)

    @override_settings(CACHES=PRODUCTION_CACHES, ACCOUNTS_EMAILS_PER_IP_PER_HOUR=2)
    def test_the_email_limits_count_across_requests(self):
        request = RequestFactory().get('/', REMOTE_ADDR='203.0.113.9')
        self.assertEqual([network_allows_email(request) for _ in range(3)], [True, True, False])
        self.assertTrue(once_a_minute('register', 'river@example.org'))
        self.assertFalse(once_a_minute('register', 'river@example.org'))
        self.assertTrue(process().has_key(next(iter(self.keys()))))      # in the table, where other processes look

    def keys(self):
        cur = connections['default'].cursor()
        cur.execute('SELECT cache_key FROM django_cache')
        return [row[0].split(':', 2)[-1] for row in cur.fetchall()]

    @override_settings(CACHES=PRODUCTION_CACHES)
    def test_no_address_is_kept_in_the_clear(self):
        network_allows_email(RequestFactory().get('/', REMOTE_ADDR='203.0.113.9'))
        once_a_minute('register', 'river@example.org')
        cur = connections['default'].cursor()
        cur.execute('SELECT cache_key || value FROM django_cache')
        stored = ' '.join(row[0] for row in cur.fetchall())
        self.assertNotIn('203.0.113.9', stored)
        self.assertNotIn('river@example.org', stored)

    @override_settings(CACHES=PRODUCTION_CACHES)
    def test_network_window_keeps_its_original_hour_expiry(self):
        request = RequestFactory().get('/', REMOTE_ADDR='203.0.113.81')
        network_allows_email(request)
        cur = connections['default'].cursor()
        cur.execute("SELECT expires - CURRENT_TIMESTAMP FROM django_cache")
        self.assertGreater(cur.fetchone()[0].total_seconds(), 3590)
        cur.execute("SELECT expires FROM django_cache")
        expiry = cur.fetchone()[0]
        network_allows_email(request)
        cur.execute("SELECT expires FROM django_cache")
        self.assertEqual(cur.fetchone()[0], expiry)

    @override_settings(CACHES=PRODUCTION_CACHES, ACCOUNTS_EMAILS_PER_IP_PER_HOUR=2)
    def test_expired_window_starts_a_new_hour(self):
        request = RequestFactory().get('/', REMOTE_ADDR='203.0.113.82')
        self.assertEqual([network_allows_email(request) for _ in range(3)], [True, True, False])
        cur = connections['default'].cursor()
        cur.execute("UPDATE django_cache SET expires = CURRENT_TIMESTAMP - interval '1 second'")
        self.assertTrue(network_allows_email(request))
        cur.execute("SELECT expires - CURRENT_TIMESTAMP FROM django_cache")
        self.assertGreater(cur.fetchone()[0].total_seconds(), 3590)


class ConcurrentWindowTests(TestCase):
    databases = {'default'}

    @override_settings(CACHES=PRODUCTION_CACHES, ACCOUNTS_EMAILS_PER_IP_PER_HOUR=3)
    def test_separate_web_connections_share_one_budget(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from uuid import uuid4

        from django.core.cache import cache

        address = 'synthetic-' + uuid4().hex
        barrier = Barrier(8)

        def request_once(_):
            try:
                barrier.wait(timeout=10)
                return network_allows_email(RequestFactory().get('/', REMOTE_ADDR=address))
            finally:
                connections.close_all()

        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(request_once, range(8)))
            self.assertEqual(results.count(True), 3)
        finally:
            # Worker connections commit; remove only this test's synthetic key.
            from hashlib import sha256
            key = 'accounts.network_emails:' + sha256(address.encode()).hexdigest()
            connection = connections['default'].copy()
            try:
                with connection.cursor() as cur:
                    cur.execute('DELETE FROM django_cache WHERE cache_key = %s', [cache.make_key(key)])
            finally:
                connection.close()
