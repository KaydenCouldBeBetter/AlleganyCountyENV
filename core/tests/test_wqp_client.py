"""Water Quality Portal client tests: saved real CSV (core/tests/fixtures/wqp/) and a fake transport. No network, no
database. The fixture is an excerpt of what WQP returned for Allegany on Nov 24, 2026: a DEC field pH, a DEC
turbidity 'Not Detected' with its limit, and one USGS well visit with field and lab pH and nitrate as N and as NO3."""
import hashlib
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from core.importers.wqp import Station, WqpClient, WqpError

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'wqp'
RESULTS = (FIXTURES / 'allegany_results.csv').read_bytes()
STATIONS = (FIXTURES / 'allegany_stations.csv').read_bytes()
SINCE = date(2016, 1, 1)


def csv_response(body, count_header, count=None):
    rows = body.decode('utf-8').count('\n') - 1   # one record per line in these fixtures
    return 200, {count_header: str(rows if count is None else count)}, body


class FakeTransport:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def __call__(self, url, headers, timeout):
        self.urls.append(url)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def client(*responses):
    transport = FakeTransport(*responses)
    return WqpClient(transport=transport, sleep=lambda s: None), transport


class ResultTests(SimpleTestCase):
    def results(self):
        c, transport = client(csv_response(RESULTS, 'total-result-count'))
        results, problems = c.results('36003', SINCE)
        self.assertEqual(problems, [])
        return results, transport

    def test_reads_every_result_with_its_raw_values(self):
        results, _ = self.results()
        self.assertEqual(len(results), 6)
        ph = results[0]
        self.assertEqual((ph.organization, ph.activity_id, ph.site_id, ph.characteristic, ph.value, ph.unit, ph.status),
                         ('21NYDECA_WQX', '21NYDECA_WQX-41261', '21NYDECA_WQX-24832', 'pH', '7.49', 'None', 'Accepted'))

    def test_not_detected_keeps_its_limit(self):
        results, _ = self.results()
        nd = results[1]
        self.assertEqual((nd.characteristic, nd.value, nd.detection, nd.limit_value, nd.limit_unit),
                         ('Turbidity', '', 'Not Detected', '1', 'NTU'))

    def test_keeps_the_measure_qualifier_code(self):
        """D71 maps these codes to our flags: DEC writes 'U' on its non-detects."""
        results, _ = self.results()
        self.assertEqual([r.measure_qualifier for r in results], ['', 'U', '', '', '', ''])

    def test_usgs_results_carry_their_parameter_code(self):
        results, _ = self.results()
        self.assertEqual([(r.characteristic, r.usgs_pcode, r.value) for r in results[2:]],
                         [('pH', '00400', '6.7'), ('pH', '00403', '7.3'), ('Nitrate', '00618', '1.71'),
                          ('Nitrate', '71851', '7.57')])

    def test_times_are_the_instant_written_with_its_own_zone(self):
        """USGS writes EST even in September (standard time all year); EST means UTC-5 whatever the season."""
        results, _ = self.results()
        self.assertEqual(results[0].observed_at, datetime(2021, 6, 14, 14, 0, tzinfo=timezone.utc))
        self.assertEqual(results[2].observed_at, datetime(2016, 9, 12, 14, 0, tzinfo=timezone.utc))

    def test_asks_by_county_code_and_start_date(self):
        _, transport = self.results()
        url = urllib.parse.urlsplit(transport.urls[0])
        self.assertEqual(url.path, '/data/Result/search')
        self.assertEqual(dict(urllib.parse.parse_qsl(url.query)),
                         {'countycode': 'US:36:003', 'startDateLo': '01-01-2016', 'mimeType': 'csv'})

    def test_a_result_without_a_readable_date_or_zone_is_a_problem(self):
        body = RESULTS.replace(b'2021-06-14,10:00:00,EDT', b'2021-06-14,10:00:00,XST')
        c, _ = client(csv_response(body, 'total-result-count'))
        results, problems = c.results('36003', SINCE)
        self.assertIsNone(results[0].observed_at)
        self.assertEqual(len(problems), 1)
        self.assertIn("unreadable date or time zone '2021-06-14' 'XST'", problems[0])

    def test_without_a_time_a_result_is_at_local_midnight(self):
        body = RESULTS.replace(b'2021-06-14,10:00:00,EDT', b'2021-06-14,,')
        c, _ = client(csv_response(body, 'total-result-count'))
        results, _ = c.results('36003', SINCE)
        self.assertEqual(results[0].observed_at, datetime(2021, 6, 14, tzinfo=ZoneInfo('America/New_York')))


class StationTests(SimpleTestCase):
    def test_reads_stations_with_coordinates(self):
        c, transport = client(csv_response(STATIONS, 'total-site-count'))
        stations = c.stations('36003', SINCE)
        self.assertEqual(urllib.parse.urlsplit(transport.urls[0]).path, '/data/Station/search')
        self.assertEqual([(s.site_id, s.name, s.type_name) for s in stations],
                         [('USGS-421300078160001', 'AG 265', 'Well'),
                          ('21NYDECA_WQX-24230', '02-GRIF-1.4', 'River/Stream'),
                          ('21NYDECA_WQX-24832', '04-UGNS-137.8', 'River/Stream')])
        self.assertTrue(all(isinstance(s, Station) and 42 < s.lat < 42.6 and -78.4 < s.lon < -77.7 for s in stations))

    def test_missing_or_impossible_coordinates_become_none(self):
        body = STATIONS.replace(b'42.', b'142.', 1)
        c, _ = client(csv_response(body, 'total-site-count'))
        self.assertIsNone(c.stations('36003', SINCE)[0].lat)


class CompletenessTests(SimpleTestCase):
    """A cut-off download must never look complete (the WQX 3.0 'INCOMPLETE DATA' lesson, plan section 6)."""

    def test_fewer_rows_than_announced_is_refused(self):
        c, _ = client(csv_response(RESULTS, 'total-result-count', count=7))
        with self.assertRaisesMessage(WqpError, 'sent 6 rows but announced 7'):
            c.results('36003', SINCE)

    def test_no_announced_count_is_refused(self):
        c, _ = client((200, {}, RESULTS))
        with self.assertRaisesMessage(WqpError, 'did not say how many rows to expect'):
            c.results('36003', SINCE)

    def test_an_error_row_inside_the_data_is_refused(self):
        body = RESULTS + b'ERROR: INCOMPLETE DATA - PLEASE RETRY THE REQUEST.\n'
        c, _ = client((200, {'total-result-count': '7'}, body))
        with self.assertRaisesMessage(WqpError, 'reported an error inside the data'):
            c.results('36003', SINCE)

    def test_checksum_and_size_cover_both_downloads(self):
        c, _ = client(csv_response(STATIONS, 'total-site-count'), csv_response(RESULTS, 'total-result-count'))
        c.stations('36003', SINCE)
        c.results('36003', SINCE)
        self.assertEqual((c.checksum, c.bytes_read),
                         (hashlib.sha256(STATIONS + RESULTS).hexdigest(), len(STATIONS) + len(RESULTS)))

    def test_a_truncated_result_after_a_retry_does_not_change_the_checksum(self):
        stations = b'MonitoringLocationIdentifier\nexample\n'
        results = b'OrganizationIdentifier,ActivityIdentifier\nexample,visit\n'
        c, transport = client(csv_response(stations, 'total-site-count'), (503, {}, b'busy'),
                              csv_response(results, 'total-result-count', count=2))
        c.stations('36003', SINCE)

        with self.assertRaisesMessage(WqpError, 'sent 1 rows but announced 2'):
            c.results('36003', SINCE)

        self.assertEqual(len(transport.urls), 3)
        self.assertEqual((c.checksum, c.bytes_read), (hashlib.sha256(stations).hexdigest(), len(stations)))


class HttpTests(SimpleTestCase):
    def test_retries_transient_failures(self):
        c, transport = client(OSError('timed out'), (503, {}, b'busy'), csv_response(RESULTS, 'total-result-count'))
        self.assertEqual(len(c.results('36003', SINCE)[0]), 6)
        self.assertEqual(len(transport.urls), 3)

    def test_a_client_error_is_not_retried(self):
        c, transport = client((400, {}, b'Invalid countycode'))
        with self.assertRaisesMessage(WqpError, 'HTTP 400: Invalid countycode'):
            c.results('36003', SINCE)
        self.assertEqual(len(transport.urls), 1)

    def test_bad_county_code_is_refused_before_any_request(self):
        c, transport = client()
        with self.assertRaisesMessage(WqpError, 'not a 5-digit county FIPS code'):
            c.results('3600', SINCE)
        self.assertEqual(transport.urls, [])
