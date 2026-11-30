"""P-02: ?sort= on the town table (web.views._town_table, includes/town_table.html), on /towns/ and the home page's
table view. The fixture county has Alfred (1 monitoring site), Almond (1) and Wellsville (0), so sorting by
monitoring sites always has a tie between Alfred and Almond."""
import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

from django.db import connections
from django.test import SimpleTestCase

from web.views import _parse_sort, _sort_value

from .base import DB, PageTestCase
from .test_home import table_rows

ICONS = {'ascending': 'M12 19V5M6 11l6-6 6 6', 'descending': 'M12 5v14M6 13l6 6 6-6', '': 'm7 15 5 5 5-5M7 9l5-5 5 5'}


def headers(html):
    """{label: (href, aria-sort or '', icon path)} for each column of the town table, in order."""
    head = re.search(r'<thead>(.*?)</thead>', html, re.S).group(1)
    found = {}
    for attrs, href, label, icon in re.findall(
            r'<th([^>]*)><a class="ae-sort" href="([^"]*)" data-keep-q>([^<]*)<svg[^>]*><path d="([^"]*)"></path></svg></a></th>', head):
        aria = re.search(r'aria-sort="(\w+)"', attrs)
        found[label] = (unescape(href), aria.group(1) if aria else '', icon)
    assert len(found) == head.count('<th '), 'a header cell is not a sort link'
    return found


def query(url):
    return parse_qs(urlsplit(url).query)


class SortParsingTests(SimpleTestCase):
    KEYS = ['name', 'monitoring', 'spill']

    def test_known_columns_in_both_directions(self):
        for value, expected in [('name', ('name', False)), ('-name', ('name', True)),
                                ('monitoring', ('monitoring', False)), ('-spill', ('spill', True))]:
            with self.subTest(value=value):
                self.assertEqual(_parse_sort(value, self.KEYS), expected)

    def test_anything_else_is_the_default(self):
        for value in ('', '-', '--name', 'bogus', '-bogus', 'Name', ' name', 'oil_gas_well'):  # no such column here
            with self.subTest(value=value):
                self.assertEqual(_parse_sort(value, self.KEYS), ('name', False))

    def test_the_default_has_no_value(self):
        self.assertEqual([_sort_value('name', False), _sort_value('name', True), _sort_value('spill', False),
                          _sort_value('spill', True)], ['', '-name', 'spill', '-spill'])


class TownSortTests(PageTestCase):
    def html(self, path):
        r = self.get(path)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def names(self, html):
        return [row[0] for row in table_rows(html)]

    def add_spills(self, **per_town):
        """Spill sites inside each town's square (tests/security/base.py): add_spills(almond=2, wellsville=1)."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        for town, count in per_town.items():
            for n in range(count):
                cur.execute(
                    "INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, "
                    "location) SELECT %s, 'spill', %s, %s, '', ST_PointOnSurface(boundary::geometry) "
                    "FROM core_locality WHERE id = %s",
                    [f'{town} spill {n}', self.source, f'{town}-{n}', getattr(self, town)])

    def assertSorted(self, html, names, sorted_by, column, direction):
        self.assertEqual(self.names(html), names)
        self.assertIn(f'data-sorted="{sorted_by}">3 towns · sorted by {sorted_by}</span>', html)
        for label, (_, aria, icon) in headers(html).items():
            expected = direction if label == column else ''
            self.assertEqual((label, aria, icon), (label, expected, ICONS[expected]))
        self.assertEqual(html.count('aria-sort='), 1)

    def test_every_order_on_both_pages(self):
        a, b, w = 'Alfred', 'Almond', 'Wellsville'
        for sort, names, words, column, direction in [
                ('', [a, b, w], 'name', 'Town', 'ascending'),
                ('name', [a, b, w], 'name', 'Town', 'ascending'),
                ('-name', [w, b, a], 'name, Z to A', 'Town', 'descending'),
                ('-monitoring', [a, b, w], 'monitoring sites, most first', 'Monitoring sites', 'descending'),
                ('monitoring', [w, a, b], 'monitoring sites, fewest first', 'Monitoring sites', 'ascending')]:
            for page in ('/towns/?', '/?view=table&'):
                with self.subTest(sort=sort, page=page):
                    self.assertSorted(self.html(f'{page}sort={sort}'), names, words, column, direction)

    def test_a_pressure_column_sorts_and_breaks_ties_by_name(self):
        self.add_spills(almond=2, wellsville=2)
        for sort, names, words, direction in [
                ('-spill', ['Almond', 'Wellsville', 'Alfred'], 'spills, most first', 'descending'),
                ('spill', ['Alfred', 'Almond', 'Wellsville'], 'spills, fewest first', 'ascending')]:
            with self.subTest(sort=sort):
                html = self.html(f'/towns/?sort={sort}')
                self.assertSorted(html, names, words, 'Spills', direction)
                self.assertEqual({r[0]: r[3] for r in table_rows(html)}, {'Alfred': [0], 'Almond': [2], 'Wellsville': [2]})

    def test_each_pressure_column_sorts_by_its_own_count(self):
        self.add_spills(wellsville=1)
        connections[DB].cursor().execute(
            "INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
            "SELECT 'Well', 'oil_gas_well', %s, 'W1', '', ST_PointOnSurface(boundary::geometry) FROM core_locality "
            "WHERE id = %s", [self.source, self.almond])
        self.assertEqual(self.names(self.html('/towns/?sort=-oil_gas_well')), ['Almond', 'Alfred', 'Wellsville'])
        self.assertEqual(self.names(self.html('/towns/?sort=-spill')), ['Wellsville', 'Alfred', 'Almond'])

    def test_unknown_sorts_are_the_default(self):
        for sort in ('bogus', '-', '-bogus', 'spill', '-spill'):  # no spills in the fixture, so no such column
            with self.subTest(sort=sort):
                self.assertSorted(self.html(f'/towns/?sort={sort}'), ['Alfred', 'Almond', 'Wellsville'], 'name',
                                  'Town', 'ascending')

    def test_header_links_flip_the_sorted_column_and_start_the_others(self):
        self.add_spills(almond=1)
        for current, town, monitoring, spills in [
                ('', '/towns/?sort=-name', '/towns/?sort=-monitoring', '/towns/?sort=-spill'),
                ('?sort=-name', '/towns/', '/towns/?sort=-monitoring', '/towns/?sort=-spill'),
                ('?sort=-monitoring', '/towns/', '/towns/?sort=monitoring', '/towns/?sort=-spill'),
                ('?sort=monitoring', '/towns/', '/towns/?sort=-monitoring', '/towns/?sort=-spill'),
                ('?sort=-spill', '/towns/', '/towns/?sort=-monitoring', '/towns/?sort=spill')]:
            with self.subTest(current=current):
                links = {label: href for label, (href, _, _) in headers(self.html('/towns/' + current)).items()}
                self.assertEqual(links, {'Town': town, 'Monitoring sites': monitoring, 'Spills': spills})

    def test_header_links_keep_the_other_parameters(self):
        links = headers(self.html('/?view=table&layers=stream_gage&q=gage&sort=-monitoring'))
        kept = {'view': ['table'], 'layers': ['stream_gage'], 'q': ['gage']}
        self.assertEqual(query(links['Town'][0]), kept)  # back to the default: no sort at all
        self.assertEqual(query(links['Monitoring sites'][0]), {**kept, 'sort': ['monitoring']})
        self.assertEqual({urlsplit(href).path for href, _, _ in links.values()}, {'/'})

    def test_the_filter_form_and_its_reset_link_keep_the_sort(self):
        self.assertIn('<input type="hidden" name="sort" value="-monitoring">', self.html('/towns/?sort=-monitoring'))
        self.assertIn('<a href="/towns/?sort=-monitoring">browse all 3 towns</a>',
                      self.html('/towns/?sort=-monitoring&q=zzz'))

    def test_hidden_rows_are_sorted_too(self):
        html = self.html('/towns/?q=wells&sort=-name')
        self.assertEqual(self.names(html), ['Wellsville'])
        self.assertIn('>1 of 3 towns match “wells” · sorted by name, Z to A<', html)
        body = re.search(r'<tbody>(.*?)</tbody>', html, re.S).group(1)
        self.assertEqual(re.findall(r'<a href="/towns/\d+/">([^<]+)</a>', body), ['Wellsville', 'Almond', 'Alfred'])
        self.assertEqual(body.count('<tr data-search='), 3)
