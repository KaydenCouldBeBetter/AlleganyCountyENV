"""A NUL character (%00) in a URL or form: the database refuses it, so it must never reach a query. Each of these was a
500 (found in review of #17 and #20)."""
from django.db import connections

from core.models import ExportLog

from .base import DB
from .test_analyze_compare import ALFRED, ALMOND
from .test_analyze_trends import TrendFixture
from .test_saved import SavedCase

NAME_ERROR = 'The name contains a character that can’t be saved.'


class TownPathTests(SavedCase):
    def test_a_town_address_with_a_nul_is_not_found(self):
        for path in ('/towns/%00/', f'/towns/{ALFRED}%00/'):
            for who in (None, 'jordan'):
                with self.subTest(path=path, who=who):
                    self.assertEqual(self.get(path, who).status_code, 404)

    def test_a_name_with_a_nul_is_explained(self):
        for name in ('a\x00b', '\x00'):
            with self.subTest(name=repr(name)):
                self.assertIn(NAME_ERROR, self.save(name).content.decode())
        self.assertEqual(self.stored(), [])
        self.save('Fine')
        response = self.post(f'/saved/{self.only_id()}/rename/', {'name': 'a\x00b'})
        self.assertEqual(response.status_code, 200)
        self.assertIn(NAME_ERROR, response.content.decode())
        self.assertEqual(self.stored()[0][2], 'Fine')


class ExportTests(TrendFixture, SavedCase):
    def test_an_export_with_a_nul_anywhere_goes_back_to_the_tool(self):
        """The filters are logged as JSON, which cannot hold a NUL."""
        tools = {'exceedances': {}, 'proximity': {'from': 'town', 'town': ALFRED},
                 'trends': {'series': self.series}, 'compare': {'town': [ALFRED, ALMOND]}}
        for tool, filters in tools.items():
            url = f'/analyze/{tool}/export/'
            self.assertEqual(self.client_as('jordan').post(url, filters).status_code, 200, tool)   # valid without it
            logged = ExportLog.objects.using(DB).count()
            for extra in ({'extra': 'a\x00b'}, {'a\x00b': 'x'}):
                with self.subTest(tool=tool, extra=extra):
                    response = self.client_as('jordan').post(url, {**filters, **extra})
                    self.assertEqual((response.status_code, response['Location']), (302, f'/analyze/{tool}/'))
                    self.assertEqual(self.client_as('jordan').get(url, {**filters, **extra}).status_code, 302)
            cursor = connections[DB].cursor()
            cursor.execute('RESET ROLE')
            self.assertEqual(ExportLog.objects.using(DB).count(), logged)
