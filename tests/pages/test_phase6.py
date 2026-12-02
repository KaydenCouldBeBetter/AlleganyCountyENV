"""Phase 6 checks that no feature's own tests cover (docs/phase-6-testing.md): the role matrix across every page in
scope, CSRF on every form target, the disclaimer on pages that compare readings, the way from home to a town's status
(U1), what Public sees on the map pages (US-01), town densities (US-02) and the export log for every tool (US-11)."""
import csv
import io
import re

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client

from core.models import ExportLog
from tests.security.base import pass_second_step

from .base import DB
from .test_analyze_compare import ALFRED, ALMOND
from .test_analyze_trends import TrendFixture
from .test_saved import SavedCase

ROLES = (None, 'jordan', 'sam', 'kayden')          # Public, Analyst, Steward of Alfred, Admin
PUBLIC_PAGES = ('/', '/?view=table', '/towns/', '/towns.csv', f'/towns/{ALFRED}/', '/methods/', '/sources/',
                '/search/?q=al', '/accounts/password-reset/')
SIGNED_OUT_PAGES = ('/accounts/login/', '/accounts/register/')   # someone signed in is sent on
ANALYST_PAGES = ('/analyze/', '/analyze/exceedances/', '/analyze/proximity/', '/analyze/trends/', '/analyze/compare/',
                 '/saved/', '/watchlist/', '/accounts/profile/')
STEWARD_PAGES = ('/staff/', '/staff/core/site/', '/staff/core/site/add/', '/staff/core/importrun/')
IMPORT_ROLES = (None, 'jordan', 'sam', 'casey', 'kayden')   # Public, Analyst, Steward of Alfred, Steward of the county, Admin
ADMIN_PAGES = tuple(f'/staff/core/{model}/' for model in (
    'auditlog', 'exportlog', 'locality', 'datasource', 'unit', 'parameter', 'waterclass', 'standard', 'sitetype',
    'qualifier')) + ('/staff/auth/user/',)
DISCLAIMER = 'Indicative only: shows proximity and screening comparisons, not cause.'


class Phase6Case(TrendFixture, SavedCase):
    def status(self, who, path):
        return self.get(path, who).status_code


class RoleMatrixTests(Phase6Case):
    def test_every_page_by_every_role(self):
        sites = [f'/sites/{self.gage}/', f'/sites/{self.alfred_wq}/']
        expected = {path: (200, 200, 200, 200) for path in (*PUBLIC_PAGES, *sites)}
        expected.update({path: (302, 200, 200, 200) for path in ANALYST_PAGES})
        expected.update({path: (200, 302, 302, 302) for path in SIGNED_OUT_PAGES})
        expected.update({path: (302, 403, 200, 200) for path in STEWARD_PAGES})
        expected.update({path: (302, 403, 403, 200) for path in ADMIN_PAGES})
        for path, statuses in expected.items():
            for who, wanted in zip(ROLES, statuses):
                with self.subTest(path=path, who=who or 'public'):
                    self.assertEqual(self.status(who, path), wanted)

    def test_a_refused_page_sends_public_to_sign_in(self):
        for path in (*ANALYST_PAGES, *STEWARD_PAGES, *ADMIN_PAGES):
            with self.subTest(path=path):
                self.assertRegex(self.get(path, None)['Location'], r'^/(accounts|staff)/login/')


class ReadingPageTests(Phase6Case):
    """S-02 to S-06. The security fixtures: sam is Alfred's Steward; alfred_* readings are in Alfred and almond_* are
    not, with one validated (V), provisional (P) and rejected (R) each."""
    LIST = '/staff/core/observation/'

    def test_the_reading_pages_by_every_role(self):
        mine = self.obs['alfred_P']
        for path in (self.LIST, f'{self.LIST}add/', f'{self.LIST}{mine}/change/', f'{self.LIST}{mine}/history/'):
            for who, wanted in zip(ROLES, (302, 403, 200, 200)):
                with self.subTest(path=path, who=who or 'public'):
                    self.assertEqual(self.status(who, path), wanted)

    def test_another_towns_reading_for_a_steward(self):
        for key in ('almond_V', 'almond_P'):          # Sam may read these, not change them
            with self.subTest(reading=key):
                page = self.get(f'{self.LIST}{self.obs[key]}/change/', 'sam')
                self.assertEqual(page.status_code, 200)
                self.assertNotIn('name="_save"', page.content.decode())
                self.assertEqual(self.status('sam', f'{self.LIST}{self.obs[key]}/history/'), 403)
        self.assertEqual(self.status('sam', f'{self.LIST}{self.obs["almond_R"]}/change/'), 302)   # may not read it
        self.assertEqual(self.status('kayden', f'{self.LIST}{self.obs["almond_R"]}/change/'), 200)


class ImportPageTests(Phase6Case):
    """S-09 (US-13, role matrix row 9): Admins and Stewards assigned the whole county. sam has one town, so is refused."""
    def request(self, status):
        """A request in any state, with the columns that state must have (import_request_status_consistent)."""
        started, ended = status != 'waiting', status in ('succeeded', 'failed')
        run = self.sql(
            "INSERT INTO core_importrun (data_source_id, locality_id, run_by_id, started_at, finished_at, status, "
            "rows_added, rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) "
            "VALUES (%s, %s, %s, now(), now(), %s, 0, 0, 0, 0, '', '') RETURNING id",
            [self.source, self.county, self.kayden, status])[0][0] if ended else None
        return self.sql(
            'INSERT INTO core_importrequest (importer, locality_id, requested_by_id, status, started_at, finished_at, '
            "import_run_id) VALUES (%s, %s, %s, %s, CASE WHEN %s THEN now() END, CASE WHEN %s THEN now() END, %s) "
            'RETURNING id',
            ['wqp' if status == 'running' else 'usgs',      # one waiting or running request for each importer
             self.county, self.kayden, status, started, ended, run])[0][0]

    def test_the_import_pages_by_every_role(self):
        pages = {'/staff/imports/run/': (302, 403, 403, 200, 200)}
        for state in ('waiting', 'running', 'succeeded', 'failed'):
            pages[f'/staff/imports/{self.request(state)}/'] = (302, 403, 404, 200, 200)   # sam can't see a county request
        self.assertEqual(len(pages), 5)
        for path, wanted in pages.items():
            for who, status in zip(IMPORT_ROLES, wanted):
                with self.subTest(path=path, who=who or 'public'):
                    self.assertEqual(self.status(who, path), status)

    def test_the_staff_home_is_for_stewards_and_admins_only(self):
        for who, status in zip(IMPORT_ROLES, (302, 403, 200, 200, 200)):
            with self.subTest(who=who or 'public'):
                self.assertEqual(self.status(who, '/staff/'), status)

    def test_every_link_on_the_staff_home_works_for_the_role_that_sees_it(self):
        """A card or a menu entry that leads to a 403 or a 404 is a dead end on the page every Steward and Admin lands on."""
        for who in ('sam', 'casey', 'kayden'):
            html = self.get('/staff/', who).content.decode()
            links = sorted(set(re.findall(r'<a [^>]*href="(/[^"]*)"', html)) - {'/staff/logout/'})
            self.assertGreater(len(links), 5)
            for link in links:
                with self.subTest(who=who, link=link):
                    self.assertEqual(self.status(who, link.replace('&amp;', '&')), 200)


class CsrfTests(Phase6Case):
    def test_every_form_target_refuses_a_post_without_the_token(self):
        paths = ['/accounts/login/', '/accounts/logout/', '/accounts/register/', '/accounts/password-reset/',
                 '/accounts/verify/resend/', '/accounts/profile/', '/accounts/2fa/setup/', '/accounts/2fa/verify/',
                 '/saved/new/', '/saved/1/rename/', '/saved/1/delete/', '/watchlist/follow/', '/watchlist/1/unfollow/',
                 *(f'/analyze/{t}/export/' for t in ('exceedances', 'proximity', 'trends', 'compare')),
                 '/staff/core/site/add/', '/staff/core/unit/add/', '/staff/login/', '/staff/logout/',
                 '/staff/core/observation/add/', f'/staff/core/observation/{self.obs["alfred_P"]}/change/',
                 '/staff/core/observation/review/validate/', '/staff/core/observation/review/reject/',
                 '/staff/imports/run/']
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client(enforce_csrf_checks=True)
        user = get_user_model().objects.using(DB).get(pk=self.kayden)
        client.force_login(user)
        pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(client.post(path, {'name': 'x'}).status_code, 403)


class DisclaimerTests(Phase6Case):
    def test_pages_that_compare_or_locate_say_it_is_indicative_and_link_the_methods(self):
        well = self.sql("SELECT id FROM core_site WHERE name = 'Well A0'")[0][0]
        pages = ['/', f'/towns/{ALFRED}/', f'/sites/{self.gage}/', f'/sites/{well}/', '/analyze/',
                 '/analyze/exceedances/', '/analyze/proximity/', '/analyze/trends/',
                 f'/analyze/compare/?town={ALFRED}&town={ALMOND}']
        for path in pages:
            with self.subTest(path=path):
                main = self.get(path, 'jordan').content.decode().split('<main', 1)[1].split('</main>', 1)[0]
                self.assertIn(DISCLAIMER, main)
                self.assertIn('href="/methods/', main)

    def test_every_page_has_the_footers_disclaimer_and_methods_link(self):
        """The Towns list and the Watchlist have no box of their own: this is what they have."""
        for path in ('/towns/', '/watchlist/', '/saved/', '/sources/'):
            with self.subTest(path=path):
                footer = self.get(path, 'jordan').content.decode().split('<footer', 1)[1]
                self.assertIn('screening comparisons, not regulatory determinations, and never show cause', footer)
                self.assertIn('<a href="/methods/">Methods and disclaimer</a>', footer)


class PublicTests(Phase6Case):
    def test_home_to_a_towns_status_in_two_clicks_without_a_script(self):
        """U1 (at most 3): home -> Table view -> the town, whose page has the latest status."""
        home = self.get('/').content.decode()
        table_url = re.search(r'href="(\?view=table[^"]*)"', home).group(1)
        table = self.get('/' + table_url).content.decode()
        self.assertIn(f'href="/towns/{ALFRED}/"', table)
        self.assertIn('Latest monitoring status', self.get(f'/towns/{ALFRED}/').content.decode())

    def test_the_map_pages_give_public_no_unvalidated_value(self):
        self.sql("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                 "entered_by_id, status, reject_reason) VALUES (%s, %s, now(), 7777.25, %s, %s, 'provisional', ''), "
                 "(%s, %s, now() - interval '1 day', 8888.25, %s, %s, 'rejected', 'bad')",
                 [self.alfred_wq, self.cl, self.source, self.sam] * 2)
        for path in ('/', '/?view=table', '/towns/', '/towns.csv', f'/towns/{ALFRED}/', f'/sites/{self.alfred_wq}/',
                     f'/sites/{self.alfred_wq}/?provisional=1', '/search/?q=al'):
            with self.subTest(path=path):
                html = self.get(path).content.decode('utf-8-sig')
                for value in ('7777', '7,777', '8888', '8,888'):
                    self.assertNotIn(value, html)

    def test_a_town_gives_each_pressures_count_and_density(self):
        html = self.get(f'/towns/{ALFRED}/').content.decode()   # 3 wells on 100 km²
        self.assertRegex(html, r'(?s)<span>Oil and gas wells</span>.*?<b>3</b>\s*<span>0\.03 per km²</span>')


class ExportLogTests(Phase6Case):
    def test_every_tool_logs_its_export_and_credits_the_source(self):
        tools = {'exceedances': {}, 'proximity': {'from': 'town', 'town': ALFRED, 'km': '25', 'type': 'oil_gas_well'},
                 'trends': {'series': self.series}, 'compare': {'town': [ALFRED, ALMOND]}}
        for tool, filters in tools.items():
            with self.subTest(tool=tool):
                response = self.client_as('jordan').post(f'/analyze/{tool}/export/', filters)
                self.assertEqual(response.status_code, 200)
                rows = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
                self.assertTrue(any(row and row[0].startswith('# Source: ') for row in rows))
                header = next(row for row in rows if row and not row[0].startswith('#'))
                self.assertIn('source', header)
                self.assertIn('retrieved', header)
                connections[DB].cursor().execute('RESET ROLE')
                log = ExportLog.objects.using(DB).order_by('-pk').first()
                self.assertEqual((log.tool, log.user_id), (tool, self.jordan))
        self.assertEqual(ExportLog.objects.using(DB).count(), 4)
