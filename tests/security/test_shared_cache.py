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
        self.assertEqual(PRODUCTION_CACHES, {'default': {'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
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
