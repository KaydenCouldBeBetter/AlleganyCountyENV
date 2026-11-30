"""Session 9 step 9: an Analyst's journey through Analyze with a real sign-in and CSRF enforced, on the A-02 fixture
(tests/pages/test_analyze_exceedances.py): from a shared link while signed out, through sign-in, a run with
provisional data, the export dialog's POST and the hub's record of both, to signing out.

The modules, not the classes, are imported: a TestCase class in this module's namespace would be collected and its
tests run again here (as tests/accounts/test_end_to_end.py does)."""
import csv
import io
from urllib.parse import quote

from django.test import Client

from tests.accounts import test_sign_in
from tests.pages import test_analyze_exceedances

from .test_analyze import FIPS


class AnalyzeJourneyTests(test_sign_in.AccountPageTestCase, test_analyze_exceedances.ExceedanceFixture):
    def test_an_analyst_follows_a_link_signs_in_runs_and_exports(self):
        link = f'/analyze/exceedances/?town={FIPS["Almond"]}&town={FIPS["Alfred"]}&provisional=1'
        # Signed out: the link goes to sign in, and back to the same filters afterwards.
        r = self.visit(link)
        self.assertEqual(r['Location'], f'/accounts/login/?next={quote(link, safe="/")}')
        r = self.sign_in(next=link)
        self.assertEqual((r.status_code, r['Location']), (302, link))

        page = self.visit(link).content.decode()
        self.assertIn('<a href="/analyze/" aria-current="page">Analyze</a>', page)
        self.assertIn('<b>4</b><span>exceedances</span>', page)     # Alfred's 2, Almond's mean and its provisional 265
        self.assertIn('<strong>Includes 1 provisional reading.</strong>', page)

        # The dialog's form, posted with its own CSRF token by a client that enforces CSRF like a browser.
        dialog = page[page.index('<dialog'):page.index('</dialog>')]
        token = test_sign_in.CSRF.search(dialog).group(1)
        fields = {'csrfmiddlewaretoken': token, 'town': [FIPS['Almond'], FIPS['Alfred']], 'provisional': '1'}
        strict = Client(enforce_csrf_checks=True)
        strict.cookies = self.browser.cookies
        self.as_web()
        self.assertEqual(strict.post('/analyze/exceedances/export/', {k: v for k, v in fields.items()
                                                                       if k != 'csrfmiddlewaretoken'}).status_code, 403)
        self.as_web()
        r = strict.post('/analyze/exceedances/export/', fields)
        self.assertEqual(r.status_code, 200)
        rows = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))
        self.assertEqual(sum(1 for row in rows if row and row[-5:-4] == ['provisional']), 1)

        hub = self.visit('/analyze/').content.decode()
        self.assertRegex(hub, r'Last run: Alfred and Almond, 2016–\d{4} · 4 results</a>')
        self.assertRegex(hub, r'<td>Exceedances</td><td>Alfred and Almond, 2016–\d{4}</td><td class="ae-num">4</td>')

        # A visit without the switch is validated data only again (D46), and signing out closes Analyze.
        self.assertIn('<b>3</b><span>exceedances</span>',
                      self.visit(link.replace('&provisional=1', '')).content.decode())
        self.as_web()
        self.browser.post('/accounts/logout/')
        self.assertEqual(self.visit('/analyze/').status_code, 302)
        self.assertNotIn('href="/analyze/"', self.visit('/').content.decode())
