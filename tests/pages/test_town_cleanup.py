"""P-03: the town's cleanup sites as a list, so they aren't only markers on a map (NFR A2, Phase 6 F5)."""
import re

from django.db import connections

from .base import DB, PageTestCase

ALFRED, ALMOND = '/towns/9900101000/', '/towns/9900102000/'


class CleanupListTests(PageTestCase):
    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else cur.rowcount

    def add(self, name, number, lon=-107.95, program='HW', site_class='04', precision='exact', detail=True):
        source = self.sql("SELECT id FROM core_datasource WHERE name = 'NYS DEC Environmental Remediation Sites'")[0][0]
        site = self.sql(
            'INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location, '
            "location_precision) VALUES (%s, 'remediation_site', %s, %s, '', ST_SetSRID(ST_MakePoint(%s, 42.2), 4326), "
            '%s) RETURNING id', [name, source, number, lon, precision])[0][0]
        if detail:
            self.sql('INSERT INTO core_remediationdetail (site_id, site_type_code, dec_site_number, program, '
                     "classification, status) VALUES (%s, 'remediation_site', %s, %s, %s, '')",
                     [site, number, program, site_class])
        return site

    def section(self, path=ALFRED, who=None):
        html = self.get(path, who).content.decode()
        found = re.search(r'<section[^>]*aria-labelledby="cleanup-title">(.*?)</section>', html, re.S)
        return found and found.group(1)

    def rows(self, path=ALFRED):
        body = re.search(r'<tbody>(.*?)</tbody>', self.section(path), re.S).group(1)
        return [[' '.join(re.sub(r'<[^>]+>', ' ', c).split()) for c in re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)]
                for r in re.findall(r'<tr>(.*?)</tr>', body, re.S)]

    def test_no_section_until_cleanup_data_is_loaded(self):
        self.assertIsNone(self.section())

    def test_everyone_gets_the_towns_sites_with_decs_words_and_a_link(self):
        beta = self.add('Beta dump', '902002', program='BCP', site_class='C')
        alpha = self.add('Alpha refinery', '902001')
        self.add('Elsewhere', '902003', lon=-107.85)
        for who in (None, 'jordan', 'kayden'):
            with self.subTest(who=who):
                self.assertEqual(len(re.findall(r'<tr>', self.section(who=who).split('<tbody>')[1])), 2)
        rows = self.rows()
        self.assertEqual([r[0] for r in rows], ['Alpha refinery', 'Beta dump'])
        self.assertEqual(rows[0][1], '902001')
        self.assertIn('State Superfund', rows[0][2])
        self.assertEqual(rows[0][3], '04: Properly closed; requires continued site management')
        self.assertEqual(rows[1][3], 'C: Completed')
        html = self.section()
        self.assertIn(f'href="/sites/{alpha}/"', html)
        self.assertIn(f'href="/sites/{beta}/"', html)

    def test_it_names_the_source_with_its_exact_attribution_and_date(self):
        self.add('Alpha refinery', '902001')
        name, attribution, source = self.sql("SELECT name, attribution, id FROM core_datasource WHERE name = "
                                             "'NYS DEC Environmental Remediation Sites'")[0]
        self.assertNotIn('retrieved', self.section())
        self.sql("INSERT INTO core_importrun (data_source_id, run_by_id, started_at, finished_at, status, rows_added, "
                 "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s, %s, "
                 "'2026-11-24 15:00+00', '2026-11-24 15:00+00', 'succeeded', 1, 0, 0, 0, '', '')", [source, self.sam])
        said = ' '.join(self.section().split())
        self.assertIn(attribution, said)
        self.assertIn('retrieved 2026-11-24', said)

    def test_a_site_known_only_to_its_town_says_so_and_gives_no_point(self):
        self.add('Somewhere', '902009', precision='town')
        said = self.section()
        self.assertIn('Location known only to the town', said)
        self.assertNotIn('-107.95', said)
        self.assertNotIn('42.2', said)

    def test_missing_details_and_unknown_codes_are_not_guessed(self):
        self.add('Bare', '902004', detail=False)
        self.add('Odd', '902005', program='ZZ', site_class='QQ')
        rows = self.rows()
        self.assertEqual(rows[0][1:4], ['902004', 'Not reported', 'Not reported'])
        self.assertIn('not in DEC’s dictionary', rows[1][3])

    def test_a_town_without_one_says_so_once_the_county_has_some(self):
        self.add('Alpha refinery', '902001')
        self.assertIn('No cleanup sites are recorded in this town.', self.section(ALMOND))
        self.assertNotIn('<table', self.section(ALMOND))

    def test_names_are_escaped(self):
        self.add('<b>x</b>', '902006')
        self.assertNotIn('<b>x</b>', self.section())
