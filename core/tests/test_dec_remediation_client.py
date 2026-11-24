"""DEC remediation sites client tests: saved real rows (core/tests/fixtures/dec_remediation/) and a fake transport.
No network, no database. The fixture holds the 17 rows data.ny.gov returned on Nov 23, 2026 for two Allegany sites,
Belmont BOCES (902016, HW, class C) and Allegany Bitumens Belmont Asphalt Plant (C902019, BCP, class C): one row
per control, operable unit and contaminant, which the client groups into one record per site."""
import json
import urllib.parse
from pathlib import Path

from django.test import SimpleTestCase

from core.importers.dec_remediation import (COLUMNS, PROGRAM_TYPES, SITE_CLASSES, DecRemediationClient,
                                            RemediationRecord)
from core.importers.socrata import SocrataError

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'dec_remediation' / 'allegany_sample.json'
ROWS = json.loads(FIXTURE.read_bytes())
BOX = (-78.3093, 41.9982, -77.7230, 42.5218)   # Allegany's extent: west, south, east, north


def ok(body):
    return 200, {}, json.dumps(body).encode()


class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def __call__(self, url, headers, timeout):
        self.urls.append(url)
        return self.responses.pop(0)

    def query(self, i):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.urls[i]).query))


def fetch(*pages, **options):
    transport = FakeTransport(*[ok(p) for p in pages])
    client = DecRemediationClient(transport=transport, sleep=lambda s: None, **options)
    return client.sites_in_box(*BOX), transport


class GroupingTests(SimpleTestCase):
    def test_rows_of_a_site_become_one_record(self):
        (records, problems), _ = fetch(ROWS)
        self.assertEqual(problems, [])
        self.assertEqual(records, [
            RemediationRecord('902016', 'Belmont BOCES', 'HW', 'C', 42.236282559, -78.034793069, 'Allegany'),
            RemediationRecord('C902019', 'Allegany Bitumens Belmont Asphalt Plant', 'BCP', 'C', 42.232497222,
                              -78.05015, 'Allegany'),
        ])

    def test_a_site_split_across_pages_is_still_one_record(self):
        (records, _), transport = fetch(ROWS[:10], ROWS[10:], page_limit=10)
        self.assertEqual([r.program_number for r in records], ['902016', 'C902019'])
        self.assertEqual(len(transport.urls), 2)

    def test_a_site_whose_rows_disagree_is_reported_not_guessed(self):
        rows = [*ROWS, {**ROWS[0], 'siteclass': '02'}]
        (records, problems), _ = fetch(rows)
        self.assertEqual([r.program_number for r in records], ['C902019'])
        self.assertEqual(problems, ['site 902016: its rows disagree on siteclass (02, C)'])

    def test_blank_values_do_not_count_as_disagreeing(self):
        rows = [*ROWS, {'program_number': '902016', 'siteclass': ''}]
        (records, problems), _ = fetch(rows)
        self.assertEqual((len(records), problems), (2, []))

    def test_missing_or_impossible_locations_become_none(self):
        for lat, lon in [(None, None), ('0', '0'), ('-78.03', '242.23')]:
            rows = [{**r, 'latitude': lat, 'longitude': lon} for r in ROWS if r['program_number'] == '902016']
            with self.subTest(lat=lat, lon=lon):
                (records, _), _ = fetch(rows)
                self.assertEqual((records[0].lat, records[0].lon), (None, None))

    def test_rows_without_a_usable_site_code_are_problems(self):
        (records, problems), _ = fetch([ROWS[0], {'program_number': ''}, {'program_number': 'X' * 21}, 'junk'])
        self.assertEqual(len(records), 1)
        self.assertEqual(problems, ["a row with program number ''", f"a row with program number {'X' * 21!r}",
                                    'a row that is not a JSON object'])

    def test_fixture_codes_are_in_decs_dictionary(self):
        self.assertTrue({r['program_type'] for r in ROWS} <= set(PROGRAM_TYPES))
        self.assertTrue({r['siteclass'] for r in ROWS} <= set(SITE_CLASSES))


class QueryTests(SimpleTestCase):
    def test_selects_by_the_box_never_by_county_name(self):
        """D20: by geometry. Socrata's within_box takes north-west then south-east corners."""
        _, transport = fetch(ROWS)
        query = transport.query(0)
        self.assertEqual(query['$where'], 'within_box(georeference, 42.5218, -78.3093, 41.9982, -77.723)')
        self.assertEqual(query['$order'], ':id')

    def test_never_asks_for_owner_or_operator_details(self):
        _, transport = fetch(ROWS)
        self.assertEqual(transport.query(0)['$select'].split(','), list(COLUMNS))
        self.assertFalse([c for c in COLUMNS if c.startswith(('owner', 'operator', 'disposal'))])

    def test_a_server_error_is_raised(self):
        transport = FakeTransport((400, {}, b'{"message": "function within_box not found"}'))
        client = DecRemediationClient(transport=transport, sleep=lambda s: None)
        with self.assertRaisesMessage(SocrataError, 'HTTP 400: function within_box not found'):
            client.sites_in_box(*BOX)
