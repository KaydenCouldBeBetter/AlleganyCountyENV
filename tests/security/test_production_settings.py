"""Phase 7 step 1 (docs/session-11-deployment.md): safe defaults, the secret key and hosts, one database login for
each process, and production logging.

config/settings.py is run again in isolation for each case, or in a new Python process when Django itself must start;
the running settings are untouched. An explicit value is always passed, and an empty one means unset, because
load_dotenv() fills in any variable that is missing from os.environ."""
import os
import runpy
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

BASE = Path(settings.BASE_DIR)
KEY = 'k' * 20 + 'production-test-key-' + 'x' * 20          # 60 characters, made up for these tests
PRODUCTION = {'DJANGO_DEBUG': '', 'DJANGO_SECRET_KEY': KEY, 'DJANGO_ALLOWED_HOSTS': 'env.example.org',
              'DJANGO_HTTPS': '', 'DJANGO_SMTP_HOST': 'smtp.example.org', 'DJANGO_SMTP_PORT': '', 'DJANGO_SMTP_USER': '',
              'DJANGO_SMTP_PASSWORD': '', 'DJANGO_SMTP_SECURITY': '',
              'DJANGO_FROM_EMAIL': 'Allegany Env Data <noreply@env.example.org>'}
PASSWORDS = ('ENVDB_WEB_PASSWORD', 'ENVDB_MIGRATOR_PASSWORD', 'ENVDB_IMPORT_PASSWORD', 'POSTGRES_PASSWORD')


def load(env, argv=('manage.py', 'runserver')):
    """The settings a process started with this command and environment would get."""
    with mock.patch.dict(os.environ, env), mock.patch.object(sys, 'argv', list(argv)):
        return runpy.run_path(str(BASE / 'config' / 'settings.py'))


def only(*kept):
    """Every database password emptied except these."""
    return {name: os.environ[name] if name in kept else '' for name in PASSWORDS}


class KeyAndHostTests(SimpleTestCase):
    def test_production_needs_its_own_long_key(self):
        for key in ('', 'short', 'x' * 49, load({'DJANGO_DEBUG': '1'})['DEVELOPMENT_SECRET_KEY']):
            with self.subTest(length=len(key)), self.assertRaisesRegex(ImproperlyConfigured, 'DJANGO_SECRET_KEY'):
                load({**PRODUCTION, 'DJANGO_SECRET_KEY': key})

    def test_production_needs_its_hosts(self):
        for hosts in ('', ' , '):
            with self.subTest(hosts=hosts), self.assertRaisesRegex(ImproperlyConfigured, 'DJANGO_ALLOWED_HOSTS'):
                load({**PRODUCTION, 'DJANGO_ALLOWED_HOSTS': hosts})

    def test_production_settings(self):
        conf = load({**PRODUCTION, 'DJANGO_ALLOWED_HOSTS': ' env.example.org, www.env.example.org '})
        self.assertIs(conf['DEBUG'], False)
        self.assertEqual(conf['SECRET_KEY'], KEY)
        self.assertEqual(conf['ALLOWED_HOSTS'], ['env.example.org', 'www.env.example.org'])

    def test_only_the_value_1_turns_debug_on(self):
        for value in ('0', 'true', 'yes', ' 1', 'True'):
            with self.subTest(value=value):
                self.assertIs(load({**PRODUCTION, 'DJANGO_DEBUG': value})['DEBUG'], False)

    def test_development_gets_its_own_key_and_local_hosts(self):
        conf = load({'DJANGO_DEBUG': '1', 'DJANGO_SECRET_KEY': '', 'DJANGO_ALLOWED_HOSTS': ''})
        self.assertIs(conf['DEBUG'], True)
        self.assertEqual(conf['SECRET_KEY'], conf['DEVELOPMENT_SECRET_KEY'])
        self.assertEqual(conf['ALLOWED_HOSTS'], ['localhost', '127.0.0.1', '[::1]'])

    def test_tests_need_neither(self):
        conf = load({'DJANGO_DEBUG': '', 'DJANGO_SECRET_KEY': '', 'DJANGO_ALLOWED_HOSTS': ''}, argv=('manage.py', 'test'))
        self.assertIs(conf['DEBUG'], False)
        self.assertEqual(conf['SECRET_KEY'], conf['DEVELOPMENT_SECRET_KEY'])

    def test_the_old_committed_key_is_gone(self):
        text = (BASE / 'config' / 'settings.py').read_text()
        self.assertNotIn('django-insecure', text)
        self.assertNotRegex(text, r"\nSECRET_KEY = '")


class LoginTests(SimpleTestCase):
    """Each alias exists only where its password is set (NFR S5)."""
    def test_each_process_gets_only_its_own_login(self):
        for kept, aliases in ((('ENVDB_WEB_PASSWORD',), {'default'}),
                              (('ENVDB_IMPORT_PASSWORD',), {'default', 'import'}),
                              (('ENVDB_MIGRATOR_PASSWORD',), {'default', 'migrator'})):
            with self.subTest(kept=kept):
                databases = load({**PRODUCTION, **only(*kept)})['DATABASES']
                self.assertEqual(set(databases), aliases)
                users = {conf.get('USER') for conf in databases.values()} - {None}
                self.assertEqual(len(users), 1)
                if 'ENVDB_WEB_PASSWORD' not in kept:
                    self.assertEqual(databases['default'], {})     # the placeholder that refuses every query

    def test_the_web_login_keeps_its_options(self):
        default = load({**PRODUCTION, **only('ENVDB_WEB_PASSWORD')})['DATABASES']['default']
        self.assertEqual(default['USER'], 'envdb_web')
        self.assertIs(default['ATOMIC_REQUESTS'], True)
        self.assertEqual(default['OPTIONS'], {'options': '-c jit=off'})
        migrator = load({**PRODUCTION, **only('ENVDB_MIGRATOR_PASSWORD')})['DATABASES']['migrator']
        self.assertEqual(migrator['OPTIONS'], {'options': '-c role=envdb_owner'})

    def test_connection_reuse_is_opt_in_and_only_for_web(self):
        for flag, max_age in (('', 0), ('0', 0), ('1', 60)):
            with self.subTest(flag=flag):
                env = {**PRODUCTION, **only(*PASSWORDS), 'DJANGO_DB_REUSE': flag}
                databases = load(env)['DATABASES']
                self.assertEqual(databases['default']['CONN_MAX_AGE'], max_age)
                self.assertIs(databases['default']['CONN_HEALTH_CHECKS'], bool(max_age))
                for alias in ('import', 'migrator', 'superuser'):
                    self.assertNotIn('CONN_MAX_AGE', databases[alias])
                    self.assertNotIn('CONN_HEALTH_CHECKS', databases[alias])


class ProcessTests(SimpleTestCase):
    """New Python processes with production settings and one login each, against this run's test database. Every
    command here only reads."""
    def run_process(self, kept, *args):
        test_db = settings.DATABASES['default']['NAME']
        self.assertTrue(test_db.endswith('_test'))           # never the working database
        env = {**os.environ, **PRODUCTION, **only(*kept), 'POSTGRES_DB': test_db, 'POSTGRES_TEST_DB': ''}
        return subprocess.run([sys.executable, *args], cwd=BASE, env=env, capture_output=True, text=True, timeout=120)

    def assert_ok(self, done):
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_web_app_starts_with_only_its_login(self):
        self.assert_ok(self.run_process(('ENVDB_WEB_PASSWORD',), 'manage.py', 'check', '--database', 'default'))

    def test_the_import_login_alone_runs_an_import_command(self):
        self.assert_ok(self.run_process(('ENVDB_IMPORT_PASSWORD',), 'manage.py', 'import_status'))

    def test_the_migrator_login_alone_checks_migrations(self):
        self.assert_ok(self.run_process(('ENVDB_MIGRATOR_PASSWORD',), 'manage.py', 'migrate', '--database', 'migrator',
                                        '--check'))

    def test_without_the_web_login_nothing_can_use_it(self):
        script = ('import django; django.setup()\n'
                  'from django.core.exceptions import ImproperlyConfigured\n'
                  'from django.db import connections\n'
                  'with connections["import"].cursor() as cur:\n'
                  '    cur.execute("SELECT current_user"); print(cur.fetchone()[0])\n'
                  'try:\n'
                  '    connections["default"].cursor()\n'
                  'except ImproperlyConfigured:\n'
                  '    print("default refused")\n')
        done = self.run_process(('ENVDB_IMPORT_PASSWORD',), '-c', script)
        self.assert_ok(done)
        self.assertEqual(done.stdout.split(), ['envdb_import', 'default', 'refused'])


class LoggingTests(SimpleTestCase):
    def test_production_errors_reach_the_log(self):
        script = ('import django; django.setup()\n'
                  'import logging\n'
                  'logging.getLogger("django.request").error("Internal Server Error: /made-up/")\n'
                  'logging.getLogger("django.request").info("not logged")\n')
        env = {**os.environ, **PRODUCTION, 'DJANGO_SETTINGS_MODULE': 'config.settings'}
        done = subprocess.run([sys.executable, '-c', script], cwd=BASE, env=env, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('ERROR django.request: Internal Server Error: /made-up/', done.stderr)
        self.assertNotIn('not logged', done.stderr)

    def test_development_and_tests_keep_djangos_logging(self):
        self.assertNotIn('LOGGING', load({'DJANGO_DEBUG': '1'}))
        self.assertNotIn('LOGGING', load({'DJANGO_DEBUG': ''}, argv=('manage.py', 'test')))
