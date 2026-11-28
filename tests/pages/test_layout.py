"""G-01 header and footer, page routes, and G-10 error pages (templates/base.html, includes/, 403/404/500)."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.db import connections
from django.template.loader import get_template
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.views.defaults import permission_denied

from .base import DB, PageTestCase

ALFRED = '/towns/9900101000/'
# Every page in this batch and the nav item it marks as current.
PAGES = {'/': 'Map', '/towns/': 'Towns', ALFRED: 'Towns', '/methods/': 'Methods'}


def nav_links(html, nav_class):
    """(text, is_current) for each link inside <nav class="nav_class">."""
    block = re.search(rf'<nav class="{nav_class}"[^>]*>(.*?)</nav>', html, re.S).group(1)
    return [(text, 'aria-current="page"' in attrs) for attrs, text in re.findall(r'<a([^>]*)>([^<]*)</a>', block)]


def buttons(html):
    """(href, label) of each ae-btn link, in page order."""
    return re.findall(r'<a class="ae-btn [^"]*" href="([^"]*)">([^<]*)</a>', html)


class HeaderTests(PageTestCase):
    def test_every_page_renders_for_public(self):
        for path in PAGES:
            with self.subTest(path=path):
                self.assertEqual(self.get(path).status_code, 200)

    def test_nav_order_is_fixed_and_marks_the_current_page(self):
        # WCAG 3.2.3: same order on every page, in the bar and in the phone menu. The phone menu ends with the
        # account items, which for Public are Sign in and Register (the bar shows them among the tools instead).
        expected = {'ae-nav': ['Map', 'Towns', 'Methods'], 'ae-mobile-nav': ['Map', 'Towns', 'Methods', 'Sign in', 'Register']}
        for path, current in PAGES.items():
            html = self.get(path).content.decode()
            for nav_class in ('ae-nav', 'ae-mobile-nav'):
                with self.subTest(path=path, nav=nav_class):
                    links = nav_links(html, nav_class)
                    self.assertEqual([text for text, _ in links], expected[nav_class])
                    self.assertEqual([text for text, is_current in links if is_current], [current])

    def test_skip_link_is_the_first_link_and_targets_main(self):
        html = self.get('/').content.decode()
        first_link = re.search(r'<a [^>]*>', html[html.index('<body'):]).group(0)
        self.assertIn('class="ae-skip"', first_link)
        self.assertIn('href="#main"', first_link)
        self.assertIn('<main id="main" tabindex="-1">', html)

    def test_phone_menu_starts_closed(self):
        html = self.get('/').content.decode()
        self.assertIn('aria-expanded="false" aria-controls="mobile-nav"', html)
        self.assertRegex(html, r'<nav class="ae-mobile-nav" id="mobile-nav" aria-label="Main" hidden>')

    def test_staff_link_only_for_stewards_and_admins(self):
        for who, shown in [(None, False), ('jordan', False), ('sam', True), ('kayden', True)]:
            with self.subTest(who=who):
                html = self.get('/', who).content.decode()
                self.assertEqual('class="ae-staff-link' in html, shown)         # header bar
                self.assertEqual('<a href="/staff/">Staff</a>' in html, shown)  # phone menu

    def test_register_link_only_for_signed_out_visitors(self):
        html = self.get('/').content.decode()
        self.assertIn('<a href="/accounts/register/" class="ae-btn ae-btn--onbrand ae-btn--sm ae-hide-sm">Register</a>', html)
        mobile = nav_links(html, 'ae-mobile-nav')
        self.assertIn(('Register', False), mobile)
        for who in ('jordan', 'sam'):
            with self.subTest(who=who):
                html = self.get('/', who).content.decode()
                self.assertNotIn('/accounts/register/', html.split('<main', 1)[0])

    def test_the_sign_in_and_register_pages_hide_only_their_own_link(self):
        register_html = self.get('/accounts/register/').content.decode()
        before_main = register_html.split('<main', 1)[0]
        self.assertIn('href="/accounts/login/?next=', before_main)
        self.assertNotIn('<a href="/accounts/register/" class="ae-btn ae-btn--onbrand ae-btn--sm ae-hide-sm">Register</a>', before_main)
        self.assertNotIn('<a href="/accounts/register/">Register</a>', before_main)
        login_html = self.get('/accounts/login/').content.decode()
        before_main = login_html.split('<main', 1)[0]
        self.assertIn('<a href="/accounts/register/" class="ae-btn ae-btn--onbrand ae-btn--sm ae-hide-sm">Register</a>', before_main)
        self.assertNotIn('href="/accounts/login/?next=', before_main)


class FooterTests(PageTestCase):
    def test_footer_lists_sources_from_the_database(self):
        footer = self.get('/').content.decode().split('<footer', 1)[1]
        self.assertIn('<li>Test source</li>', footer)  # no home_url: plain text, no empty link
        self.assertIn('<a href="https://api.waterdata.usgs.gov">USGS Water Data APIs</a>', footer)  # seeded by 0010
        self.assertIn('<a href="/methods/">Methods and disclaimer</a>', footer)


class TownPageTests(PageTestCase):
    def test_town_page_shows_name_county_fips_and_disclaimer(self):
        r = self.get(ALFRED)
        self.assertContains(r, '<title>Town of Alfred — Allegany Env Data</title>')
        self.assertContains(r, '<h1>Town of Alfred</h1>')
        self.assertContains(r, '<span aria-current="page">Town of Alfred</span>')  # breadcrumb
        self.assertContains(r, '<span>Test County, NY</span>')
        self.assertContains(r, '<span class="ae-code">99001-01000</span>')
        self.assertNotContains(r, 'km² land area')  # fixture town has no area: line left out, not "None km²"
        self.assertContains(r, 'Indicative only: shows proximity and screening comparisons, not cause. '
                               '<a href="/methods/">Read the methods</a>')

    def test_town_list_links_every_town(self):
        r = self.get('/towns/')
        self.assertContains(r, f'<a href="{ALFRED}">Alfred</a>')  # rich table (includes/town_table.html)


class ErrorPageTests(PageTestCase):
    def test_anything_but_a_town_is_a_404_with_our_page(self):
        # County FIPS, not digits, unknown town, unknown path.
        for path in ('/towns/99001/', '/towns/abc/', '/towns/0000000000/', '/no-such-page/'):
            with self.subTest(path=path):
                r = self.get(path)
                self.assertContains(r, '<h1>We can’t find that page</h1>', status_code=404)
                self.assertEqual(buttons(r.content.decode()), [('/', 'Go to the map'), ('/towns/', 'All towns')])

    def render_403(self, who):
        request = RequestFactory().get('/somewhere/')
        request.user = get_user_model().objects.using(DB).get(pk=self.users[who]) if who else AnonymousUser()
        self.act_as(who)  # envdb_web with app.user_id, so staff_role can read the user's groups under RLS
        return permission_denied(request, PermissionDenied())

    def test_403_sends_staff_to_staff_home_and_everyone_else_to_the_map(self):
        for who, expected in [(None, [('/', 'Go to the map')]),
                              ('jordan', [('/', 'Go to the map')]),
                              ('sam', [('/staff/', 'Go to staff home'), ('/', 'Go to the map')])]:
            with self.subTest(who=who):
                r = self.render_403(who)
                self.assertEqual(r.status_code, 403)
                html = r.content.decode()
                self.assertIn('<h1>You don’t have access to this page</h1>', html)
                self.assertEqual(buttons(html), expected)

    def test_500_renders_without_context_or_database(self):
        # Django renders 500.html with no context; the error may be an aborted transaction.
        with CaptureQueriesContext(connections[DB]) as queries:
            html = get_template('500.html').render()
        self.assertEqual(len(queries), 0)
        self.assertIn('<h1>Something went wrong on our side</h1>', html)
        self.assertNotIn('<footer', html)
        self.assertEqual(buttons(html), [('/', 'Go to the map')])
