"""Analyze (A-01 to A-04): who may use it, the shared layout and the header link (docs/session-9-analyst-plan.md)."""
import json
import re
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client, RequestFactory

from tests.security.base import pass_second_step
from web.analyze_views import LAST_RUN_KEY, remember_run

from .base import DB, PageTestCase
from .test_layout import buttons, nav_links

PAGES = {'/analyze/': 'Overview', '/analyze/exceedances/': 'Exceedances',
         '/analyze/proximity/': 'Proximity', '/analyze/trends/': 'Trends',
         '/analyze/compare/': 'Compare towns'}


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


class AnalyzeHubTests(PageTestCase):
    def get_with_session(self, path, who, data):
        """GET `path` as `who` with `data` already in their session (the hub's "Last run" lives there, Q2)."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client()
        user = get_user_model().objects.using(DB).get(pk=self.users[who])
        client.force_login(user)
        pass_second_step(client, user)
        session = client.session
        session.update(data)
        session.save()
        cur.execute('SET LOCAL ROLE envdb_web')
        return client.get(path)

    def add_export(self, who, when, tool='exceedances', label='Alfred · 2016–2026 · validated only', rows=3):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        role = {'jordan': 'analyst', 'sam': 'steward', 'kayden': 'admin'}[who]
        cur.execute("INSERT INTO core_exportlog (user_id, role, exported_at, tool, filters, row_count, file_sha256) "
                    "VALUES (%s, %s, %s, %s, %s, %s, repeat('0', 64))",
                    [self.users[who], role, when, tool, json.dumps({'label': label}), rows])

    def test_a_card_per_tool_with_its_button(self):
        html = self.get('/analyze/', 'jordan').content.decode()
        self.assertEqual(re.findall(r'<h2 id="tool-[a-z]+" class="site-tool-title">([^<]+)</h2>', html),
                         ['Exceedances', 'Proximity', 'Trends', 'Compare towns'])
        self.assertEqual(buttons(html), [('/analyze/exceedances/', 'Open exceedances'),
                                         ('/analyze/proximity/', 'Open proximity'),
                                         ('/analyze/trends/', 'Open trends'),
                                         ('/analyze/compare/', 'Open compare towns')])
        self.assertEqual(html.count('<p class="ae-caption">Not run yet</p>'), 4)

    def test_last_run_comes_from_the_session_and_links_back(self):
        runs = {'exceedances': {'label': 'Wellsville and Scio, 2016–2026', 'count': 31,
                                'query': 'town=9900101000&from=2016-01-01'},
                'proximity': {'label': '5 km around Alfred gage', 'count': 1, 'query': 'site=1&km=5'},
                'trends': {'label': 'Alfred gage', 'count': 0, 'query': ''},
                'compare': {'label': 'Spills · Alfred and Almond', 'count': 2, 'query': 'town=1&town=2'}}
        html = self.get_with_session('/analyze/', 'jordan', {LAST_RUN_KEY: runs}).content.decode()
        self.assertIn('<a href="/analyze/exceedances/?town=9900101000&amp;from=2016-01-01">'
                      'Last run: Wellsville and Scio, 2016–2026 · 31 results</a>', html)
        self.assertIn('<a href="/analyze/proximity/?site=1&amp;km=5">Last run: 5 km around Alfred gage · 1 result</a>', html)
        self.assertIn('<a href="/analyze/trends/">Last run: Alfred gage · no results</a>', html)
        self.assertNotIn('Not run yet', html)

    def test_remember_run_keeps_the_query_string(self):
        request = RequestFactory().get('/analyze/exceedances/', {'town': ['1', '2'], 'provisional': '1'})
        request.session = {}
        remember_run(request, 'exceedances', 'Alfred and Almond, 2016–2026', 4)
        remember_run(request, 'trends', 'Alfred gage', 2)
        self.assertEqual(request.session[LAST_RUN_KEY]['exceedances'],
                         {'label': 'Alfred and Almond, 2016–2026', 'count': 4, 'query': 'town=1&town=2&provisional=1'})
        self.assertEqual(set(request.session[LAST_RUN_KEY]), {'exceedances', 'trends'})

    def test_no_exports_yet(self):
        html = self.get('/analyze/', 'jordan').content.decode()
        self.assertIn('You haven’t exported anything yet.', html)
        self.assertNotIn('<table', html)

    def test_recent_exports_newest_five_in_eastern_time(self):
        for day in range(1, 7):  # six exports; the oldest is left out
            self.add_export('jordan', f'2026-10-0{day} 18:02+00', label=f'Export {day}', rows=day)
        html = self.get('/analyze/', 'jordan').content.decode()
        self.assertIn('<caption>Your recent exports (logged)</caption>', html)
        self.assertEqual(re.findall(r'<td>Exceedances</td><td>(Export \d)</td>', html),
                         ['Export 6', 'Export 5', 'Export 4', 'Export 3', 'Export 2'])
        self.assertIn('<td class="ae-tnum">2026-10-06 14:02</td>', html)  # 18:02 UTC is 14:02 in New York (EDT)

    def test_only_your_own_exports_even_for_an_admin(self):
        # RLS lets an Admin read every export (0009); "Your recent exports" must still show only theirs.
        self.add_export('jordan', '2026-10-01 12:00+00', label='Jordan’s export')
        self.add_export('sam', '2026-10-02 12:00+00', tool='proximity', label='Sam’s export')
        for who, expected in [('jordan', ['Jordan’s export']), ('sam', ['Sam’s export']), ('kayden', [])]:
            with self.subTest(who=who):
                html = self.get('/analyze/', who).content.decode()
                self.assertEqual(re.findall(r'<td>(?:Exceedances|Proximity)</td><td>([^<]*)</td>', html), expected)

    def test_export_labels_are_escaped(self):
        self.add_export('jordan', '2026-10-01 12:00+00', label='<b>Alfred</b>')
        html = self.get('/analyze/', 'jordan').content.decode()
        self.assertIn('<td>&lt;b&gt;Alfred&lt;/b&gt;</td>', html)


FIPS = {'Alfred': '9900101000', 'Almond': '9900102000', 'Wellsville': '9900103000'}  # tests/security/base.py


class TownPickerTests(PageTestCase):
    """Spotlight pick mode without JavaScript: the checkboxes are what the form submits (spotlight-pick.js only
    checks and unchecks them, so the URL is the same either way; checked in headless Chrome, step 3)."""
    def html(self, query=''):
        return self.get(f'/analyze/exceedances/{query}', 'jordan').content.decode()

    def test_a_checkbox_per_town_in_name_order(self):
        html = self.html()
        self.assertEqual(re.findall(r'<input class="ae-checkbox" type="checkbox" name="town" value="(\d+)"', html),
                         [FIPS['Alfred'], FIPS['Almond'], FIPS['Wellsville']])
        self.assertIn('<legend>Towns</legend>', html)
        self.assertIn('Up to 5 towns. None chosen means the whole county.', html)
        self.assertNotIn(' checked>', html)

    def test_the_towns_in_the_url_are_checked(self):
        html = self.html(f'?town={FIPS["Almond"]}&town={FIPS["Wellsville"]}')
        checked = re.findall(r'value="(\d+)" data-caption="Town" checked>', html)
        self.assertEqual(checked, [FIPS['Almond'], FIPS['Wellsville']])

    def test_the_combobox_starts_hidden_and_submits_nothing(self):
        html = self.html()
        self.assertIn('<div class="ae-spot site-pick-js" hidden>', html)
        field = re.search(r'<input id="pick-town"[^>]*>', html, re.S).group(0)
        self.assertNotIn('name=', field)
        self.assertIn('role="combobox"', field)
        self.assertIn('aria-controls="pick-town-list"', field)

    def test_the_script_is_loaded_only_where_a_picker_is(self):
        self.assertIn('/static/js/spotlight-pick.js', self.html())
        self.assertNotIn('/static/js/spotlight-pick.js', self.get('/analyze/', 'jordan').content.decode())

    def test_form_is_a_get_to_the_same_page(self):
        self.assertIn('<form class="ae-filterbar site-tool-form" method="get" action="/analyze/exceedances/">',
                      self.html())
