"""Harness for the staff-site page tests: requests run on the rolled-back superuser connection acting as
envdb_web, so row-level security applies exactly as in production (first written for the S-16 audit log page)."""
import re

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client, override_settings

from .base import DB, SecurityTestCase, pass_second_step


@override_settings(ALLOWED_HOSTS=['testserver'])
class StaffPageCase(SecurityTestCase):
    """Base class: sign in as a fixture user and read a staff page. Subclasses set `url`."""
    url = None

    def setUp(self):
        self._orig = connections['default']
        connections['default'] = connections[DB]
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        # No is_staff anywhere: the staff site admits by database role (accounts/staff.py), and what a user may do is
        # decided by groups and RLS.
        cur.execute("DELETE FROM audit.audit_log WHERE false")  # no-op: documents that the log is never cleaned here

    def tearDown(self):
        connections[DB].cursor().execute('RESET ROLE')
        connections['default'] = self._orig

    # --- helpers -----------------------------------------------------------------------------------------
    def client_for(self, who):
        c = Client()
        if who:
            connections[DB].cursor().execute('RESET ROLE')  # the fixture writer gives an Admin their second step
            user = get_user_model().objects.using(DB).get(pk=self.users[who])
            c.force_login(user)
            pass_second_step(c, user)
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        return c

    def get(self, who, path=None, **params):
        return self.client_for(who).get(path or self.url, params)

    def post(self, who, path, data):
        return self.client_for(who).post(path, data)

    @staticmethod
    def rows(response):
        """Just the results table: the filter sidebar lists every table and user name, so whole-page checks prove nothing."""
        html = response.content.decode()
        start = html.find('id="result_list"')
        return html[start:html.find('</table>', start)] if start != -1 else ''

    def col(self, response, name):
        """Text of one column (e.g. 'who', 'action_code', 'table_code') for every result row."""
        cells = re.findall(rf'class="field-{name}[^"]*"[^>]*>(.*?)</t[dh]>', self.rows(response), re.S)
        return [re.sub(r'<[^>]+>', '', c).strip() for c in cells]

    def assertInRows(self, text, response):
        self.assertIn(text, self.rows(response))

    def assertNotInRows(self, text, response):
        self.assertTrue(self.rows(response), 'no results table on the page')
        self.assertNotIn(text, self.rows(response))
