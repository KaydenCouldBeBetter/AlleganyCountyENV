"""NFR U2, units always shown, on the public analysis pages and their CSV files (docs/phase-6-testing.md).

Every figure a reader takes as a measurement is checked against the unit the database holds for its measure, not a
hard-coded one, so a page that showed the wrong unit would fail too. test_site.py and test_town.py assert units on
the site and town pages; the staff pages are in tests/security/test_staff_units.py.
"""
import csv
import io

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client

from tests.security.base import pass_second_step

from .base import DB
from .test_analyze_exceedances import ExceedanceFixture, table_rows
from .test_analyze_trends import TrendFixture


def logged_in(fixture, who='jordan'):
    """A client signed in as a fixture user, on the rolled-back connection, acting as envdb_web."""
    cur = connections[DB].cursor()
    cur.execute('RESET ROLE')
    client = Client()
    user = get_user_model().objects.using(DB).get(pk=fixture.users[who])
    client.force_login(user)
    pass_second_step(client, user)
    cur.execute('SET LOCAL ROLE envdb_web')
    return client


def csv_rows(content):
    """(columns, [dict per data row]) of an exported file, skipping its '#' header lines."""
    lines = [line for line in csv.reader(io.StringIO(content.decode('utf-8-sig'))) if line and not line[0].startswith('#')]
    return lines[0], [dict(zip(lines[0], row)) for row in lines[1:]]


def unit_of(measure_by, key):
    """The unit symbol the database holds for a measure, by name or by code."""
    cur = connections[DB].cursor()
    cur.execute('RESET ROLE')
    cur.execute(f'SELECT p.{measure_by}, u.symbol FROM core_parameter p JOIN core_unit u ON u.id = p.canonical_unit_id')
    return dict(cur.fetchall())[key]


class ExceedanceUnitTests(ExceedanceFixture):
    def test_every_value_and_limit_and_difference_on_the_page_names_its_measures_unit(self):
        rows = table_rows(self.get('/analyze/exceedances/', 'jordan').content.decode())
        self.assertEqual(len(rows), 4)
        for when, _site, measure, value, standard, by_how_much, *_ in rows:
            unit = unit_of('name', measure)
            with self.subTest(row=f'{when} {measure}'):
                self.assertIn(unit, value)
                self.assertIn(unit, standard)
                if not by_how_much.startswith('Not worked out'):     # a bound has no difference to give a unit to
                    self.assertIn(unit, by_how_much)

    def test_the_csv_names_the_unit_of_every_row_and_it_is_the_measures_own(self):
        columns, rows = csv_rows(logged_in(self).post('/analyze/exceedances/export/', {}).content)
        self.assertIn('unit', columns)
        self.assertEqual(len(rows), 4)
        for row in rows:
            with self.subTest(row=f"{row['date']} {row['measure_code']}"):
                self.assertEqual(row['unit'], unit_of('code', row['measure_code']))
                self.assertTrue(row['unit'])


class TrendUnitTests(TrendFixture):
    def test_every_mean_in_the_table_carries_the_series_unit(self):
        html = self.page(f'?series={self.series}')
        table = html[html.index('id="trend-table"'):]
        means = table_rows(table)
        self.assertEqual(len(means), 10)
        for label, _period, mean, _readings in means:
            with self.subTest(year=label):
                self.assertTrue(mean.endswith(' ft³/s'), mean)
        self.assertEqual(unit_of('name', 'Streamflow (discharge)'), 'ft³/s')

    def test_the_csv_names_the_unit_on_every_row(self):
        _, rows = csv_rows(logged_in(self).post('/analyze/trends/export/', {'series': self.series}).content)
        self.assertEqual(len(rows), 10)
        self.assertEqual({row['unit'] for row in rows}, {'ft³/s'})
