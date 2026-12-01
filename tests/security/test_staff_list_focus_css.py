"""Phase 6 finding F12: tabbing to a link in a staff list's wide table left it mostly hidden. The table's frame scrolls
sideways, but a browser scrolls a focused link into view only when none of it shows, and a few pixels often did (the
last sort link on Import runs showed 3 of 111 px, behind the filter column). Space kept at the frame's edges makes it
scroll. Only a browser can measure that, so this guards the rule (WCAG 2.4.7, 2.4.11)."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class StaffListFocusTests(SimpleTestCase):
    def test_a_focused_link_is_scrolled_clear_of_the_frames_edges(self):
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'admin-theme.css').read_text()
        rule = re.search(r'^\.ae-admin \.results \{([^}]*)\}', css, re.M).group(1)
        self.assertRegex(rule, r'scroll-padding-inline: [1-9]')
