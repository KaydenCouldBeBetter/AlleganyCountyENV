"""S-17 export log page (US-11): Admin-only, read-only, filterable by tool, role and date, safe to render."""
from django.db import connections

from .base import DB
from .staff_page import StaffPageCase

URL = '/staff/core/exportlog/'
HASH = 'ab' * 32


class ExportLogPageTests(StaffPageCase):
    url = URL

    def log(self, user, role, tool, filters, rows=3, days_ago=0):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_exportlog (user_id, role, exported_at, tool, filters, row_count, file_sha256) "
                    "VALUES (%s, %s, now() - make_interval(days => %s), %s, %s::jsonb, %s, %s) RETURNING id",
                    [self.users[user], role, days_ago, tool, filters, rows, HASH])
        return cur.fetchone()[0]

    def seed(self):
        self.log('jordan', 'analyst', 'exceedances', '{"label": "Almond, 2016-2026"}', rows=5, days_ago=3)
        self.log('sam', 'steward', 'proximity', '{"label": "5 km around Alfred gage"}', rows=70, days_ago=30)
        self.log('kayden', 'admin', 'trends', '{"label": "Wellsville gage, 2016-2025"}', rows=132)

    # --- access ------------------------------------------------------------------------------------------
    def test_admin_sees_every_users_exports(self):
        self.seed()
        r = self.get('kayden')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Export log')
        self.assertEqual(sorted(self.col(r, 'who')), ['jordan', 'kayden', 'sam'])

    def test_everyone_else_is_refused(self):
        self.seed()
        self.assertEqual(self.get(None).status_code, 302)
        for who in ('jordan', 'sam', 'casey'):
            with self.subTest(who=who):
                self.assertEqual(self.get(who).status_code, 403)

    def test_inactive_admin_is_refused(self):
        self.assertIn(self.get('pat').status_code, (302, 403))

    # --- read-only ---------------------------------------------------------------------------------------
    def test_no_add_change_or_delete_even_for_admin(self):
        pk = self.log('jordan', 'analyst', 'exceedances', '{}')
        self.assertEqual(self.get('kayden', f'{URL}add/').status_code, 403)
        self.assertEqual(self.get('kayden', f'{URL}{pk}/delete/').status_code, 403)
        detail = self.get('kayden', f'{URL}{pk}/change/')
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(detail, 'name="_save"')
        self.assertContains(detail, HASH)                     # the full checksum is on the detail page

    # --- columns -----------------------------------------------------------------------------------------
    def test_filters_in_words_and_short_checksum(self):
        self.seed()
        r = self.get('kayden', tool='proximity')
        self.assertEqual(self.col(r, 'filters_text'), ['5 km around Alfred gage'])
        self.assertEqual(self.col(r, 'checksum'), [HASH[:12]])
        self.assertEqual(self.col(r, 'row_count'), ['70'])

    def test_a_row_without_a_label_shows_its_json(self):
        self.log('jordan', 'analyst', 'compare', '{"towns": ["a", "b"]}')
        self.assertIn('towns', self.col(self.get('kayden'), 'filters_text')[0])

    def test_newest_first(self):
        self.seed()
        self.assertEqual(self.col(self.get('kayden'), 'who'), ['kayden', 'jordan', 'sam'])

    # --- filters -----------------------------------------------------------------------------------------
    def test_filter_by_tool_and_role(self):
        self.seed()
        self.assertEqual(self.col(self.get('kayden', tool__exact='trends'), 'who'), ['kayden'])
        self.assertEqual(self.col(self.get('kayden', role__exact='steward'), 'who'), ['sam'])

    def test_filter_by_date(self):
        self.seed()
        self.assertEqual(sorted(self.col(self.get('kayden', when='week'), 'who')), ['jordan', 'kayden'])
        self.assertEqual(self.col(self.get('kayden', when='today'), 'who'), ['kayden'])

    def test_search_by_user(self):
        self.seed()
        self.assertEqual(self.col(self.get('kayden', q='sam'), 'who'), ['sam'])

    # --- safe to render ----------------------------------------------------------------------------------
    def test_a_label_with_html_is_escaped(self):
        self.log('jordan', 'analyst', 'exceedances', '{"label": "<script>alert(1)</script>"}')
        r = self.get('kayden')
        self.assertNotContains(r, '<script>alert(1)</script>')
        self.assertContains(r, '&lt;script&gt;alert(1)&lt;/script&gt;')
