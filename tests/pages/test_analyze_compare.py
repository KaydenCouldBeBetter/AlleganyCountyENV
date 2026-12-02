"""A-05 Compare towns (web.analyze_views.compare, web.analyze.compare_counts; docs/session-11-compare-towns.md).

The exceedance fixture (Alfred 2 exceedances, Almond 1 validated and 1 provisional, Wellsville 1 from 2020 and 1 from
2015) plus wells (3 in Alfred, 1 in Wellsville), one spill known only to Almond and one gage in Alfred.
"""
import csv
import io
import json
import re
from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client

from core.models import ExportLog
from tests.security.base import pass_second_step
from web.analyze import compare_counts, exceedance_summary
from web.analyze_views import _density_text, _today

from .base import DB
from .test_analyze_exceedances import END, START, ExceedanceFixture

ALFRED, ALMOND, WELLSVILLE = '9900101000', '9900102000', '9900103000'
URL = '/analyze/compare/'


class CompareFixture(ExceedanceFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        for i in range(3):
            cls.make_site(cur, f'Well A{i}', 'oil_gas_well', -107.96 + i / 1000, 42.3)
        cls.make_site(cur, 'Well W', 'oil_gas_well', -107.76, 42.3)
        spill = cls.make_site(cur, 'Spill', 'spill', -107.86, 42.3)
        cur.execute("UPDATE core_site SET location_precision = 'town' WHERE id = %s", [spill])
        cls.make_site(cur, 'Extra gage', 'stream_gage', -107.97, 42.3)
        for pk, area in ((cls.county, 300), (cls.alfred, 100), (cls.almond, 50), (cls.wellsville, 400)):
            cur.execute('UPDATE core_locality SET land_area_km2 = %s WHERE id = %s', [area, pk])

    def page(self, query='', who='jordan'):
        response = self.get(URL + query, who)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def table(self, html):
        """([column names], {town: [cells]}) of the comparison table."""
        found = re.search(r'<table class="ae-table[^"]*">(.*?)</table>', html, re.S).group(1)
        clean = lambda c: ' '.join(re.sub(r'<[^>]+>', ' ', c).split())
        head = [clean(c) for c in re.findall(r'<th scope="col"[^>]*>(.*?)</th>', found, re.S)]
        rows = {}
        for row in re.findall(r'<tr[^>]*>(.*?)</tr>', found, re.S):
            cells = [clean(c) for c in re.findall(r'<t[dh](?: scope="row")?(?: class="[^"]*")?>(.*?)</t[dh]>', row, re.S)]
            if cells and 'scope="col"' not in row:
                rows[cells[0]] = cells[1:]
        return head, rows


def towns(*fips):
    return '?' + '&'.join(f'town={f}' for f in fips)


class CompareQueryTests(CompareFixture):
    def counts(self, who='jordan', provisional=False, start=START, end=END):
        county = self.one_locality(self.county)
        picked = [self.one_locality(pk) for pk in (self.alfred, self.almond, self.wellsville)]
        return self.run_as(who, compare_counts, county, picked, start, end, provisional=provisional)

    def one_locality(self, pk):
        from core.models import Locality
        return Locality.objects.using(DB).get(pk=pk)

    def test_counts_per_town_and_county(self):
        rows, county = self.counts()
        self.assertEqual([r['town'].name for r in rows], ['Alfred', 'Almond', 'Wellsville'])
        self.assertEqual([r['oil_gas_wells'] for r in rows], [3, 0, 1])
        self.assertEqual([r['spills'] for r in rows], [0, 1, 0])       # known only to the town, still counted (D67)
        self.assertEqual([r['cleanup_sites'] for r in rows], [0, 0, 0])
        # Alfred: the two security fixtures' sites there (one gage), its brook and the extra gage.
        self.assertEqual([r['monitoring_sites'] for r in rows], [3, 2, 1])
        self.assertEqual(county['oil_gas_wells'], 4)
        self.assertEqual(county['monitoring_sites'], 6)
        self.assertEqual((rows[0]['area'], county['area']), (Decimal('100'), Decimal('300')))
        self.assertEqual([_density_text(v) for v in (None, Decimal('0'), Decimal('0.0025'), Decimal('0.005'), Decimal('1234.5'))],
                         ['—', '0.00', '<0.01', '<0.01', '1,234.50'])

    def test_exceedances_are_the_ones_a02_gives(self):
        for provisional in (False, True):
            for start in (START, date(2023, 1, 1)):
                with self.subTest(provisional=provisional, start=start):
                    rows, county = self.counts(provisional=provisional, start=start)
                    for row in [*rows, county]:
                        ids = [row['town'].pk] if row is not county else [self.alfred, self.almond, self.wellsville]
                        a02 = self.run_as('jordan', exceedance_summary, ids, None, start, END, provisional=provisional)
                        self.assertEqual(row['exceedances'], a02['exceedances'])
        self.assertEqual(self.counts()[1]['exceedances'], 4)
        self.assertEqual(self.counts(provisional=True)[1]['exceedances'], 5)


class ComparePageTests(CompareFixture):
    def test_only_analysts_and_above(self):
        self.assertEqual(self.get(URL, None).status_code, 302)
        self.assertEqual(self.get(URL, 'pat').status_code, 302)  # inactive: signed out
        for who in ('jordan', 'sam', 'kayden'):
            self.assertEqual(self.get(URL, who).status_code, 200)

    def test_the_tab_and_the_hub_card(self):
        self.assertIn('<a class="ae-tab" href="/analyze/compare/" aria-current="page">Compare towns</a>', self.page())
        self.assertIn('href="/analyze/compare/">Open compare towns</a>', self.page_hub())

    def page_hub(self):
        return self.get('/analyze/', 'jordan').content.decode()

    def test_a_first_visit_asks_for_towns_without_an_error(self):
        html = self.page()
        self.assertIn('Pick towns to compare', html)
        self.assertNotIn('ae-error-summary', html)
        self.assertNotIn('<table', html)

    def test_fewer_than_two_or_more_than_five_compares_nothing(self):
        html = self.page(towns(ALFRED))
        self.assertIn('Pick at least 2 towns to compare. You have 1.', html)
        self.assertIn('Add one more town', html)
        self.assertNotIn('<table', html)
        html = self.page(towns(ALFRED, ALFRED))
        self.assertIn('You have 1.', html)
        self.assertIn('choose towns from the list', self.page(towns(ALFRED, ALMOND, '36001000')))
        with mock.patch('web.analyze_views.MAX_TOWNS', 2):
            self.assertIn('choose up to 2 towns (you chose 3)', self.page(towns(ALFRED, ALMOND, WELLSVILLE)))

    def test_the_table_in_the_order_picked_with_the_county(self):
        head, rows = self.table(self.page(towns(WELLSVILLE, ALFRED)))
        self.assertEqual(head, ['Town', 'Oil and gas wells', 'Oil and gas wells per km²', 'Monitoring sites',
                                'Exceedances 2016–' + str(_today().year)])
        self.assertEqual(list(rows), ['Wellsville', 'Alfred', 'County'])
        self.assertEqual(rows['Alfred'], ['3', '0.03 /km²', '3', '2'])
        self.assertEqual(rows['Wellsville'], ['1', '&lt;0.01 /km²', '1', '1'])
        self.assertEqual(rows['County'][0], '4')

    def test_the_county_row_counts_every_town_not_only_those_picked(self):
        _, rows = self.table(self.page(towns(ALFRED, ALMOND)))
        # Wellsville's well, monitoring site and exceedance (2020) are in the county though it isn't picked.
        self.assertEqual(rows['County'], ['4', '0.01 /km²', '6', '4'])

    def test_the_measure_is_not_listed_twice(self):
        head, rows = self.table(self.page(towns(ALFRED, ALMOND) + '&measure=monitoring_sites'))
        self.assertEqual(head[1:3], ['Monitoring sites', 'Monitoring sites per km²'])
        self.assertEqual(len(head), 4)
        head, _ = self.table(self.page(towns(ALFRED, ALMOND) + '&measure=exceedances'))
        self.assertEqual(len(head), 4)
        self.assertEqual(head[3], 'Monitoring sites')

    def chart(self, query):
        found = re.search(r'<script id="compare-chart-data" type="application/json">(.*?)</script>', self.page(query), re.S)
        return json.loads(found.group(1))

    def test_the_chart_follows_the_measure_the_basis_and_the_order(self):
        data = self.chart(towns(ALMOND, ALFRED))
        self.assertEqual((data['towns'], data['values']), (['Almond', 'Alfred'], [0, 3]))
        data = self.chart(towns(ALMOND, ALFRED) + '&basis=per_km2')
        self.assertEqual(data['values'], [0, 0.03])
        self.assertIn('per km²', data['label'])
        self.assertEqual((data['whole'], self.chart(towns(ALMOND, ALFRED))['whole']), (False, True))
        self.assertEqual(self.chart(towns(ALMOND, ALFRED) + '&measure=spills')['values'], [1, 0])

    def test_dates_apply_to_exceedances_only(self):
        query = towns(ALFRED, WELLSVILLE) + '&from=2024-01-01&to=2024-12-31'
        _, rows = self.table(self.page(query + '&measure=exceedances'))
        self.assertEqual([rows['Alfred'][0], rows['Wellsville'][0]], ['1', '0'])
        head, rows = self.table(self.page(query + '&measure=oil_gas_wells'))
        self.assertEqual(rows['Alfred'][3], '2')                      # 2016 to today
        self.assertIn('Exceedances 2016–', head[4])
        self.assertIn('enter a date', self.page(towns(ALFRED, ALMOND) + '&measure=exceedances&from=soon'))
        self.assertNotIn('enter a date', self.page(towns(ALFRED, ALMOND) + '&from=soon'))

    def test_provisional_only_with_the_switch(self):
        query = towns(ALFRED, ALMOND) + '&measure=exceedances'
        self.assertEqual(self.table(self.page(query))[1]['Almond'][0], '1')
        html = self.page(query + '&provisional=1')
        self.assertEqual(self.table(html)[1]['Almond'][0], '2')
        self.assertIn('Includes provisional data', html)

    def test_bad_measure_or_basis(self):
        self.assertIn('choose a measure from the list', self.page(towns(ALFRED, ALMOND) + '&measure=pollution'))
        self.assertIn('choose raw counts or per km²', self.page(towns(ALFRED, ALMOND) + '&basis=per_head'))

    def test_the_picker_keeps_the_order(self):
        html = self.page(towns(WELLSVILLE, ALFRED))
        self.assertIn('data-ordered', html)
        self.assertEqual(re.findall(r'<input class="ae-checkbox" type="checkbox" name="town" value="(\d+)"', html),
                         [WELLSVILLE, ALFRED, ALMOND])

    def test_the_run_is_remembered(self):
        response = self.get(URL + towns(ALFRED, ALMOND), 'jordan')
        self.assertEqual(response.wsgi_request.session['analyze_last_run']['compare']['label'],
                         'Oil and gas wells · Alfred and Almond')


class CompareExportTests(CompareFixture):
    def export(self, data):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client()
        user = get_user_model().objects.using(DB).get(pk=self.jordan)
        client.force_login(user)
        pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        response = client.post('/analyze/compare/export/', data)
        cur.execute('RESET ROLE')
        return response

    def test_rows_attribution_and_log(self):
        response = self.export({'town': [WELLSVILLE, ALFRED], 'measure': 'oil_gas_wells'})
        lines = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        start = next(i for i, line in enumerate(lines) if line and line[0] == 'town')
        self.assertEqual(lines[start], ['town', 'town_fips', 'land_area_km2', 'measure', 'count', 'per_km2',
                                        'monitoring_sites', 'exceedances', 'exceedances_from', 'exceedances_to',
                                        'source', 'retrieved'])
        body = lines[start + 1:]
        self.assertEqual([row[0] for row in body], ['Wellsville', 'Alfred', 'Test County (all towns)'])
        self.assertEqual(body[1][1:8], [ALFRED, '100', 'Oil and gas wells', '3', '0.03', '3', '2'])
        header = '\n'.join(line[0] for line in lines[:start])
        self.assertIn('# Source: Test source. Test', header)
        self.assertIn('# Source: Census TIGER/Line 2025.', header)
        self.assertIn('Test source', body[0][10])
        log = ExportLog.objects.using(DB).get()
        self.assertEqual((log.tool, log.row_count), ('compare', 3))

    def test_bad_filters_send_the_user_back(self):
        response = self.export({'town': [ALFRED]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(ExportLog.objects.using(DB).count(), 0)
