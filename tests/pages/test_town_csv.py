"""P-02 Download CSV: /towns.csv (web.views.town_list_csv) and its button in includes/town_table.html."""
import csv
import io
import re
from decimal import Decimal
from html import unescape
from urllib.parse import parse_qs, urlsplit

from django.db import connections
from django.test import SimpleTestCase

from core.models import DataSource
from web.export import cell as _csv_cell   # the guard shared with the Analyze exports (A-07)

from .base import DB, PageTestCase
from .test_home import table_rows

HEADER = ['Town', 'FIPS', 'Land area (km²)', 'Monitoring sites']


class FormulaGuardTests(SimpleTestCase):
    def test_text_that_could_run_as_a_formula_is_quoted(self):
        for text in ('=1+1', '+x', '-x', '@x', '\tx', '\rx'):
            with self.subTest(text=text):
                self.assertEqual(_csv_cell(text), "'" + text)

    def test_other_text_and_numbers_are_left_alone(self):
        # Numbers are written as they read (a minus sign on a number is never quoted); None is an empty cell.
        for value, written in (('Alfred', 'Alfred'), ('A=1', 'A=1'), ('', ''), ('9900101000', '9900101000'), (5, '5'),
                               (-5, '-5'), (Decimal('-5.5'), '-5.5'), (Decimal('94.90'), '94.9'), (None, '')):
            with self.subTest(value=value):
                self.assertEqual(_csv_cell(value), written)


class TownCsvTests(PageTestCase):
    def rows(self, path='/towns.csv', who=None):
        r = self.get(path, who)
        self.assertEqual(r.status_code, 200)
        return list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'), newline='')))

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur

    def add_site(self, site_type, town):
        self.sql("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                 "SELECT %s, %s, %s, %s, '', ST_PointOnSurface(boundary::geometry) FROM core_locality WHERE id = %s",
                 [f'Test {site_type}', site_type, self.source, f'CSV-{site_type}', town])

    def test_the_file_downloads_as_utf8_with_a_byte_order_mark(self):
        r = self.get('/towns.csv')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
        self.assertEqual(r['Content-Disposition'], 'attachment; filename="test-county-towns.csv"')
        self.assertTrue(r.content.startswith(b'\xef\xbb\xbfTown,'))
        self.assertEqual(r.content.count(b'\xef\xbb\xbf'), 1)

    def test_one_row_per_town_with_its_fips_area_and_sites(self):
        self.sql('UPDATE core_locality SET land_area_km2 = NULL WHERE id = %s', [self.almond])
        self.sql('UPDATE core_locality SET land_area_km2 = 81.5 WHERE id = %s', [self.alfred])
        header, *rows = self.rows()
        self.assertEqual(header, [*HEADER, 'Attribution'])
        self.assertEqual([r[:2] + r[3:4] for r in rows], [['Alfred', '9900101000', '1'], ['Almond', '9900102000', '1'],
                                                          ['Wellsville', '9900103000', '0']])
        self.assertEqual([r[2] for r in rows[:2]], ['81.5', ''])  # empty when the town has none

    def test_each_pressure_type_gets_its_own_column(self):
        self.add_site('oil_gas_well', self.wellsville)
        self.add_site('spill', self.almond)
        header, *rows = self.rows()
        self.assertEqual(header, [*HEADER, 'Oil and gas wells', 'Spills', 'Attribution'])
        self.assertEqual([(r[0], r[3:6]) for r in rows], [('Alfred', ['1', '0', '0']), ('Almond', ['1', '0', '1']),
                                                          ('Wellsville', ['0', '1', '0'])])

    def test_the_file_matches_the_page_for_any_filter_and_order(self):
        self.add_site('spill', self.almond)
        for query in ('', '?q=wells', '?q=gage', '?q=zzz', '?sort=-monitoring', '?sort=monitoring', '?sort=-name',
                      '?sort=spill', '?sort=bogus', '?q=al&sort=-name'):
            with self.subTest(query=query):
                page = [[name, str(sites), *map(str, pressures)] for name, _, sites, pressures in
                        table_rows(self.get('/towns/' + query).content.decode())]
                self.assertEqual([[r[0], *r[3:5]] for r in self.rows('/towns.csv' + query)[1:]], page)
        self.assertEqual([r[0] for r in self.rows('/towns.csv?q=wells')[1:]], ['Wellsville'])
        self.assertEqual([r[0] for r in self.rows('/towns.csv?sort=-name')[1:]], ['Wellsville', 'Almond', 'Alfred'])

    def test_other_parameters_do_nothing(self):
        self.assertEqual(self.rows('/towns.csv?view=map&layers=&provisional=1'), self.rows())

    def test_every_row_has_every_sources_attribution(self):
        self.sql("UPDATE core_datasource SET attribution = 'Credit, \"quoted\"' WHERE id = %s", [self.source])
        supplying = DataSource.objects.exclude(name=DataSource.MANUAL)  # tests/pages/test_sources_shown.py
        expected = ' | '.join(s.attribution for s in sorted(supplying, key=lambda s: s.name))
        self.assertIn('Credit, "quoted"', expected)
        self.assertIn(' | ', expected)
        self.assertEqual([r[-1] for r in self.rows()[1:]], [expected] * 3)

    def test_the_guard_applies_to_the_file(self):
        self.sql("UPDATE core_locality SET name = '=HYPERLINK(1)' WHERE id = %s", [self.alfred])
        self.assertIn("'=HYPERLINK(1)", [r[0] for r in self.rows()])

    def test_everyone_gets_the_same_file_and_it_is_not_logged(self):
        def logged():
            return self.sql('SELECT count(*) FROM core_exportlog').fetchone()[0]
        before, public = logged(), self.rows()
        for who in ('jordan', 'sam', 'kayden'):
            with self.subTest(who=who):
                self.assertEqual(self.rows(who=who), public)
        self.assertEqual(logged(), before)

    def test_the_button_keeps_only_the_filter_and_a_chosen_order(self):
        for page, expected in [('/towns/', {}), ('/towns/?q=gage&sort=-monitoring', {'q': ['gage'], 'sort': ['-monitoring']}),
                               ('/towns/?q=&sort=name', {}), ('/towns/?sort=bogus', {}), ('/towns/?q=%20a%26b%20', {'q': ['a&b']}),
                               ('/?view=table&layers=stream_gage', {}),
                               ('/?view=table&layers=stream_gage&sort=monitoring', {'sort': ['monitoring']})]:
            with self.subTest(page=page):
                html = self.get(page).content.decode()
                [href] = re.findall(r'<a class="ae-btn ae-btn--secondary ae-btn--sm" href="([^"]*)" data-keep-q>'
                                    r'<svg[^>]*>.*?</svg>Download CSV</a>', html)
                url = urlsplit(unescape(href))
                self.assertEqual((url.path, parse_qs(url.query)), ('/towns.csv', expected))
                if not expected:
                    self.assertEqual(href, '/towns.csv')
