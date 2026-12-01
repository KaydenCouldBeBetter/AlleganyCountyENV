"""Markup that keeps pages usable by keyboard and screen reader (Phase 6, found with axe-core): a table's scrolling box
can be focused and has a name; a map with a name has a role that may carry one; map markers are at least 24 px
(WCAG 2.5.8)."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

TEMPLATES = Path(settings.BASE_DIR) / 'templates'


def tags(pattern):
    for path in TEMPLATES.rglob('*.html'):
        for tag in re.findall(pattern, path.read_text()):
            # {% ... %} may hold quotes and ">"; drop it before looking for attributes.
            yield path.relative_to(TEMPLATES).as_posix(), tag


class MarkupTests(SimpleTestCase):
    def test_every_scrolling_table_box_can_be_focused_and_has_a_name(self):
        found = list(tags(r'<div class="ae-table-wrap[^\n]*>'))
        self.assertGreater(len(found), 10)
        for name, tag in found:
            with self.subTest(template=name, tag=tag[:60]):
                self.assertIn('tabindex="0"', tag)
                self.assertIn('role="region"', tag)
                self.assertRegex(tag, r'aria-label(ledby)?="[^"]')

    def test_every_map_has_a_role_that_may_carry_its_name(self):
        found = list(tags(r'<div (?:id="county-map"|class="site-pin-map")[^\n]*(?:\n[^\n]*aria-label[^\n]*)?'))
        self.assertEqual(len(found), 5)
        for name, tag in found:
            with self.subTest(template=name):
                self.assertIn('role="region"', tag)
                self.assertIn('aria-label="', tag)

    def test_site_markers_are_at_least_24_pixels(self):
        script = (Path(settings.BASE_DIR) / 'static' / 'js' / 'county-map.js').read_text()
        width, height = map(int, re.search(r"className: 'site-marker'.*?iconSize: \[(\d+), (\d+)\]", script).groups())
        self.assertGreaterEqual(min(width, height), 24)
