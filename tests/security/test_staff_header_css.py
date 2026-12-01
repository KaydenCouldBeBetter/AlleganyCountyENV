"""Phase 6 finding F11: a signed-in name of about 40 characters (an email address) made the staff header, and the whole
page, wider than a phone, so the page needed a sideways scroll (WCAG 1.4.10). Only a browser can measure that, so this
guards the rule that fixes it."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase


class StaffHeaderNameTests(SimpleTestCase):
    def test_a_long_signed_in_name_can_wrap(self):
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'admin-theme.css').read_text()
        rule = re.search(r'^\.ae-admin #user-tools strong \{([^}]*)\}', css, re.M).group(1)
        self.assertIn('overflow-wrap: anywhere;', rule)
        self.assertIn('min-width: 0;', rule)
