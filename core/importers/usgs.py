"""USGS Water Data APIs client: find a county's daily-mean time series and fetch their values.

No database access. Returns plain dataclasses; the loader maps them to our tables.
API checked Nov 23, 2026: see docs/session-5-usgs-importer-plan.md, section 1.
"""
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

BASE_URL = 'https://api.waterdata.usgs.gov/ogcapi/v1'
DAILY_MEAN = '00003'                       # USGS statistic code for the daily mean
LOCAL_TZ = ZoneInfo('America/New_York')    # USGS daily values are local calendar days
USER_AGENT = 'envdb-importer/1.0'          # generic on purpose: no personal or project details
PAGE_LIMIT = 50000                         # API maximum; a 2016-to-today backfill of one series fits in one page
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRY_WAIT = 60                        # seconds


class UsgsError(Exception):
    """USGS could not be reached or did not answer as documented. Messages never contain the API key."""


@dataclass(frozen=True)
class Series:
    """One USGS time series of daily means at one monitoring location."""
    time_series_id: str
    site_id: str          # e.g. 'USGS-04221000'
    site_name: str
    site_type_code: str   # USGS code: 'ST' stream, 'GW' groundwater well, ...
    parameter_code: str   # e.g. '00060' discharge
    unit: str             # as USGS writes it: 'ft^3/s', 'ft'
    end: date | None      # last local day with a value
    lon: float
    lat: float


@dataclass(frozen=True)
class DailyValue:
    site_id: str
    parameter_code: str
    day: date
    value: str | None              # raw text: the loader decides whether it is a usable number
    unit: str | None
    approval_status: str | None    # 'Approved' or 'Provisional'
    qualifiers: tuple[str, ...]    # USGS words, e.g. ('ESTIMATED',)


class _SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # urllib resolves relative locations before calling this hook and copies request headers afterward.
        source = urllib.parse.urlsplit(req.full_url)
        target = urllib.parse.urlsplit(newurl)
        try:
            same_origin = target.username is None and self.origin(target) == self.origin(source)
        except ValueError:  # an invalid port has no origin
            same_origin = False
        if not same_origin:
            fp.close()
            raise UsgsError('Refusing a USGS redirect outside the original origin.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

    @staticmethod
    def origin(url):
        port = url.port
        if port is None:
            port = {'http': 80, 'https': 443}.get(url.scheme)
        return url.scheme, url.hostname, port


def urllib_transport(url, headers, timeout):
    """GET url and return (status, lower-cased headers, body). HTTP errors are returned, not raised, so the
    client decides what to retry; network failures (OSError) propagate."""
    request = urllib.request.Request(url, headers=headers)
    open_url = urllib.request.urlopen
    if request.has_header('X-api-key'):
        open_url = urllib.request.build_opener(_SameOriginRedirectHandler()).open
    try:
        with open_url(request, timeout=timeout) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, exc.read()


class UsgsClient:
    def __init__(self, api_key='', *, base_url=BASE_URL, transport=urllib_transport, sleep=time.sleep,
                 tries=3, timeout=60):
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.transport = transport
        self.sleep = sleep
        self.tries = tries
        self.timeout = timeout
        self._sha256 = hashlib.sha256()
        self.bytes_read = 0

    @property
    def checksum(self):
        """SHA-256 over every response body accepted so far, in fetch order (ImportRun.file_sha256)."""
        return self._sha256.hexdigest()

    # --- HTTP ---------------------------------------------------------------------------------------
    def get(self, url):
        """GET one page and return its JSON object, retrying transient failures."""
        base = urllib.parse.urlsplit(self.base_url)
        target = urllib.parse.urlsplit(url)
        if (target.scheme, target.netloc) != (base.scheme, base.netloc):
            # Paging links come from the response; never send the API key to another host.
            raise UsgsError(f'Refusing to request a URL outside {base.scheme}://{base.netloc}: {url}')

        headers = {'Accept': 'application/geo+json, application/json', 'User-Agent': USER_AGENT}
        if self.api_key:
            headers['X-Api-Key'] = self.api_key

        problem = None
        for attempt in range(1, self.tries + 1):
            wait = None
            try:
                status, response_headers, body = self.transport(url, headers, self.timeout)
            except OSError as exc:  # DNS, refused connection, timeout
                problem = f'network error: {exc}'
            else:
                if status == 200:
                    return self._accept(url, body)
                problem = f'HTTP {status}{_api_message(body)}'
                if status not in RETRY_STATUSES:
                    raise UsgsError(f'USGS refused {url}: {problem}')
                wait = _retry_after(response_headers)
            if attempt < self.tries:
                self.sleep(min(wait if wait is not None else 2 ** attempt, MAX_RETRY_WAIT))
        raise UsgsError(f'USGS did not answer {url} after {self.tries} tries: {problem}')

    def _accept(self, url, body):
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise UsgsError(f'USGS sent something other than JSON for {url}: {exc}') from exc
        if not isinstance(data, dict):
            raise UsgsError(f'USGS sent an unexpected JSON document for {url}.')
        self._sha256.update(body)
        self.bytes_read += len(body)
        return data

    def features(self, collection, params):
        """Yield every feature of a collection query, following the 'next' links (cursor paging)."""
        query = urllib.parse.urlencode({'f': 'json', **params}, safe=',/')
        url = f'{self.base_url}/collections/{collection}/items?{query}'
        seen = set()
        while url:
            if url in seen:
                raise UsgsError(f'USGS paging returned the same page twice: {url}')
            seen.add(url)
            page = self.get(url)
            if not isinstance(page.get('features'), list):
                raise UsgsError(f"USGS response has no 'features' list: {url}")
            yield from page['features']
            url = next((link.get('href') for link in page.get('links') or [] if link.get('rel') == 'next'), None)

    # --- queries ------------------------------------------------------------------------------------
    def discover_series(self, state_fips, county_fips, parameter_codes, active_since):
        """Primary daily-mean series in the county (found by FIPS code, D20) for the given USGS parameter
        codes that have values on or after active_since. Sorted by site, then parameter."""
        found = {}
        params = {'state_code': state_fips, 'county_code': county_fips, 'statistic_id': DAILY_MEAN, 'limit': 10000}
        for feature in self.features('combined-metadata', params):
            props = feature.get('properties') or {}
            if (props.get('data_type') != 'Daily values' or props.get('parameter_code') not in parameter_codes
                    or props.get('primary') != 'Primary'):
                continue
            series = _series(feature)
            if series.end is None or series.end < active_since:
                continue
            key = (series.site_id, series.parameter_code)
            if key in found:
                # Two primary series would produce the same source_record_id for a day; do not guess.
                raise UsgsError(f'USGS lists two primary daily series for {key[0]} parameter {key[1]}: '
                                f'{found[key].time_series_id} and {series.time_series_id}')
            found[key] = series
        return [found[k] for k in sorted(found)]

    def daily_values(self, series, start, end):
        """The series' daily means from start to end, both local dates included. Sorted by day."""
        params = {
            'time_series_id': series.time_series_id,
            'time': f'{start.isoformat()}/{end.isoformat()}',
            'limit': PAGE_LIMIT,
            'skipGeometry': 'true',
            'properties': 'time,value,unit_of_measure,approval_status,qualifier',
        }
        values = []
        for feature in self.features('daily', params):
            props = feature.get('properties') or {}
            values.append(DailyValue(
                site_id=series.site_id,
                parameter_code=series.parameter_code,
                day=_day(props.get('time')),
                value=props.get('value'),
                unit=props.get('unit_of_measure'),
                approval_status=props.get('approval_status'),
                qualifiers=_qualifiers(props.get('qualifier')),
            ))
        return sorted(values, key=lambda v: v.day)


# --- parsing helpers ------------------------------------------------------------------------------
def _series(feature):
    props = feature.get('properties') or {}
    geometry = feature.get('geometry') or {}
    coords = geometry.get('coordinates') or []
    required = [props.get(k) for k in ('id', 'monitoring_location_id', 'parameter_code')]
    if not all(required) or geometry.get('type') != 'Point' or len(coords) < 2:
        raise UsgsError(f'USGS series metadata is missing an id, parameter or point location: {props.get("id")!r}')
    return Series(
        time_series_id=props['id'],
        site_id=props['monitoring_location_id'],
        site_name=(props.get('monitoring_location_name') or props['monitoring_location_id']).strip(),
        site_type_code=props.get('site_type_code') or '',
        parameter_code=props['parameter_code'],
        unit=props.get('unit_of_measure') or '',
        end=_local_date(props.get('end')),
        lon=float(coords[0]),
        lat=float(coords[1]),
    )


def _local_date(text):
    """'2026-11-22T05:00:00+00:00' (UTC timestamp of local midnight) -> date(2026, 11, 22)."""
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise UsgsError(f'USGS sent an unreadable timestamp: {text!r}') from exc
    return moment.astimezone(LOCAL_TZ).date() if moment.tzinfo else moment.date()


def _day(text):
    """A daily value's 'time' is a plain local date, '2026-11-19'. It is the record's key, so it must parse."""
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError) as exc:
        raise UsgsError(f'USGS sent a daily value with an unreadable date: {text!r}') from exc


def _qualifiers(raw):
    """None, a list of words, or (defensively) a comma-separated string -> ('ESTIMATED', 'ICE')."""
    if not raw:
        return ()
    items = raw.split(',') if isinstance(raw, str) else raw
    return tuple(str(q).strip().upper() for q in items if str(q).strip())


def _api_message(body):
    """USGS errors carry a JSON 'description' (e.g. 'unknown properties specified')."""
    try:
        description = json.loads(body).get('description')
    except (ValueError, AttributeError):
        return ''
    return f': {str(description)[:200]}' if description else ''


def _retry_after(headers):
    try:
        return max(0, int(headers.get('retry-after')))
    except (TypeError, ValueError):
        return None
