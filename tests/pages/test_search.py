"""Spotlight search (web/search.py, templates/includes/spotlight.html)."""
import re
from unittest import mock

from django.db import connections
from django.test import SimpleTestCase

from core.models import Locality
from web.search import fold, match, search, towns_matching

from .base import DB, PageTestCase


class FoldAndMatchTests(SimpleTestCase):
    def test_fold_lowercases_and_strips_accents_keeping_length(self):
        for text, folded in [('Wellsville', 'wellsville'), ('Évans Mills', 'evans mills'), ('Ñandú', 'nandu'),
                             ('Ag-261', 'ag-261')]:
            with self.subTest(text=text):
                self.assertEqual(fold(text), folded)
                self.assertEqual(len(fold(text)), len(text))

    def test_rank_prefix_then_word_start_then_anywhere(self):
        self.assertEqual(match('Wellsville', 'we'), (0, 0))
        self.assertEqual(match('West Almond', 'al'), (1, 5))
        self.assertEqual(match('Genesee River at Wellsville NY', 'wells'), (1, 17))
        self.assertEqual(match('Local number, Ag-261, at Alfred NY', '261'), (1, 17))  # after a hyphen
        self.assertEqual(match('Almond', 'mond'), (2, 2))
        self.assertIsNone(match('Alfred', 'xyz'))

    def test_a_word_start_beats_an_earlier_mid_word_match(self):
        # 'al' occurs mid-word in 'Royal' first, but the word-start in 'Alma' ranks higher.
        self.assertEqual(match('Royal Alma', 'al'), (1, 6))

    def test_accents_match_either_way(self):
        self.assertEqual(match('Évans Mills', 'eva'), (0, 0))
        self.assertEqual(match('Evans Mills', fold('Éva')), (0, 0))


class SearchTests(PageTestCase):
    """Fixture county 99001: towns Alfred, Almond, Wellsville; stream gages 'Alfred gage' (Alfred, A1) and
    'Almond gage' (Almond, B1)."""

    def run_search(self, q):
        self.act_as(None)  # Public
        return search(Locality.objects.get(pk=self.county), q)

    def test_empty_query_finds_nothing(self):
        r = self.run_search('   ')
        self.assertEqual((r['towns'], r['sites'], r['all_towns']), ([], [], 3))

    def test_towns_ranked_with_captions_links_and_match_spans(self):
        r = self.run_search('al')
        self.assertEqual([(t['name'], t['match'], t['caption'], t['url']) for t in r['towns']], [
            ('Alfred', [0, 2], 'Town · 1 monitoring site', '/towns/9900101000/'),
            ('Almond', [0, 2], 'Town · 1 monitoring site', '/towns/9900102000/'),
        ])
        self.assertEqual(self.run_search('wells')['towns'][0]['caption'], 'Town · no monitoring site')

    def test_sites_ranked_captioned_and_opening_their_page(self):
        r = self.run_search('gage')
        self.assertEqual([(s['name'], s['match'], s['caption'], s['url']) for s in r['sites']], [
            ('Alfred gage', [7, 11], 'Stream gage · A1', f'/sites/{self.alfred_site}/'),
            ('Almond gage', [7, 11], 'Stream gage · B1', f'/sites/{self.almond_site}/'),
        ])
        self.assertEqual((r['town_total'], r['site_total']), (0, 2))

    def test_sites_match_on_their_agency_number_without_underlining(self):
        r = self.run_search('b1')
        self.assertEqual([(s['name'], s['match']) for s in r['sites']], [('Almond gage', None)])

    def test_limits_cut_the_list_but_not_the_totals(self):
        with mock.patch('web.search.TOWN_LIMIT', 1), mock.patch('web.search.SITE_LIMIT', 1):
            r = self.run_search('al')
        self.assertEqual(([t['name'] for t in r['towns']], [s['name'] for s in r['sites']]), (['Alfred'], ['Alfred gage']))
        self.assertEqual((r['town_total'], r['site_total']), (2, 2))

    def test_pressure_sites_are_never_results(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                    "VALUES ('Alfred well', 'oil_gas_well', %s, 'W1', '', ST_SetSRID(ST_MakePoint(-107.95, 42.3), 4326))",
                    [self.source])
        self.assertEqual([s['name'] for s in self.run_search('alfred')['sites']], ['Alfred gage'])

    def test_search_endpoint_returns_json_for_public(self):
        r = self.get('/search/?q=al')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/json')
        self.assertEqual(r['Cache-Control'], 'no-store')
        data = r.json()
        self.assertEqual([t['name'] for t in data['towns']], ['Alfred', 'Almond'])
        self.assertEqual(data['all_towns'], 3)
        self.assertEqual(self.get('/search/').json()['towns'], [])  # no q

    def test_search_endpoint_cuts_long_queries(self):
        self.assertEqual(self.get('/search/?q=' + 'a' * 5000).json()['query'], 'a' * 100)

    def test_towns_matching_keeps_towns_by_name_or_by_their_sites(self):
        self.act_as(None)
        county = Locality.objects.get(pk=self.county)
        self.assertIsNone(towns_matching(county, ''))
        self.assertEqual(towns_matching(county, 'wells'), {'9900103000'})
        self.assertEqual(towns_matching(county, 'gage'), {'9900101000', '9900102000'})  # via their sites
        self.assertEqual(towns_matching(county, 'zzz'), set())


def spot_form(html):
    """(opening <form> tag, its hidden inputs as {name: value}, the q input tag) of the page's Spotlight."""
    form = re.search(r'<form class="ae-spot".*?</form>', html, re.S).group(0)
    hidden = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', form))
    return re.search(r'<form[^>]*>', form, re.S).group(0), hidden, re.search(r'<input id="spot-q"[^>]*>', form, re.S).group(0)


class SpotlightFormTests(PageTestCase):
    """Without JavaScript the Spotlight is a plain GET form; these check where it goes and what it keeps."""

    def html(self, path, status=200):
        r = self.get(path)
        self.assertEqual(r.status_code, status)
        return r.content.decode()

    def test_home_map_search_goes_to_the_towns_list(self):
        form, hidden, field = spot_form(self.html('/'))
        self.assertIn('data-spotlight="search"', form)
        self.assertIn('action="/towns/"', form)
        self.assertIn('data-search-url="/search/"', form)
        self.assertEqual(hidden, {})
        self.assertIn('role="combobox"', field)
        self.assertIn('aria-controls="spot-list"', field)

    def test_home_table_filter_stays_on_the_table_and_keeps_layers(self):
        html = self.html('/?view=table&layers=stream_gage&q=al')
        form, hidden, field = spot_form(html)
        self.assertIn('data-spotlight="filter"', form)
        self.assertIn('action=""', form)  # same page
        self.assertEqual(hidden, {'view': 'table', 'layers': 'stream_gage'})
        self.assertIn('value="al"', field)
        self.assertNotIn('role="combobox"', field)
        self.assertRegex(html, r'<button type="button" class="ae-icon-btn ae-spot-clear" aria-label="Clear search">')  # shown

    def test_towns_list_filter(self):
        form, hidden, field = spot_form(self.html('/towns/'))
        self.assertIn('data-spotlight="filter"', form)
        self.assertEqual(hidden, {})
        self.assertIn('value=""', field)

    def test_404_page_offers_the_search(self):
        form, _, _ = spot_form(self.html('/no-such-page/', status=404))
        self.assertIn('data-spotlight="search"', form)

    def test_one_spotlight_per_page(self):
        for path in ('/', '/?view=table', '/towns/', '/methods/', '/towns/9900101000/'):
            with self.subTest(path=path):
                self.assertLessEqual(self.html(path).count('id="spot-q"'), 1)
