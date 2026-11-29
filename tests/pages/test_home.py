"""P-01 home: layers, ?layers=, Map/Table toggle, map data, and the table view (web.views.home, pages/home.html,
includes/town_table.html). The fixture county 99001 has stream gages in Alfred and Almond, none in Wellsville."""
import re

from django.db import connections
from django.test.utils import CaptureQueriesContext

from .base import DB, PageTestCase


def layer_boxes(html):
    """{code: checked} for each layer checkbox, in panel order."""
    return {code: 'checked' in attrs for code, attrs in re.findall(r'data-layer="(\w+)"([^>]*)>', html)}


def toggle(html):
    """[(href, label, is_current)] for the Map/Table links."""
    block = re.search(r'<nav class="ae-seg" aria-label="View">(.*?)</nav>', html, re.S).group(1)
    return [(href, label, bool(cur)) for href, cur, label in
            re.findall(r'<a href="([^"]*)"( aria-current="page")?><svg.*?</svg>(\w+)</a>', block, re.S)]


def table_rows(html):
    """[(town name, link, monitoring count, [pressure counts])] for the visible rows of the town table
    (rows a filter drops are sent with `hidden`, so the live filter can bring them back)."""
    body = re.search(r'<tbody>(.*?)</tbody>', html, re.S).group(1)
    rows = []
    for attrs, tr in re.findall(r'<tr([^>]*)>(.*?)</tr>', body, re.S):
        if ' hidden' in attrs:
            continue
        link, name = re.search(r'<a href="([^"]+)">([^<]+)</a>', tr).groups()
        nums = [int(n) for n in re.findall(r'<td class="ae-num">(\d+)</td>', tr)]
        rows.append((name, link, nums[0], nums[1:]))
    return rows


class HomeMapTests(PageTestCase):
    def html(self, path='/', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_only_site_types_with_sites_get_a_layer(self):
        html = self.html()
        self.assertEqual(layer_boxes(html), {'stream_gage': True})
        self.assertIn('Measured conditions', html)
        self.assertNotIn('>Pressures<', html)  # no pressure sites, so no Pressures group

    def test_layers_parameter(self):
        for query, checked in [('', True), ('?layers=', False), ('?layers=nonsense', False),
                               ('?layers=stream_gage,nonsense', True)]:
            with self.subTest(query=query):
                self.assertEqual(layer_boxes(self.html('/' + query)), {'stream_gage': checked})

    def test_toggle_links_keep_the_other_parameters(self):
        self.assertEqual(toggle(self.html('/?layers=stream_gage')), [
            ('?layers=stream_gage', 'Map', True), ('?layers=stream_gage&amp;view=table', 'Table', False)])
        self.assertEqual(toggle(self.html('/?view=table&layers=stream_gage')), [
            ('?layers=stream_gage', 'Map', False), ('?view=table&amp;layers=stream_gage', 'Table', True)])
        self.assertEqual(toggle(self.html('/')), [('/', 'Map', True), ('?view=table', 'Table', False)])

    def test_map_view_embeds_its_data_and_leaflet(self):
        html = self.html()
        for marker in ('id="map-towns"', 'id="map-sites"', 'id="map-layers"', 'vendor/leaflet/leaflet.js',
                       'js/county-map.js', 'id="map-marker-stream_gage"'):
            with self.subTest(marker=marker):
                self.assertIn(marker, html)

    def test_table_view_has_no_map_data_scripts_or_boundary_query(self):
        with CaptureQueriesContext(connections[DB]) as queries:
            html = self.html('/?view=table')
        self.assertFalse([q for q in queries if 'ST_CoverageSimplify' in q['sql']])
        for marker in ('id="map-towns"', 'id="map-sites"', 'leaflet', 'county-map.js'):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, html)

    def test_site_names_are_escaped_inside_the_page_data(self):
        # Names come from outside agencies; json_script must keep a hostile one inert.
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("UPDATE core_site SET name = %s WHERE id = %s", ['</script><script>alert(1)</script>', self.alfred_site])
        html = self.html()
        self.assertNotIn('<script>alert(1)', html)
        self.assertIn('\\u003C/script\\u003E\\u003Cscript\\u003Ealert(1)', html)


class HomeTableTests(PageTestCase):
    def html(self, path):
        return self.get(path).content.decode()

    def test_rows_are_every_town_by_name_with_monitoring_counts(self):
        html = self.html('/?view=table')
        self.assertEqual(table_rows(html), [
            ('Alfred', '/towns/9900101000/', 1, []),
            ('Almond', '/towns/9900102000/', 1, []),
            ('Wellsville', '/towns/9900103000/', 0, []),  # a town with no site is still listed
        ])
        self.assertIn('>3 towns · sorted by name<', html)
        self.assertIn('<span class="ae-code">99001-01000</span>', html)
        self.assertIn('Monitoring sites count stream gages.', html)

    def test_table_ignores_layer_choices(self):
        # The table is the map's full equivalent; ?layers= only travels along for the Map link.
        self.assertEqual([r[2] for r in table_rows(self.html('/?view=table&layers='))], [1, 1, 0])

    def test_q_filters_by_town_name_or_site_name(self):
        html = self.html('/?view=table&q=wells')
        self.assertEqual([r[0] for r in table_rows(html)], ['Wellsville'])
        self.assertIn('>1 of 3 towns match “wells” · sorted by name<', html)
        self.assertIn('<div class="ae-spot-none" id="town-table-none" hidden>', html)
        # Every row is still sent, the dropped ones hidden, so clearing the live filter can show them again.
        self.assertEqual(html.count('<tr data-search='), 3)
        self.assertEqual(len(re.findall(r'<tr data-search="[^"]*" hidden>', html)), 2)
        # 'gage' is in no town name, but in both sites' names: their towns stay.
        self.assertEqual([r[0] for r in table_rows(self.html('/?view=table&q=gage'))], ['Alfred', 'Almond'])

    def test_no_match_says_so_and_links_back_keeping_other_parameters(self):
        html = self.html('/?view=table&layers=stream_gage&q=zzz')
        self.assertEqual(table_rows(html), [])
        self.assertIn('<div class="ae-spot-none" id="town-table-none">', html)  # not hidden
        self.assertIn('No town or site matches “<span data-none-query>zzz</span>”', html)
        self.assertIn('<a href="/?view=table&amp;layers=stream_gage">browse all 3 towns</a>', html)

    def test_query_text_is_escaped(self):
        html = self.html('/?view=table&q=<img src=x onerror=alert(1)>')
        self.assertNotIn('<img src=x', html)
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', html)

    def test_towns_list_is_the_same_table_with_the_same_filter(self):
        html = self.html('/towns/?q=gage')
        self.assertEqual([r[0] for r in table_rows(html)], ['Alfred', 'Almond'])
        self.assertIn('All 3 towns in Test County with their monitoring sites.', html)
        self.assertIn('<a href="/towns/">browse all 3 towns</a>', html)

    def add_site(self, site_type, name):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                    "VALUES (%s, %s, %s, %s, '', ST_SetSRID(ST_MakePoint(-107.85, 42.3), 4326))",
                    [name, site_type, self.source, name])

    def test_a_pressure_type_gets_a_layer_and_a_column_once_it_has_sites(self):
        self.add_site('spill', 'Test spill')
        table = self.html('/?view=table')
        self.assertRegex(table, r'<th scope="col" class="ae-num"><a class="ae-sort"[^>]*>Spills<svg')
        self.assertEqual(table_rows(table)[1], ('Almond', '/towns/9900102000/', 1, [1]))
        map_html = self.html('/')
        self.assertIn('>Pressures<', map_html)
        self.assertEqual(layer_boxes(map_html), {'stream_gage': True, 'spill': True})

    def test_a_site_known_only_to_its_town_is_counted_but_never_drawn(self):
        """D67: its point is a stand-in inside the town, not a place."""
        self.add_site('spill', 'Town spill')
        connections[DB].cursor().execute("UPDATE core_site SET location_precision = 'town' WHERE name = 'Town spill'")
        self.assertEqual(table_rows(self.html('/?view=table'))[1], ('Almond', '/towns/9900102000/', 1, [1]))
        for path in ('/', '/towns/9900102000/'):
            with self.subTest(path=path):
                self.assertNotIn('Town spill', self.html(path))
        self.assertEqual(layer_boxes(self.html('/')), {'stream_gage': True})

    def test_oil_and_gas_wells_are_counted_in_the_table_but_kept_off_the_maps(self):
        """D65: wells wait for their own on-demand layer; ~2,700 markers would weigh down every map page."""
        self.add_site('oil_gas_well', 'Test well')
        table = self.html('/?view=table')
        self.assertRegex(table, r'<th scope="col" class="ae-num"><a class="ae-sort"[^>]*>Oil and gas wells<svg')
        self.assertEqual(table_rows(table)[1], ('Almond', '/towns/9900102000/', 1, [1]))
        for path in ('/', '/towns/9900102000/'):
            with self.subTest(path=path):
                html = self.html(path)
                self.assertNotIn('Test well', html)
                self.assertNotIn('oil_gas_well', re.search(r'id="map-(?:sites|layers)".*', html, re.S).group(0))
        self.assertEqual(layer_boxes(self.html('/')), {'stream_gage': True})
