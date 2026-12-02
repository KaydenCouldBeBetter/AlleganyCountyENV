"""A-06 Saved comparisons (web.saved_views; docs/session-11-saved-comparisons.md): save from A-05, list, open, rename
and delete. Only your own, by row-level security (0009)."""
import re
from datetime import date

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client

from tests.security.base import pass_second_step
from web.analyze_views import _today   # the app's own Eastern "today"; date.today() here is UTC

from .base import DB
from .test_analyze_compare import ALFRED, ALMOND, WELLSVILLE, CompareFixture

LIST, NEW = '/saved/', '/saved/new/'


class SavedCase(CompareFixture):
    def client_as(self, who):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client()
        if who:
            user = get_user_model().objects.using(DB).get(pk=self.users[who])
            client.force_login(user)
            pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        return client

    def post(self, path, data, who='jordan'):
        return self.client_as(who).post(path, data, follow=True)

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else cur.rowcount

    def save(self, name='Mine', who='jordan', **over):
        data = {'name': name, 'town': [WELLSVILLE, ALFRED], 'measure': 'oil_gas_wells', 'basis': 'per_km2',
                'from': '2016-01-01', 'to': _today().isoformat(), **over}
        return self.post(NEW, data, who)

    def stored(self):
        return self.sql('SELECT id, user_id, name, measure, basis, period_start, period_end FROM core_savedcomparison '
                        'ORDER BY id')

    def only_id(self):
        (row,) = self.stored()
        return row[0]

    def listing(self, who='jordan'):
        response = self.get(LIST, who)
        self.assertEqual(response.status_code, 200)
        return response.content.decode().split('<main', 1)[1].split('</main>', 1)[0]

    def open_url(self, html):
        return re.search(r'<a class="[^"]*" href="(/analyze/compare/\?[^"]+)">Open', html).group(1).replace('&amp;', '&')


class SaveTests(SavedCase):
    def test_only_analysts_and_above(self):
        for path in (LIST, NEW):
            self.assertEqual(self.get(path, None).status_code, 302)
        self.save(who=None)
        self.save(who='pat')
        self.assertEqual(self.stored(), [])
        for who in ('jordan', 'sam', 'kayden'):
            self.assertEqual(self.get(LIST, who).status_code, 200)

    def test_saving_from_the_page_keeps_towns_in_order_and_says_so(self):
        response = self.save()
        self.assertEqual(response.redirect_chain, [(LIST, 302)])
        self.assertIn('Saved “Mine”.', response.content.decode())
        pk = self.only_id()
        self.assertEqual(self.stored()[0][1:], (self.jordan, 'Mine', 'oil_gas_wells', 'per_km2', None, None))
        self.assertEqual([r[0] for r in self.sql(
            'SELECT l.fips FROM core_savedcomparisonlocality s JOIN core_locality l ON l.id = s.locality_id '
            'WHERE s.saved_comparison_id = %s ORDER BY s.id', [pk])], [WELLSVILLE, ALFRED])

    def test_the_period_is_kept_for_exceedances_only_and_defaults_stay_open_ended(self):
        self.save('Wells', **{'from': '2020-01-01', 'to': '2020-12-31'})
        self.save('Chosen', measure='exceedances', **{'from': '2020-01-01', 'to': '2020-12-31'})
        self.save('Default', measure='exceedances')
        self.assertEqual([row[5:] for row in self.stored()],
                         [(None, None), (date(2020, 1, 1), date(2020, 12, 31)), (None, None)])

    def test_the_compare_page_offers_to_save_what_it_shows(self):
        query = f'?town={ALMOND}&town={ALFRED}&measure=spills&basis=raw&provisional=1'
        html = self.get('/analyze/compare/' + query, 'jordan').content.decode()
        self.assertIn('data-dialog="save-dialog"', html)
        dialog = re.search(r'<dialog[^>]*id="save-dialog".*?</dialog>', html, re.S).group(0)
        self.assertIn('action="/saved/new/"', dialog)
        self.assertIn(f'name="town" value="{ALMOND}"', dialog)
        self.assertIn('name="measure" value="spills"', dialog)
        self.assertNotIn('name="provisional"', dialog)   # never saved (D46)
        href = re.search(r'href="(/saved/new/\?[^"]+)" data-dialog="save-dialog"', html).group(1).replace('&amp;', '&')
        page = self.get(href, 'jordan').content.decode()
        self.assertIn(f'name="town" value="{ALMOND}"', page)
        self.assertEqual(self.stored(), [])   # looking at the page saves nothing

    def test_a_name_is_required_and_unique_per_person(self):
        self.assertIn('Give the comparison a name.', self.save('   ').content.decode())
        self.assertIn('120 characters', self.save('x' * 121).content.decode())
        self.assertEqual(self.stored(), [])
        self.save('Twice')
        response = self.save('Twice')
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('You already have a comparison called “Twice”.', html)
        self.assertIn('value="Twice"', html)
        self.assertEqual(len(self.stored()), 1)
        self.save('Twice', who='sam')   # someone else may use the same name
        self.assertEqual(len(self.stored()), 2)

    def test_filters_that_cannot_be_compared_are_not_saved(self):
        for over in ({'town': [ALFRED]}, {'measure': 'pollution'}, {'town': [ALFRED, '36001000']}):
            with self.subTest(over=over):
                response = self.save(**over)
                self.assertEqual(response.redirect_chain[0][0].split('?')[0], '/analyze/compare/')
        self.assertEqual(self.stored(), [])


class ListTests(SavedCase):
    def test_empty(self):
        html = self.listing()
        self.assertIn('No saved comparisons yet', html)
        self.assertIn('href="/analyze/compare/"', html)
        self.assertNotIn('<table', html)

    def test_rows_say_what_was_saved_and_open_the_same_comparison(self):
        self.save('Wells')
        self.save('Over', measure='exceedances', basis='raw', **{'from': '2020-01-01', 'to': '2020-12-31'})
        html = self.listing()
        self.assertLess(html.index('>Over<'), html.index('>Wells<'))   # newest first
        for text in ('Wellsville, Alfred', 'Oil and gas wells per km²', 'Exceedances · 2020', _today().isoformat()[:4]):
            self.assertIn(text, html)
        over, wells = re.findall(r'href="(/analyze/compare/\?[^"]+)">Open', html)
        self.assertEqual(over.replace('&amp;', '&'), f'/analyze/compare/?town={WELLSVILLE}&town={ALFRED}'
                         '&measure=exceedances&basis=raw&from=2020-01-01&to=2020-12-31')
        self.assertEqual(wells.replace('&amp;', '&'),
                         f'/analyze/compare/?town={WELLSVILLE}&town={ALFRED}&measure=oil_gas_wells&basis=per_km2')
        page = self.get(wells.replace('&amp;', '&'), 'jordan').content.decode()
        self.assertIn('2 towns, in the order picked', page)

    def test_a_period_left_open_says_it_runs_to_today(self):
        self.save('Open', measure='exceedances', basis='raw')
        self.save('Since', measure='exceedances', basis='raw', **{'from': '2020-03-01'})
        html = self.listing()
        self.assertIn('Exceedances · 2016 to today', html)
        self.assertIn('Exceedances · 2020-03-01 to today', html)

    def test_only_your_own(self):
        self.save('Jordans')
        pk = self.only_id()
        for who in ('sam', 'kayden'):   # an Admin too
            with self.subTest(who=who):
                self.assertNotIn('Jordans', self.listing(who))
                for path in (f'/saved/{pk}/rename/', f'/saved/{pk}/delete/'):
                    self.assertEqual(self.get(path, who).status_code, 404)
                    self.assertEqual(self.post(path, {'name': 'Taken'}, who).status_code, 404)
        self.assertEqual(self.stored()[0][2], 'Jordans')

    def test_rename(self):
        self.save('First')
        self.save('Second')
        first = self.stored()[0][0]
        path = f'/saved/{first}/rename/'
        self.assertIn('value="First"', self.get(path, 'jordan').content.decode())
        self.assertIn('You already have a comparison called “Second”.', self.post(path, {'name': 'Second'}).content.decode())
        self.assertIn('Give the comparison a name.', self.post(path, {'name': ''}).content.decode())
        response = self.post(path, {'name': 'Third'})
        self.assertIn('Renamed to “Third”.', response.content.decode())
        self.assertEqual([r[2] for r in self.stored()], ['Third', 'Second'])

    def test_delete_asks_first(self):
        self.save('Gone')
        pk = self.only_id()
        html = self.listing()
        self.assertIn(f'data-dialog="delete-{pk}"', html)
        self.assertIn('can’t be undone', html)
        page = self.get(f'/saved/{pk}/delete/', 'jordan').content.decode()
        self.assertIn('Delete “Gone”?', page)
        self.assertEqual(len(self.stored()), 1)   # only a POST deletes
        response = self.post(f'/saved/{pk}/delete/', {})
        self.assertIn('Deleted “Gone”.', response.content.decode())
        self.assertEqual(self.stored(), [])
        self.assertEqual(self.sql('SELECT count(*) FROM core_savedcomparisonlocality'), [(0,)])

    def test_names_are_escaped(self):
        self.save('<b>x</b>')
        self.assertNotIn('<b>x</b>', self.listing())

    def test_the_menu_and_the_hub(self):
        hub = self.get('/analyze/', 'jordan').content.decode()
        self.assertIn('<a href="/saved/">No saved comparisons</a>', hub)
        self.assertIn('<a class="ae-dropdown-item" href="/saved/">Saved comparisons</a>', hub)
        self.save('One')
        self.assertIn('<a href="/saved/">1 saved comparison</a>', self.get('/analyze/', 'jordan').content.decode())
        self.assertIn('No saved comparisons', self.get('/analyze/', 'sam').content.decode())
        self.assertNotIn('href="/saved/"', self.get('/', None).content.decode())
