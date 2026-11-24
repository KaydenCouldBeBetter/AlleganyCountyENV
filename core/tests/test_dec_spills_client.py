"""DEC spills client tests: saved real rows (core/tests/fixtures/dec_spills/) and a fake transport. No network, no
database. The fixture holds the 7 rows data.ny.gov returned on Nov 24, 2026 for three Allegany spills:
9975675 (Wellsville, 50 gallons of waste oil), 0210544 (county-level SWIS 0200, three materials, one reported at
20 gallons) and 0111273 (Andover, BTEX, gasoline and MTBE, quantities unknown: DEC writes 0)."""
import json
import urllib.parse
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.test import SimpleTestCase

from core.importers.dec_spills import COLUMNS, DecSpillsClient, SpillRecord
from core.importers.socrata import SocrataError

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'dec_spills' / 'allegany_sample.json'
ROWS = json.loads(FIXTURE.read_bytes())


class FakeTransport:
    def __init__(self, *pages):
        self.pages = [json.dumps(p).encode() for p in pages]
        self.urls = []

    def __call__(self, url, headers, timeout):
        self.urls.append(url)
        return 200, {}, self.pages.pop(0)

    def query(self, i):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.urls[i]).query))


def fetch(*pages, county='36003', **options):
    transport = FakeTransport(*pages)
    client = DecSpillsClient(transport=transport, sleep=lambda s: None, **options)
    return client.county_spills(county), transport


class GroupingTests(SimpleTestCase):
    def test_rows_of_a_spill_become_one_record(self):
        (records, problems), _ = fetch(ROWS)
        self.assertEqual(problems, [])
        self.assertEqual({r.spill_number: r for r in records}['0111273'], SpillRecord(
            spill_number='0111273', swis_code='0230', spill_date=date(2002, 2, 27), close_date=date(2009, 6, 3),
            materials=('BTEX', 'gasoline', 'MTBE (methyl-tert-butyl ether)'), quantity_gallons=None))

    def test_zero_means_unknown_and_only_positive_gallons_count(self):
        """DEC's dictionary: quantity 'If unknown: 0'."""
        (records, _), _ = fetch(ROWS)
        gallons = {r.spill_number: r.quantity_gallons for r in records}
        self.assertEqual(gallons, {'0111273': None, '0210544': Decimal('20.00'), '9975675': Decimal('50.00')})

    def test_gallons_add_up_and_pounds_are_not_converted(self):
        rows = [{**ROWS[0], 'material_name': 'diesel', 'quantity': '5'},
                {**ROWS[0], 'material_name': 'sludge', 'quantity': '300', 'units': 'Pounds'}, ROWS[0]]
        (records, _), _ = fetch(rows)
        self.assertEqual((records[0].quantity_gallons, records[0].materials),
                         (Decimal('55'), ('diesel', 'sludge', 'waste oil/used oil')))

    def test_a_spill_split_across_pages_is_still_one_record(self):
        """Spill 0111273's three rows are 5-7: a page of 5 cuts it in two."""
        (records, _), transport = fetch(ROWS[:5], ROWS[5:], page_limit=5)
        self.assertEqual(len(records), 3)
        self.assertEqual(len({r.spill_number: r for r in records}['0111273'].materials), 3)
        self.assertEqual(len(transport.urls), 2)

    def test_a_spill_whose_rows_disagree_is_reported_not_guessed(self):
        (records, problems), _ = fetch([*ROWS, {**ROWS[4], 'swis_code': '0270'}])
        self.assertNotIn('0111273', {r.spill_number for r in records})
        self.assertEqual(problems, ['spill 0111273: its rows disagree on swis_code (0230, 0270)'])

    def test_rows_without_a_usable_spill_number_are_problems(self):
        (records, problems), _ = fetch([ROWS[0], {'spill_number': ''}, 'junk'])
        self.assertEqual(len(records), 1)
        self.assertEqual(problems, ["a row with spill number ''", 'a row that is not a JSON object'])


class QueryTests(SimpleTestCase):
    def test_selects_by_the_counties_swis_code_never_by_name(self):
        """D20/D67: Allegany's SWIS county code is 02."""
        _, transport = fetch(ROWS)
        query = transport.query(0)
        self.assertEqual(query['$where'], "starts_with(swis_code, '02')")
        self.assertEqual(query['$order'], ':id')

    def test_never_asks_for_facility_names_or_streets(self):
        """D68: for private dwellings they can name the household."""
        _, transport = fetch(ROWS)
        self.assertEqual(transport.query(0)['$select'].split(','), list(COLUMNS))
        self.assertFalse({'program_facility_name', 'street_1', 'street_2', 'locality', 'zip_code'} & set(COLUMNS))

    def test_a_county_without_a_swis_table_is_refused_before_any_request(self):
        transport = FakeTransport()
        with self.assertRaisesMessage(SocrataError, 'No SWIS town table for county 36101'):
            DecSpillsClient(transport=transport).county_spills('36101')
        self.assertEqual(transport.urls, [])
