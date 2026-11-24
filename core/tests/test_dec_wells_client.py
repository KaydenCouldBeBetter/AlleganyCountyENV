"""DEC wells client tests: saved real rows (core/tests/fixtures/dec_wells/) and a fake transport. No network, no
database. The fixture holds three Allegany wells as data.ny.gov returned them on Nov 23, 2026: Active with a depth,
Inactive with depth 0 and no dates (Socrata leaves empty fields out), and Plugged and abandoned."""
import hashlib
import json
import urllib.parse
from datetime import date
from pathlib import Path

from django.test import SimpleTestCase

from core.importers.dec_wells import LOADED_STATUSES, WELL_STATUSES, DecWellsClient, WellRecord, format_api, parse_row
from core.importers.socrata import SocrataError

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'dec_wells' / 'allegany_sample.json'
ROWS = json.loads(FIXTURE.read_bytes())


def ok(body):
    return 200, {}, body if isinstance(body, bytes) else json.dumps(body).encode()


class FakeTransport:
    """Returns queued responses in order; an exception in the queue is raised instead. Records every URL."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def __call__(self, url, headers, timeout):
        self.urls.append(url)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def query(self, i):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.urls[i]).query))


def client(*responses, **options):
    transport = FakeTransport(*responses)
    return DecWellsClient(transport=transport, sleep=lambda s: None, **options), transport


class ParseTests(SimpleTestCase):
    def test_active_well_with_depth_and_dates(self):
        record, problem = parse_row(ROWS[0])
        self.assertIsNone(problem)
        self.assertEqual(record, WellRecord(
            api_well_number='31003000060000', name='Tait EC-479', company='National Fuel Gas Supply Corporation',
            well_type='ST', well_status='AC', status_date=date(2009, 12, 31), spud_date=date(1978, 2, 28),
            total_depth_ft=5030, lat=42.03843, lon=-77.87785, county='Allegany'))

    def test_zero_depth_and_absent_dates_are_unknown(self):
        record, _ = parse_row(ROWS[1])
        self.assertEqual((record.total_depth_ft, record.status_date, record.spud_date), (None, None, None))

    def test_drilled_depth_is_used_when_true_vertical_depth_is_zero(self):
        record, _ = parse_row({**ROWS[0], 'true_vertical_depth_ft': '0', 'drilled_depth_ft': '1200'})
        self.assertEqual(record.total_depth_ft, 1200)

    def test_missing_zero_or_impossible_locations_become_none(self):
        for lat, lon in [(None, None), ('0', '0'), ('42.1', None), ('142.1', '-77.9'), ('abc', '-77.9')]:
            row = {k: v for k, v in {**ROWS[0], 'surface_latitude': lat, 'surface_longitude': lon}.items() if v is not None}
            with self.subTest(lat=lat, lon=lon):
                record, problem = parse_row(row)
                self.assertIsNone(problem)
                self.assertEqual((record.lat, record.lon), (None, None))

    def test_rows_without_a_usable_api_number_are_problems(self):
        for number in [None, '', '3100300006', '3100300006000X']:
            with self.subTest(number=number):
                record, problem = parse_row({**ROWS[0], 'api_well_number': number})
                self.assertIsNone(record)
                self.assertIn('expected 14 digits', problem)

    def test_codes_are_upper_cased_and_text_tidied(self):
        record, _ = parse_row({**ROWS[0], 'well_status': 'ac', 'well_name': '  Tait   EC-479 '})
        self.assertEqual((record.well_status, record.name), ('AC', 'Tait EC-479'))

    def test_api_number_is_formatted_like_dec(self):
        self.assertEqual(format_api('31003721660000'), '31-003-72166-00-00')

    def test_every_loaded_status_has_a_label(self):
        self.assertLessEqual(LOADED_STATUSES, set(WELL_STATUSES))


class QueryTests(SimpleTestCase):
    def test_filters_by_county_code_never_by_name(self):
        """D20: Allegany is 36003; DEC's county_code is the county part, 3."""
        c, transport = client(ok(ROWS))
        records, problems = c.county_wells('36003')
        query = transport.query(0)
        self.assertEqual(query['$where'], 'county_code=3')
        self.assertEqual(query['$order'], 'api_well_number')
        self.assertNotIn('county', query['$where'].replace('county_code', ''))
        self.assertEqual(([r.api_well_number for r in records], problems),
                         (['31003000060000', '31003007660000', '31003000050000'], []))

    def test_pages_until_a_short_page(self):
        c, transport = client(ok(ROWS[:2]), ok(ROWS[2:]), page_limit=2)
        records, _ = c.county_wells('36003')
        self.assertEqual(len(records), 3)
        self.assertEqual([transport.query(i)['$offset'] for i in range(2)], ['0', '2'])

    def test_a_full_last_page_needs_one_more_empty_request(self):
        c, transport = client(ok(ROWS[:2]), ok([]), page_limit=2)
        self.assertEqual(len(c.county_wells('36003')[0]), 2)
        self.assertEqual(len(transport.urls), 2)

    def test_a_well_twice_means_the_dataset_changed_mid_download(self):
        c, _ = client(ok(ROWS[:2]), ok(ROWS[1:2]), page_limit=2)
        with self.assertRaisesMessage(SocrataError, 'returned well 31003007660000 twice'):
            c.county_wells('36003')

    def test_unreadable_rows_are_reported_and_the_rest_kept(self):
        c, _ = client(ok([ROWS[0], {'api_well_number': '12'}, 'junk']))
        records, problems = c.county_wells('36003')
        self.assertEqual(len(records), 1)
        self.assertEqual(problems, ["a row with API well number '12' (expected 14 digits)", 'a row that is not a JSON object'])

    def test_only_new_york_counties(self):
        c, transport = client()
        for fips in ['42003', '3600', '36abc']:
            with self.subTest(fips=fips), self.assertRaisesMessage(SocrataError, 'not a New York county FIPS code'):
                c.county_wells(fips)
        self.assertEqual(transport.urls, [])


class HttpTests(SimpleTestCase):
    def test_retries_transient_failures(self):
        c, transport = client(OSError('timed out'), (503, {'retry-after': '1'}, b''), ok(ROWS))
        self.assertEqual(len(c.county_wells('36003')[0]), 3)
        self.assertEqual(len(transport.urls), 3)

    def test_gives_up_after_the_last_try(self):
        c, _ = client((503, {}, b''), (503, {}, b''), (503, {}, b''))
        with self.assertRaisesMessage(SocrataError, 'did not answer'):
            c.county_wells('36003')

    def test_a_client_error_is_not_retried_and_shows_socrata_message(self):
        c, transport = client((400, {}, json.dumps({'message': 'No such column: county_cod'}).encode()))
        with self.assertRaisesMessage(SocrataError, 'HTTP 400: No such column: county_cod'):
            c.county_wells('36003')
        self.assertEqual(len(transport.urls), 1)

    def test_rejects_documents_that_are_not_a_json_list(self):
        for body in [b'<html>', b'{"error": true}']:
            c, _ = client(ok(body))
            with self.subTest(body=body), self.assertRaises(SocrataError):
                c.county_wells('36003')

    def test_checksum_and_size_cover_every_page(self):
        pages = [json.dumps(ROWS[:2]).encode(), json.dumps(ROWS[2:]).encode()]
        c, _ = client(ok(pages[0]), ok(pages[1]), page_limit=2)
        c.county_wells('36003')
        self.assertEqual((c.checksum, c.bytes_read), (hashlib.sha256(b''.join(pages)).hexdigest(), sum(map(len, pages))))
