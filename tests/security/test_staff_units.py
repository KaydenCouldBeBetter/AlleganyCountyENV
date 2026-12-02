"""NFR U2, units always shown, on the staff pages (docs/phase-6-testing.md): the review queue, the change page, the
add form's list of measures, and the parameters list. Public pages are in tests/pages/test_units_shown.py.

Readings are put on four of the seeded measures, each with a different unit, and every page is checked against the
unit the database holds, so one unit shown for all would fail.
"""
import html
import re

from .test_observation_queue import COLUMNS, URL, QueueCase

# code: value. Four units: µg/L, pH units, °C and ft³/s.
READINGS = {'arsenic': 3, 'ph': 7, 'water_temperature': 12, 'streamflow': 40}


def visible(response):
    main = response.content.decode()
    main = main[main.find('<main'):main.find('</main>')]
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', main))).strip()


class StaffUnitTests(QueueCase):
    def setUp(self):
        super().setUp()
        self.ids = {}
        for code, value in READINGS.items():
            symbol, param = self.sql('SELECT u.symbol, p.id FROM core_parameter p JOIN core_unit u '
                                     'ON u.id = p.canonical_unit_id WHERE p.code = %s', [code])[0]
            self.ids[code] = (self.one(
                # Entered by hand: the queue hides USGS provisional readings by default, and these should show.
                'INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, '
                "entered_by_id, status, reject_reason) VALUES (%s, %s, '2026-10-14 14:20+00', %s, %s, %s, "
                "'provisional', '') RETURNING id",
                [self.alfred_site, param, value, self.manual, self.users['sam']]), symbol, value)

    def test_the_four_units_really_differ(self):
        self.assertEqual(len({symbol for _, symbol, _ in self.ids.values()}), 4)

    def test_the_queue_gives_each_reading_its_own_measures_unit(self):
        response = self.get('kayden')
        columns = zip(*[self.col(response, name) for name in COLUMNS])
        shown = {int(row[0]): row[COLUMNS.index('value_text')] for row in columns}
        for code, (pk, symbol, value) in self.ids.items():
            with self.subTest(measure=code):
                self.assertEqual(shown[pk], f'{value} {symbol}')

    def test_the_change_page_gives_the_current_value_its_unit(self):
        for code, (pk, symbol, value) in self.ids.items():
            with self.subTest(measure=code):
                page = visible(self.get('sam', f'{URL}{pk}/change/'))
                self.assertIn(f'Value: {value} {symbol}', page)

    def test_the_add_form_lists_every_measure_with_its_unit(self):
        measures = self.sql('SELECT p.name, u.symbol FROM core_parameter p JOIN core_unit u ON u.id = p.canonical_unit_id')
        self.assertGreaterEqual(len(measures), 17)
        page = html.unescape(self.get('sam', f'{URL}add/').content.decode())
        for name, symbol in measures:
            with self.subTest(measure=name):
                self.assertRegex(page, rf'>\s*{re.escape(name)} \({re.escape(symbol)}, ')


class ParameterListTests(QueueCase):
    url = '/staff/core/parameter/'

    def test_each_row_shows_the_unit_the_database_holds_beside_its_range(self):
        stored = dict(self.sql('SELECT p.code, u.symbol FROM core_parameter p JOIN core_unit u '
                               'ON u.id = p.canonical_unit_id'))
        response = self.get('kayden')
        codes, units = self.col(response, 'code'), self.col(response, 'canonical_unit')
        self.assertEqual(len(codes), len(stored))
        self.assertEqual(dict(zip(codes, units)), stored)
