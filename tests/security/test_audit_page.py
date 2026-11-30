"""S-16 audit log page (US-22): Admin-only, read-only, filterable, safe to render.

Same harness as test_middleware: requests run on the rolled-back superuser connection acting as envdb_web,
so RLS applies exactly as in production.
"""
import re

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client, override_settings

from .base import DB, SecurityTestCase, pass_second_step

URL = '/staff/core/auditlog/'


@override_settings(ALLOWED_HOSTS=['testserver'])
class AuditPageTests(SecurityTestCase):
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
    def get(self, who, path=URL, **params):
        c = Client()
        if who:
            connections[DB].cursor().execute('RESET ROLE')  # the fixture writer gives an Admin their second step
            user = get_user_model().objects.using(DB).get(pk=self.users[who])
            c.force_login(user)
            pass_second_step(c, user)
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        return c.get(path, params)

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

    def audit_ids_marker(self):
        """Create two distinguishable audit entries: Sam corrects an observation, Kayden edits a parameter."""
        self.q('sam', 'UPDATE core_observation SET value = 9 WHERE id = %s', [self.obs['alfred_V']])
        self.q('kayden', 'UPDATE core_parameter SET plausible_max = 30')

    # --- access ------------------------------------------------------------------------------------------
    def test_admin_can_open_the_page(self):
        self.audit_ids_marker()
        r = self.get('kayden')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Audit log')
        self.assertInRows('core_observation', r)

    def test_everyone_else_is_refused(self):
        self.assertEqual(self.get(None).status_code, 302)           # anonymous: sign-in page
        for who in ('jordan', 'sam', 'casey'):                       # Analyst, Stewards: signed in, not Admin
            with self.subTest(who=who):
                self.assertEqual(self.get(who).status_code, 403)

    def test_inactive_admin_is_refused(self):
        self.assertIn(self.get('pat').status_code, (302, 403))

    def test_page_shows_staff_chrome(self):
        r = self.get('kayden')
        self.assertContains(r, 'ae ae-admin')
        self.assertContains(r, 'css/bundle.css')
        self.assertContains(r, '<span>Admin</span>', html=True)

    # --- read-only ---------------------------------------------------------------------------------------
    def test_no_add_change_or_delete_even_for_admin(self):
        self.audit_ids_marker()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute('SELECT min(id) FROM audit.audit_log')
        pk = cur.fetchone()[0]
        self.assertEqual(self.get('kayden', f'{URL}add/').status_code, 403)
        self.assertEqual(self.get('kayden', f'{URL}{pk}/delete/').status_code, 403)
        c = Client()
        kayden = get_user_model().objects.using(DB).get(pk=self.kayden)
        c.force_login(kayden)
        pass_second_step(c, kayden)
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        self.assertEqual(c.post(f'{URL}{pk}/change/', {'db_role': 'x'}).status_code, 403)
        self.assertEqual(self.get('kayden', f'{URL}{pk}/change/').status_code, 200)   # view-only detail page
        self.assertNotContains(self.get('kayden', f'{URL}{pk}/change/'), 'name="_save"')

    # --- filters -----------------------------------------------------------------------------------------
    def test_filter_by_user(self):
        self.audit_ids_marker()
        sam = self.get('kayden', user=str(self.sam))
        self.assertEqual(set(self.col(sam, 'who')), {'sam'})
        self.assertIn('core_observation', self.col(sam, 'table_code'))

    def test_filter_system_entries(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("UPDATE core_parameter SET plausible_max = 31")     # superuser: no app user, so user_id is NULL
        self.q('sam', 'UPDATE core_observation SET value = 9 WHERE id = %s', [self.obs['alfred_V']])
        who = self.col(self.get('kayden', user='system'), 'who')
        self.assertTrue(who)
        self.assertTrue(all(w.startswith('system (') for w in who), who)

    def test_filter_by_action_and_table(self):
        self.audit_ids_marker()
        self.q('kayden', "INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s,%s)", [self.jordan, self.groups['Steward']])
        inserts = self.get('kayden', action='INSERT')
        self.assertEqual(set(self.col(inserts, 'action_code')), {'insert'})
        self.assertIn('auth_user_groups', self.col(inserts, 'table_code'))
        params = self.get('kayden', table='core_parameter')
        self.assertEqual(set(self.col(params, 'table_code')), {'core_parameter'})
        self.assertIn('update', self.col(params, 'action_code'))

    def test_unknown_filter_values_do_nothing_harmful(self):
        self.audit_ids_marker()
        for params in ({'action': "x' OR 1=1"}, {'table': 'pg_shadow'}, {'user': "1; DROP TABLE x"}, {'when': 'never'}):
            with self.subTest(params=params):
                self.assertIn(self.get('kayden', **params).status_code, (200, 302))

    def test_filter_by_date(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO audit.audit_log (occurred_at, db_role, table_name, row_pk, action, new_row) "
                    "VALUES (now() - interval '30 days', 'envdb_import', 'core_unit', 'old-777', 'INSERT', '{\"name\": \"old\"}')")
        self.q('kayden', 'UPDATE core_parameter SET plausible_max = 30')
        # The test database keeps committed audit rows from migrations (e.g. 0013's seed), so ids run into the tens of
        # thousands and a 30-day-old row can fall off the first page of 50. Hence: find the old row by its id (not by
        # scanning page 1), give it an id no real row has, and compare Row cells exactly (a substring '777' also
        # matched links such as /auditlog/44777/).
        self.assertEqual(self.col(self.get('kayden', q='old-777'), 'row_code'), ['old-777'])
        today = self.get('kayden', when='today')
        self.assertInRows('core_parameter', today)
        for when, response in (('today', today), ('week', self.get('kayden', when='week'))):
            with self.subTest(when=when):
                self.assertTrue(self.col(response, 'row_code'), 'no result rows')
                self.assertNotIn('old-777', self.col(response, 'row_code'))

    def test_search_by_row_id(self):
        self.audit_ids_marker()
        r = self.get('kayden', q=str(self.obs['alfred_V']))
        self.assertInRows('core_observation', r)
        self.assertNotInRows('core_parameter', r)

    # --- content -----------------------------------------------------------------------------------------
    def test_update_shows_old_and_new_value(self):
        self.q('sam', 'UPDATE core_observation SET value = 9 WHERE id = %s', [self.obs['alfred_V']])
        r = self.get('kayden', table='core_observation', action='UPDATE')
        self.assertInRows('value: 5.0', r)
        self.assertInRows('value: 9.0', r)
        self.assertInRows('sam', r)

    def test_password_is_never_shown(self):
        self.q('kayden', "UPDATE auth_user SET first_name = 'Jo' WHERE id = %s", [self.jordan])
        r = self.get('kayden', table='auth_user')
        self.assertInRows('first_name: Jo', r)
        self.assertNotInRows('password', r)

    def test_audited_values_are_escaped(self):
        self.q('kayden', "UPDATE core_datasource SET name = '<script>alert(1)</script>' WHERE id = %s", [self.source])
        r = self.get('kayden', table='core_datasource')
        self.assertNotInRows('<script>alert(1)', r)
        self.assertInRows('&lt;script&gt;alert(1)', r)

    def test_detail_page_lists_every_changed_field(self):
        self.q('sam', "UPDATE core_observation SET status = 'rejected', reject_reason = 'spike' WHERE id = %s", [self.obs['alfred_P']])
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT max(id) FROM audit.audit_log WHERE table_name = 'core_observation'")
        r = self.get('kayden', f'{URL}{cur.fetchone()[0]}/change/')
        for text in ('status', 'provisional', 'rejected', 'reject_reason', 'spike'):
            self.assertContains(r, text)

    def test_query_count_does_not_grow_with_rows(self):
        from django.test.utils import CaptureQueriesContext
        self.audit_ids_marker()
        self.get('kayden')  # once first: the test helper gives the Admin fixture its authenticator on the first visit
        with CaptureQueriesContext(connections[DB]) as few:
            self.get('kayden')
        for i in range(12):
            self.q('kayden', 'UPDATE core_parameter SET plausible_max = %s', [31 + i])
        with CaptureQueriesContext(connections[DB]) as many:
            self.get('kayden')
        self.assertEqual(len(few), len(many))
