"""Phase 7 step 3 (docs/session-11-deployment.md): static files with hashed names, and Gunicorn's settings.

collectstatic runs once for this class, with production's storage, into a temporary folder."""
import json
import re
import runpy
import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.templatetags.static import static
from django.test import SimpleTestCase, override_settings

from .test_production_settings import PRODUCTION, load

BASE = Path(settings.BASE_DIR)
PRODUCTION_STORAGES = load(PRODUCTION)['STORAGES']
STATIC_TAG = re.compile(r"""{%\s*static\s+['"]([^'"]+)['"]""")


class StorageSettingsTests(SimpleTestCase):
    def test_production_hashes_names_and_development_does_not(self):
        self.assertEqual(PRODUCTION_STORAGES['staticfiles']['BACKEND'], 'config.storage.StaticFilesStorage')
        self.assertNotIn('STORAGES', load({'DJANGO_DEBUG': '1'}))
        self.assertNotIn('STORAGES', load({'DJANGO_DEBUG': ''}, argv=('manage.py', 'test')))
        self.assertEqual(load(PRODUCTION)['STATIC_ROOT'], BASE / 'staticfiles')


class CollectStaticTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.root = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.root)
        cls.enterClassContext(override_settings(STORAGES=PRODUCTION_STORAGES, STATIC_ROOT=cls.root))
        call_command('collectstatic', interactive=False, verbosity=0, stdout=StringIO())
        cls.manifest = json.loads((cls.root / 'staticfiles.json').read_text())['paths']

    def test_every_static_file_a_template_names_exists(self):
        named = {path for template in (BASE / 'templates').rglob('*.html')
                 for path in STATIC_TAG.findall(template.read_text())}
        self.assertGreater(len(named), 10)
        self.assertEqual(named - set(self.manifest), set())

    def test_pages_link_the_hashed_names(self):
        self.assertRegex(static('css/accounts.css'), r'^/static/css/accounts\.[0-9a-f]{12}\.css$')

    def test_css_references_are_rewritten(self):
        leaflet = (self.root / self.manifest['vendor/leaflet/leaflet.css']).read_text()
        self.assertRegex(leaflet, r'url\("?images/layers\.[0-9a-f]{12}\.png"?\)')

    def test_vendored_scripts_are_byte_for_byte_as_published(self):
        """Their source-map comments are left alone (config/storage.py), so the hashes checked at vendoring still hold."""
        for name in ('vendor/chartjs/chart.umd.min.js', 'vendor/leaflet/leaflet.js'):
            with self.subTest(name=name):
                self.assertEqual((self.root / self.manifest[name]).read_bytes(), (BASE / 'static' / name).read_bytes())


class GunicornTests(SimpleTestCase):
    def test_processes_with_threads_and_no_access_log(self):
        """Several processes need the shared cache (test_shared_cache.py); an access log would keep every address."""
        conf = runpy.run_path(str(BASE / 'deploy' / 'gunicorn.conf.py'))
        self.assertEqual((conf['workers'], conf['worker_class'], conf['threads']), (4, 'gthread', 4))
        self.assertIsNone(conf['accesslog'])
        self.assertEqual(conf['errorlog'], '-')

    def test_no_control_socket(self):
        """Gunicorn's control socket is created under $HOME, which is read-only in the container; nothing uses it."""
        conf = runpy.run_path(str(BASE / 'deploy' / 'gunicorn.conf.py'))
        self.assertIs(conf['control_socket_disable'], True)
