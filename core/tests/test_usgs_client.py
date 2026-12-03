"""USGS client tests: saved real responses (core/tests/fixtures/usgs/) and a fake transport. No network, no database."""
import copy
import hashlib
import json
from datetime import date
from pathlib import Path
from unittest import mock
from urllib.request import Request

from django.test import SimpleTestCase

from core.importers.usgs import DailyValue, Series, UsgsClient, UsgsError

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'usgs'
MAPPED = {'00060', '72019', '00065'}
WELLSVILLE_TS = '5253e370ca284bbabbf5c70eb60fe323'


def fixture_bytes(name):
    return (FIXTURES / name).read_bytes()


def fixture_json(name):
    return json.loads(fixture_bytes(name))


def ok(body):
    return 200, {}, body if isinstance(body, bytes) else json.dumps(body).encode()


class FakeTransport:
    """Returns queued responses in order; an exception in the queue is raised instead. Records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, url, headers, timeout):
        self.requests.append((url, dict(headers)))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class ClientTestCase(SimpleTestCase):
    def client_with(self, *responses, api_key=''):
        self.transport = FakeTransport(*responses)
        self.sleeps = []
        return UsgsClient(api_key, transport=self.transport, sleep=self.sleeps.append)

    def wellsville(self):
        return Series(time_series_id=WELLSVILLE_TS, site_id='USGS-04221000', site_name='GENESEE RIVER AT WELLSVILLE NY',
                      site_type_code='ST', parameter_code='00060', unit='ft^3/s', end=date(2026, 11, 22),
                      lon=-77.95727777777778, lat=42.122277777777775)


class DiscoveryTests(ClientTestCase):
    def discover(self, body=None, active_since=date(2016, 1, 1)):
        client = self.client_with(ok(body if body is not None else fixture_bytes('combined_metadata.json')))
        return client.discover_series('36', '003', MAPPED, active_since)

    def test_finds_the_live_mapped_series_sorted_by_site_then_parameter(self):
        found = [(s.site_id, s.parameter_code) for s in self.discover()]
        self.assertEqual(found, [('USGS-03010674', '00065'), ('USGS-04221000', '00060'), ('USGS-421512077472801', '72019')])

    def test_parses_series_fields(self):
        wellsville = next(s for s in self.discover() if s.site_id == 'USGS-04221000')
        self.assertEqual(wellsville, self.wellsville())

    def test_end_is_the_local_date_of_a_utc_midnight_timestamp(self):
        # '2026-11-21T05:00:00+00:00' is midnight Nov 21 in New York (EST), not Nov 21 05:00 local.
        ag261 = next(s for s in self.discover() if s.site_id == 'USGS-421512077472801')
        self.assertEqual(ag261.end, date(2026, 11, 21))

    def test_series_that_ended_before_the_window_are_left_out(self):
        found = [s.site_id for s in self.discover(active_since=date(2026, 11, 22))]
        self.assertEqual(found, ['USGS-04221000'])

    def test_non_primary_and_non_daily_series_are_left_out(self):
        body = fixture_json('combined_metadata.json')
        body['features'][0]['properties']['primary'] = None
        body['features'][1]['properties']['data_type'] = 'Field measurements'
        self.assertEqual([s.site_id for s in self.discover(body)], ['USGS-03010674'])

    def test_two_primary_series_for_one_site_and_parameter_is_an_error(self):
        body = fixture_json('combined_metadata.json')
        twin = copy.deepcopy(body['features'][0])
        twin['properties']['id'] = 'another-series'
        body['features'].append(twin)
        with self.assertRaisesMessage(UsgsError, 'two primary daily series for USGS-04221000'):
            self.discover(body)

    def test_series_without_a_point_location_is_an_error(self):
        body = fixture_json('combined_metadata.json')
        body['features'][0]['geometry'] = None
        with self.assertRaisesMessage(UsgsError, 'point location'):
            self.discover(body)

    def test_request_filters_by_fips_and_daily_mean(self):
        self.discover()
        url = self.transport.requests[0][0]
        self.assertTrue(url.startswith('https://api.waterdata.usgs.gov/ogcapi/v1/collections/combined-metadata/items?'), url)
        for part in ('f=json', 'state_code=36', 'county_code=003', 'statistic_id=00003'):
            self.assertIn(part, url)


class DailyValuesTests(ClientTestCase):
    def fetch(self, *extra):
        client = self.client_with(ok(fixture_bytes('daily_page1.json')), ok(fixture_bytes('daily_page2.json')), *extra)
        return client, client.daily_values(self.wellsville(), date(2016, 1, 1), date(2026, 11, 23))

    def test_follows_next_links_and_sorts_by_day(self):
        _, values = self.fetch()
        self.assertEqual([v.day for v in values], [date(2016, 1, 4), date(2025, 1, 3), date(2025, 1, 4),
                                                   date(2026, 11, 15), date(2026, 11, 17)])
        self.assertEqual(self.transport.requests[1][0], fixture_json('daily_page1.json')['links'][0]['href'])

    def test_values_keep_raw_text_status_unit_and_qualifiers(self):
        _, values = self.fetch()
        self.assertEqual(values[0], DailyValue('USGS-04221000', '00060', date(2016, 1, 4), '642', 'ft^3/s', 'Approved', ('ICE',)))
        self.assertEqual(values[-1], DailyValue('USGS-04221000', '00060', date(2026, 11, 17), '51.8', 'ft^3/s', 'Provisional', ()))

    def test_request_asks_for_the_exact_series_and_window(self):
        self.fetch()
        url = self.transport.requests[0][0]
        self.assertIn('/collections/daily/items?', url)
        for part in (f'time_series_id={WELLSVILLE_TS}', 'time=2016-01-01/2026-11-23', 'limit=50000', 'skipGeometry=true',
                     'properties=time,value,unit_of_measure,approval_status,qualifier'):
            self.assertIn(part, url)

    def test_checksum_and_size_cover_every_page_in_order(self):
        client, _ = self.fetch()
        pages = fixture_bytes('daily_page1.json') + fixture_bytes('daily_page2.json')
        self.assertEqual(client.checksum, hashlib.sha256(pages).hexdigest())
        self.assertEqual(client.bytes_read, len(pages))

    def test_unreadable_date_is_an_error(self):
        body = fixture_json('daily_page2.json')
        body['features'][0]['properties']['time'] = '11/17/2026'
        client = self.client_with(ok(body))
        with self.assertRaisesMessage(UsgsError, 'unreadable date'):
            client.daily_values(self.wellsville(), date(2026, 11, 1), date(2026, 11, 23))

    def test_qualifier_given_as_text_is_split_into_words(self):
        body = fixture_json('daily_page2.json')
        body['features'][0]['properties']['qualifier'] = 'estimated, ice'
        client = self.client_with(ok(body))
        values = client.daily_values(self.wellsville(), date(2026, 11, 1), date(2026, 11, 23))
        self.assertEqual(values[-1].qualifiers, ('ESTIMATED', 'ICE'))


class ApiKeyTests(ClientTestCase):
    def test_key_goes_in_the_header_never_the_url(self):
        client = self.client_with(ok(fixture_bytes('daily_page2.json')), api_key='secret-key')
        client.daily_values(self.wellsville(), date(2026, 11, 1), date(2026, 11, 23))
        url, headers = self.transport.requests[0]
        self.assertEqual(headers['X-Api-Key'], 'secret-key')
        self.assertNotIn('secret-key', url)

    def test_no_key_header_without_a_key(self):
        client = self.client_with(ok(fixture_bytes('daily_page2.json')))
        client.daily_values(self.wellsville(), date(2026, 11, 1), date(2026, 11, 23))
        self.assertNotIn('X-Api-Key', self.transport.requests[0][1])

    def test_refuses_to_follow_a_link_to_another_host(self):
        body = fixture_json('daily_page1.json')
        body['links'][0]['href'] = 'https://example.org/collections/daily/items?cursor=x'
        client = self.client_with(ok(body), api_key='secret-key')
        with self.assertRaisesMessage(UsgsError, 'outside https://api.waterdata.usgs.gov'):
            client.daily_values(self.wellsville(), date(2016, 1, 1), date(2026, 11, 23))
        self.assertEqual(len(self.transport.requests), 1)

    def test_a_next_link_back_to_the_same_page_is_an_error(self):
        body = fixture_json('daily_page1.json')
        body['links'][0]['href'] = 'https://api.waterdata.usgs.gov/ogcapi/v1/collections/daily/items?cursor=loop'
        client = self.client_with(ok(body), ok(body))
        with self.assertRaisesMessage(UsgsError, 'same page twice'):
            client.daily_values(self.wellsville(), date(2016, 1, 1), date(2026, 11, 23))


class RedirectPolicyTests(SimpleTestCase):
    URL = 'https://usgs.example.invalid/start'

    def test_credentialed_client_uses_a_dedicated_redirect_policy(self):
        with mock.patch('urllib.request.build_opener') as build_opener, \
                mock.patch('urllib.request.urlopen') as urlopen:
            for open_url in (build_opener.return_value.open, urlopen):
                response = open_url.return_value.__enter__.return_value
                response.status, response.headers, response.read.return_value = 200, {}, b'{}'
            client = UsgsClient('synthetic-key', base_url=self.URL)
            self.assertEqual(client.get(self.URL), {})

        build_opener.assert_called_once()
        urlopen.assert_not_called()
        request = build_opener.return_value.open.call_args.args[0]
        self.assertEqual(request.get_header('X-api-key'), 'synthetic-key')
        handler, = build_opener.call_args.args
        original = Request(self.URL)
        for location in ('//other.example.invalid/page', 'http://usgs.example.invalid/page',
                         'https://usgs.example.invalid:8443/page'):
            with self.subTest(location=location), mock.patch.object(handler, 'parent', create=True) as opener:
                response = mock.Mock()
                with self.assertRaisesMessage(UsgsError, 'Refusing a USGS redirect outside the original origin'):
                    handler.http_error_302(original, response, 302, 'Found', {'location': location})
                response.close.assert_called_once()
                opener.open.assert_not_called()

    def test_same_origin_redirect_resolves_relative_location_and_keeps_key(self):
        from core.importers.usgs import _SameOriginRedirectHandler

        handler = _SameOriginRedirectHandler()
        opener = mock.Mock()
        handler.add_parent(opener)
        request = Request(self.URL, headers={'X-Api-Key': 'synthetic-key'})
        request.timeout = 60
        for location, expected in (
            ('next', 'https://usgs.example.invalid/next'),
            ('https://usgs.example.invalid:443/next', 'https://usgs.example.invalid:443/next'),
        ):
            with self.subTest(location=location):
                response = mock.Mock()
                redirected = handler.http_error_302(request, response, 302, 'Found', {'location': location})
                self.assertIs(redirected, opener.open.return_value)
                next_request = opener.open.call_args.args[0]
                self.assertEqual(next_request.full_url, expected)
                self.assertEqual(next_request.get_header('X-api-key'), 'synthetic-key')
                response.close.assert_called_once()


class RetryTests(ClientTestCase):
    URL = 'https://api.waterdata.usgs.gov/ogcapi/v1/collections/daily/items?f=json'
    OVER_LIMIT = (429, {'retry-after': '7'}, b'{"description": "rate limit"}')
    UNAVAILABLE = (503, {}, b'<html>Service Unavailable</html>')

    def test_rate_limit_waits_as_told_then_succeeds(self):
        client = self.client_with(self.OVER_LIMIT, ok({'features': []}))
        self.assertEqual(client.get(self.URL), {'features': []})
        self.assertEqual(self.sleeps, [7])

    def test_server_error_and_network_error_back_off_then_succeed(self):
        client = self.client_with(self.UNAVAILABLE, ConnectionResetError('reset by peer'), ok({'features': []}))
        self.assertEqual(client.get(self.URL), {'features': []})
        self.assertEqual(self.sleeps, [2, 4])

    def test_gives_up_after_three_tries_with_the_last_problem(self):
        client = self.client_with(self.UNAVAILABLE, self.UNAVAILABLE, self.UNAVAILABLE)
        with self.assertRaisesMessage(UsgsError, 'after 3 tries: HTTP 503'):
            client.get(self.URL)
        self.assertEqual(self.sleeps, [2, 4])

    def test_failed_responses_do_not_count_toward_the_checksum(self):
        client = self.client_with(self.UNAVAILABLE, ok(b'{"features": []}'))
        client.get(self.URL)
        self.assertEqual(client.checksum, hashlib.sha256(b'{"features": []}').hexdigest())

    def test_a_long_retry_after_is_capped(self):
        client = self.client_with((429, {'retry-after': '3600'}, b''), ok({'features': []}))
        client.get(self.URL)
        self.assertEqual(self.sleeps, [60])

    def test_client_errors_are_not_retried_and_show_the_usgs_message(self):
        client = self.client_with((400, {}, b'{"code": "InvalidParameterValue", "description": "unknown properties specified"}'))
        with self.assertRaisesMessage(UsgsError, 'HTTP 400: unknown properties specified'):
            client.get(self.URL)
        self.assertEqual((len(self.transport.requests), self.sleeps), (1, []))

    def test_a_body_that_is_not_json_is_an_error(self):
        client = self.client_with(ok(b'<html>maintenance</html>'))
        with self.assertRaisesMessage(UsgsError, 'other than JSON'):
            client.get(self.URL)
