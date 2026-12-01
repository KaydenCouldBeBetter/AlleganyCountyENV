"""A-07 CSV export (web/export.py, web.analyze_views.export; docs/session-9-analyst-plan.md, step 6), on the A-02
fixture: the file, its provenance and attribution, the export log row written in the same transaction, and who may
download."""
import csv
import hashlib
import io
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connections
from django.test import Client, SimpleTestCase

from core.models import ExportLog
from tests.security.base import pass_second_step
from web.export import build_csv, cell

from .base import DB
from .test_analyze import FIPS
from .test_analyze_exceedances import ExceedanceFixture

URL = '/analyze/exceedances/export/'


def read_csv(content):
    """(header lines without '# ', column names, rows) of an exported file."""
    text = content.decode('utf-8-sig')
    lines = list(csv.reader(io.StringIO(text)))
    header = [line[0][2:] for line in lines if line and line[0].startswith('# ')]
    return header, lines[len(header)], lines[len(header) + 1:]


class ExportTests(ExceedanceFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        # Wellsville's 2020 reading came from an import run, with its own record id at the source.
        cur.execute("INSERT INTO core_importrun (data_source_id, started_at, finished_at, status, rows_added, rows_updated, "
                    "rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s, '2026-03-02 15:00+00', "
                    "'2026-03-02 15:05+00', 'succeeded', 1, 0, 0, 0, '', '') RETURNING id", [cls.source])
        cls.import_run = cur.fetchone()[0]
        cur.execute("UPDATE core_observation SET import_run_id = %s, source_record_id = 'REC-260' WHERE id = %s",
                    [cls.import_run, cls.cl_260])

    def post(self, data, who='jordan', path=URL):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client()
        if who:
            user = get_user_model().objects.using(DB).get(pk=self.users[who])
            client.force_login(user)
            pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        return client.post(path, data)

    def logs(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        return list(ExportLog.objects.using(DB).order_by('pk'))

    def test_get_shows_what_the_file_will_hold_and_downloads_nothing(self):
        r = self.get(f'{URL}?town={FIPS["Alfred"]}&page=2', 'jordan')
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('Content-Disposition', r)
        self.assertIn('<h1>Export 2 exceedances as CSV</h1>', html)
        self.assertIn(f'<input type="hidden" name="town" value="{FIPS["Alfred"]}">', html)
        self.assertNotIn('name="page"', html)
        self.assertIn('<b>Filters:</b> Alfred, 2016–', html)
        self.assertIn('Exports are logged.', html)
        self.assertEqual(self.logs(), [])

    def test_post_downloads_every_row_and_logs_it(self):
        r = self.post({'town': list(FIPS.values())})
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
        self.assertRegex(r['Content-Disposition'], r'^attachment; filename="allegany-exceedances-\d{4}-\d\d-\d\d\.csv"$')
        header, columns, rows = read_csv(r.content)
        self.assertEqual(columns[:4], ['date', 'site', 'site_id_at_source', 'town'])
        self.assertEqual(columns[-4:], ['source', 'source_record_id', 'import_run', 'retrieved'])
        self.assertEqual([row[0] for row in rows], ['2024-07-01', '2023-05-01', '2022-07-10', '2020-03-03'])
        self.assertIn('Data: validated readings only', header)
        self.assertIn('Source: Test source. Test', header)       # the source's attribution, as stored
        self.assertTrue(any('not findings of a violation' in line for line in header))
        [log] = self.logs()
        self.assertEqual((log.user_id, log.role, log.tool, log.row_count), (self.jordan, 'analyst', 'exceedances', 4))
        self.assertEqual(log.file_sha256, hashlib.sha256(r.content).hexdigest())
        self.assertRegex(log.filters['label'], r'^Alfred, Almond and Wellsville, 2016–\d{4}$')
        self.assertEqual(log.filters['params'], {'town': list(FIPS.values())})

    def test_each_row_carries_its_provenance(self):
        _, columns, rows = read_csv(self.post({}).content)
        by_date = {row[0]: dict(zip(columns, row)) for row in rows}
        imported = by_date['2020-03-03']
        self.assertEqual((imported['source'], imported['source_record_id'], imported['import_run'], imported['retrieved']),
                         ('Test source', 'REC-260', str(self.import_run), '2026-03-02'))
        self.assertEqual((imported['value'], imported['limit'], imported['difference'], imported['ratio']),
                         ('260', '250', '10', '1.04'))
        mean = by_date['2022-07-10']
        self.assertEqual((mean['statistic'], mean['readings_in_mean'], mean['source_record_id'], mean['import_run']),
                         ('daily_mean', '2', '', ''))
        self.assertEqual(by_date['2023-05-01']['town_fips'], FIPS['Alfred'])

    def test_provisional_rows_only_when_switched_on_and_marked(self):
        header, columns, rows = read_csv(self.post({'provisional': '1'}).content)
        status = [dict(zip(columns, row))['data_status'] for row in rows]
        self.assertEqual(status.count('provisional'), 1)
        self.assertIn('Data: validated and provisional readings (provisional rows say so in data_status; they may change)',
                      header)
        self.assertTrue(self.logs()[0].filters['provisional'])

    def test_the_file_matches_the_page_filters(self):
        _, _, rows = read_csv(self.post({'measure': str(self.cl), 'from': '2024-01-01'}).content)
        self.assertEqual([row[0] for row in rows], ['2024-07-01'])

    def test_no_file_without_its_log_row(self):
        """The log row is written before the file is sent, in the same transaction: here the database refuses it
        (a role that is not the user's, 0009 own_insert), so the request fails and nothing is downloaded or kept."""
        real = ExportLog.objects.create
        with mock.patch.object(ExportLog.objects, 'create', side_effect=lambda **kw: real(**{**kw, 'role': 'admin'})):
            with self.assertRaises(DatabaseError):
                self.post({})
        self.assertEqual(self.logs(), [])

    def test_public_cannot_export(self):
        r = self.post({}, who=None)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/accounts/login/'))
        self.assertEqual(self.logs(), [])

    def test_unknown_tool_is_a_404(self):
        self.assertEqual(self.get('/analyze/composite/export/', 'jordan').status_code, 404)

    def test_bad_filters_go_back_to_the_form(self):
        r = self.get(f'{URL}?from=2025-01-01&to=2024-01-01', 'jordan')
        self.assertEqual((r.status_code, r['Location']), (302, '/analyze/exceedances/?from=2025-01-01&to=2024-01-01'))

    def test_the_hub_lists_the_export(self):
        self.post({'town': FIPS['Alfred']})
        html = self.get('/analyze/', 'jordan').content.decode()
        self.assertRegex(html, r'<td>Exceedances</td><td>Alfred, 2016–\d{4}</td><td class="ae-num">2</td>')

    def test_the_page_offers_the_dialog_with_the_same_filters(self):
        html = self.get(f'/analyze/exceedances/?town={FIPS["Alfred"]}&provisional=1&page=1', 'jordan').content.decode()
        self.assertIn(f'href="{URL}?town={FIPS["Alfred"]}&amp;provisional=1" data-export-open>', html)
        dialog = html[html.index('<dialog'):html.index('</dialog>')]
        self.assertIn(f'<form method="post" action="{URL}">', dialog)
        self.assertIn('name="csrfmiddlewaretoken"', dialog)
        self.assertIn(f'<input type="hidden" name="town" value="{FIPS["Alfred"]}">', dialog)
        self.assertIn('<input type="hidden" name="provisional" value="1">', dialog)
        self.assertNotIn('name="page"', dialog)
        self.assertIn('/static/js/analyze-export.js', html)


class CsvTests(SimpleTestCase):
    def test_text_that_could_be_a_formula_is_neutralised(self):
        for text in ('=HYPERLINK("http://x")', '+1', '-2', '@SUM(A1)', '\tx', '\rx'):
            with self.subTest(text=text):
                self.assertEqual(cell(text), "'" + text)
        self.assertEqual(cell('Dyke Creek'), 'Dyke Creek')

    def test_numbers_keep_their_sign_and_lose_trailing_zeros(self):
        from decimal import Decimal
        self.assertEqual(cell(Decimal('-0.400000')), '-0.4')
        self.assertEqual(cell(Decimal('250.000000')), '250')
        self.assertEqual(cell(None), '')

    def test_layout(self):
        content = build_csv(['Filters: Alfred, 2016–2026'], ['a', 'b'], [['x, y', 1]])
        self.assertTrue(content.startswith('﻿'.encode()))
        self.assertEqual(content.decode('utf-8-sig'), '"# Filters: Alfred, 2016–2026"\r\na,b\r\n"x, y",1\r\n')
