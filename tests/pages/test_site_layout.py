"""The monitoring site page scrolled sideways on a phone: its column and panels are grids, and an automatic grid column
grows to fit a wide table instead of letting the table scroll in its own box. Only a browser can measure that, so this
guards the two rules that fix it."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class SitePageColumnsTests(SimpleTestCase):
    def test_the_column_and_its_panels_cannot_grow_past_the_screen(self):
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'site.css').read_text()
        for selector in ('.site-detail-main', '.site-detail-panel'):
            with self.subTest(selector=selector):
                rule = re.search(rf'^{re.escape(selector)} \{{([^}}]*)\}}', css, re.M).group(1)
                self.assertIn('grid-template-columns: minmax(0, 1fr);', rule)
