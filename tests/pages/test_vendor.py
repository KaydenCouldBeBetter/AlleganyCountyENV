"""Vendored front-end libraries (static/vendor/*) are copied unchanged from their release: each file listed with a
SHA-256 in its folder's README must still match it, so an accidental edit or a half-done update fails here."""
import hashlib
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

VENDOR = Path(settings.BASE_DIR) / 'static' / 'vendor'
ROW = re.compile(r'^\| `([^`]+)` \| `([0-9a-f]{64})` \|$', re.MULTILINE)   # | `file` | `sha256 hex` |


class VendoredFileTests(SimpleTestCase):
    def test_listed_files_match_their_readme_hashes(self):
        checked = []
        for readme in sorted(VENDOR.glob('*/README.md')):
            for name, expected in ROW.findall(readme.read_text()):
                path = readme.parent / name
                with self.subTest(file=str(path.relative_to(VENDOR))):
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected)
                checked.append(name)
        self.assertIn('chart.umd.min.js', checked)   # the table was found at all

    def test_chartjs_is_the_version_its_readme_names(self):
        script = (VENDOR / 'chartjs' / 'chart.umd.min.js').read_text()
        self.assertTrue(script.startswith('/*!\n * Chart.js v4.6.1\n'))
        self.assertIn('# Chart.js 4.6.1 (vendored)', (VENDOR / 'chartjs' / 'README.md').read_text())
