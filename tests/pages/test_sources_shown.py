"""Manual entry (0030) is named beside the other sources only once someone can see something it supplied."""
import csv
import io

from django.db import connections

from core.models import DataSource

from .base import DB, PageTestCase


class ManualSourceShownTests(PageTestCase):
    def setUp(self):
        super().setUp()
        self.manual = self.sql('SELECT id FROM core_datasource WHERE name = %s', [DataSource.MANUAL]).fetchone()[0]

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur

    def footer_names(self, who=None):
        return [s.name for s in self.get('/methods/', who).context['footer_sources']]

    def csv_attribution(self):
        return list(csv.reader(io.StringIO(self.get('/towns.csv').content.decode('utf-8-sig'))))[1][-1]

    def enter_reading(self, status):
        return self.sql(
            "INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, "
            "status, reject_reason) VALUES (%s, %s, now(), 5, %s, %s, %s, '') RETURNING id",
            [self.alfred_site, self.param, self.manual, self.sam, status]).fetchone()[0]

    def test_it_is_not_named_while_it_supplies_nothing(self):
        self.assertNotIn(DataSource.MANUAL, self.footer_names())
        self.assertIn('Test source', self.footer_names())
        self.assertIn('Census TIGER/Line 2025', self.footer_names())  # boundaries: no site or reading uses it
        self.assertNotIn('data stewards', self.csv_attribution())

    def test_a_provisional_reading_shows_it_to_an_analyst_and_a_validated_one_to_everyone(self):
        reading = self.enter_reading('provisional')
        self.assertNotIn(DataSource.MANUAL, self.footer_names())
        self.assertIn(DataSource.MANUAL, self.footer_names('jordan'))
        self.sql("UPDATE core_observation SET status = 'validated' WHERE id = %s", [reading])
        self.assertIn(DataSource.MANUAL, self.footer_names())
        self.assertIn('data stewards', self.csv_attribution())

    def test_a_site_shows_it(self):
        self.sql('UPDATE core_site SET data_source_id = %s WHERE id = %s', [self.manual, self.alfred_site])
        self.assertIn(DataSource.MANUAL, self.footer_names())
