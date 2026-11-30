"""Analyze (A-01 to A-04): who may use it, the shared layout and the header link (docs/session-9-analyst-plan.md)."""
import re
from urllib.parse import quote

from django.db import connections

from .base import DB, PageTestCase
from .test_layout import nav_links

PAGES = {'/analyze/': 'Overview', '/analyze/exceedances/': 'Exceedances',
         '/analyze/proximity/': 'Proximity', '/analyze/trends/': 'Trends'}


def tabs(html):
    """(label, is_current) for each link in the Analysis tools tabs."""
    block = re.search(r'<nav class="ae-tabs" aria-label="Analysis tools">(.*?)</nav>', html, re.S).group(1)
    return [(text, 'aria-current="page"' in attrs) for attrs, text in re.findall(r'<a([^>]*)>([^<]*)</a>', block)]


class AnalyzeAccessTests(PageTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # A signed-in user in no group: registration never makes one, but an Admin could remove the last role.
        cur = connections[DB].cursor()
        cur.execute("INSERT INTO auth_user (password, is_superuser, username, first_name, last_name, email, is_staff, "
                    "is_active, date_joined) VALUES ('!', false, 'nora', '', '', 'nora@example.org', false, true, now()) "
                    "RETURNING id")
        cls.users = {**cls.users, 'nora': cur.fetchone()[0]}

    def test_signed_out_goes_to_sign_in_and_back_with_the_filters(self):
        path = '/analyze/exceedances/?town=9900101000&provisional=1'
        r = self.get(path)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r['Location'], f'/accounts/login/?next={quote(path, safe="/")}')

    def test_every_page_redirects_public(self):
        for path in PAGES:
            with self.subTest(path=path):
                r = self.get(path)
                self.assertEqual(r.status_code, 302)
                self.assertTrue(r['Location'].startswith('/accounts/login/?next='))

    def test_a_user_without_a_role_gets_403(self):
        for path in PAGES:
            with self.subTest(path=path):
                r = self.get(path, 'nora')
                self.assertContains(r, '<h1>You don’t have access to this page</h1>', status_code=403)

    def test_analysts_stewards_and_admins_get_in(self):
        for who in ('jordan', 'sam', 'kayden'):
            for path in PAGES:
                with self.subTest(who=who, path=path):
                    self.assertEqual(self.get(path, who).status_code, 200)


class AnalyzeLayoutTests(PageTestCase):
    def test_tabs_link_every_tool_and_mark_the_current_one(self):
        for path, current in PAGES.items():
            with self.subTest(path=path):
                html = self.get(path, 'jordan').content.decode()
                found = tabs(html)
                self.assertEqual([label for label, _ in found], list(PAGES.values()))
                self.assertEqual([label for label, is_current in found if is_current], [current])
                for href in PAGES:
                    self.assertIn(f'<a class="ae-tab" href="{href}"', html)

    def test_breadcrumb_title_and_disclaimer(self):
        html = self.get('/analyze/', 'jordan').content.decode()
        self.assertIn('<title>Analyze — Allegany Env Data</title>', html)
        self.assertIn('<li><span aria-current="page">Analyze</span></li>', html)
        html = self.get('/analyze/trends/', 'jordan').content.decode()
        self.assertIn('<title>Trends — Allegany Env Data</title>', html)
        self.assertIn('<li><a href="/analyze/">Analyze</a></li>', html)
        self.assertIn('<li><span aria-current="page">Trends</span></li>', html)
        self.assertIn('<h1>Trends</h1>', html)
        self.assertIn('Indicative only: shows proximity and screening comparisons, not cause. '
                      '<a href="/methods/">Read the methods</a>', html)


class AnalyzeHeaderTests(PageTestCase):
    def test_analyze_sits_between_towns_and_methods_for_analysts_and_above(self):
        for who in ('jordan', 'sam', 'kayden'):
            html = self.get('/', who).content.decode()
            for nav_class in ('ae-nav', 'ae-mobile-nav'):
                with self.subTest(who=who, nav=nav_class):
                    self.assertEqual([text for text, _ in nav_links(html, nav_class)][:4],
                                     ['Map', 'Towns', 'Analyze', 'Methods'])

    def test_no_analyze_link_for_public(self):
        html = self.get('/').content.decode()
        self.assertNotIn('href="/analyze/"', html)

    def test_analyze_is_current_on_every_analyze_page_only(self):
        for path in PAGES:
            html = self.get(path, 'jordan').content.decode()
            for nav_class in ('ae-nav', 'ae-mobile-nav'):
                with self.subTest(path=path, nav=nav_class):
                    current = [text for text, is_current in nav_links(html, nav_class) if is_current]
                    self.assertEqual(current, ['Analyze'])
        html = self.get('/methods/', 'jordan').content.decode()
        self.assertEqual([t for t, c in nav_links(html, 'ae-nav') if c], ['Methods'])
