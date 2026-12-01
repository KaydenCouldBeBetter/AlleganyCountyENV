"""G-12 Data sources (templates/pages/sources.html): one row per source, with its terms, attribution and the date
public.source_last_retrieved (0025) gives."""
import re

from django.db import connections

from core.models import DataSource

from .base import DB, PageTestCase


class SourcesPageTests(PageTestCase):
    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur

    def add_source(self, name, home_url='', terms='Free to use.', terms_url='', attribution='Credit them.'):
        return self.sql('INSERT INTO core_datasource (name, home_url, terms, terms_url, attribution) '
                        'VALUES (%s, %s, %s, %s, %s) RETURNING id',
                        [name, home_url, terms, terms_url, attribution]).fetchone()[0]

    def run_for(self, source, status, finished):
        self.sql("INSERT INTO core_importrun (data_source_id, run_by_id, started_at, finished_at, status, rows_added, "
                 "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) "
                 "VALUES (%s, %s, %s, %s, %s, 0, 0, 0, 0, '', '')", [source, self.sam, finished, finished, status])

    def html(self, who=None):
        response = self.get('/sources/', who)
        self.assertEqual(response.status_code, 200)
        return response.content.decode().split('<main', 1)[1].split('</main>', 1)[0]

    def rows(self, who=None):
        """{source name: [its cells' HTML]} for the table."""
        body = re.search(r'<tbody>(.*?)</tbody>', self.html(who), re.S).group(1)
        found = {}
        for row in re.findall(r'<tr>(.*?)</tr>', body, re.S):
            cells = [c.strip() for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.S)]
            found[re.sub(r'<[^>]+>', '', cells[0]).strip()] = cells
        return found

    def test_every_role_gets_a_row_for_each_source(self):
        for who in (None, 'jordan', 'sam', 'kayden'):
            with self.subTest(who=who):
                rows = self.rows(who)
                for name in ('Census TIGER/Line 2025', 'USGS Water Data APIs', 'Water Quality Portal', 'Test source'):
                    self.assertIn(name, rows)

    def test_a_row_gives_what_it_provides_terms_and_the_exact_attribution(self):
        stored = self.sql("SELECT terms, terms_url, attribution, home_url FROM core_datasource "
                          "WHERE name = 'Census TIGER/Line 2025'").fetchone()
        cells = self.rows()['Census TIGER/Line 2025']
        self.assertIn(f'href="{stored[3]}"', cells[0])
        self.assertEqual(cells[1], 'Town boundaries')
        self.assertIn(stored[0], cells[2])
        self.assertIn(f'href="{stored[1]}"', cells[2])
        self.assertEqual(cells[3], stored[2])
        self.assertIn('In use', cells[5])

    def test_every_seeded_source_says_what_we_use(self):
        seeded = self.sql("SELECT name FROM core_datasource WHERE name <> 'Test source'").fetchall()
        self.sql('UPDATE core_site SET data_source_id = (SELECT id FROM core_datasource WHERE name = %s) '
                 'WHERE id = %s', [DataSource.MANUAL, self.alfred_site])  # so Manual entry is shown too
        rows = self.rows()
        for (name,) in seeded:
            with self.subTest(source=name):
                self.assertNotEqual(rows[name.replace('&', '&amp;')][1], 'Not described')

    def test_a_source_we_have_no_text_for_has_no_empty_links(self):
        cells = self.rows()['Test source']
        self.assertEqual(cells[0], 'Test source')
        self.assertEqual(cells[1], 'Not described')
        self.assertNotIn('<a', cells[2])

    def test_text_from_the_database_is_escaped(self):
        self.add_source('<i>Odd</i>', terms='<script>x()</script>', attribution='<b>Credit</b>')
        html = self.html()
        for markup in ('<i>Odd', '<script>x()', '<b>Credit'):
            self.assertNotIn(markup, html)
        self.assertIn('&lt;b&gt;Credit&lt;/b&gt;', html)

    def test_manual_entry_appears_only_once_used(self):
        self.assertNotIn(DataSource.MANUAL, self.rows())
        self.sql('UPDATE core_site SET data_source_id = (SELECT id FROM core_datasource WHERE name = %s) '
                 'WHERE id = %s', [DataSource.MANUAL, self.alfred_site])
        self.assertIn(DataSource.MANUAL, self.rows())

    def test_last_retrieved_is_the_latest_successful_run_in_eastern_time(self):
        source = self.add_source('Dated source')
        self.assertEqual(self.rows()['Dated source'][4], 'Not recorded')
        self.run_for(source, 'failed', '2026-03-01 12:00+00')
        self.assertEqual(self.rows()['Dated source'][4], 'Not recorded')
        self.run_for(source, 'succeeded', '2026-01-05 12:00+00')
        self.run_for(source, 'succeeded', '2026-02-02 03:00+00')  # 10 PM on Feb 1 in New York
        self.run_for(source, 'failed', '2026-03-02 12:00+00')
        for who in (None, 'kayden'):
            with self.subTest(who=who):
                self.assertEqual(self.rows(who)['Dated source'][4], '2026-02-01')

    def test_climate_data_is_planned_until_its_source_exists(self):
        cells = self.rows()['NOAA NCEI — GHCN-Daily']
        self.assertEqual(cells[4], '—')
        self.assertIn('Planned', cells[5])
        self.add_source('NOAA GHCN-Daily')
        rows = self.rows()
        self.assertNotIn('NOAA NCEI — GHCN-Daily', rows)
        self.assertIn('In use', rows['NOAA GHCN-Daily'][5])

    def test_standards_and_map_tiles_are_listed_under_the_table(self):
        after = self.html().split('</table>', 1)[1]
        self.assertIn('6 NYCRR Parts 701, 703 and 800–941', after)
        self.assertIn('href="https://www.openstreetmap.org/copyright"', after)
        self.assertNotIn('40 CFR', after)

    def test_the_footer_links_to_it(self):
        footer = self.get('/methods/').content.decode().split('<footer', 1)[1]
        self.assertIn('<a href="/sources/">All sources, terms and attribution</a>', footer)
        self.assertIn('<a href="/sources/">Data sources</a>', footer)
