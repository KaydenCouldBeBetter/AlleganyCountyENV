"""Water Quality Portal client (R3): a county's monitoring locations and water-quality results, as CSV.

No database access. Returns plain dataclasses; core/importers/wqp_loader.py decides what to load and how.
Service checked Nov 24, 2026 (docs/session-6-importers-plan.md section 6): the legacy WQX 2.2 service is complete
for Allegany (USGS has no samples there after Sep 2021). Results use the default profile, the only one with
detection limits. Results carry no coordinates, so stations come from a second request.

Each response states how many rows it holds (Total-Site-Count, Total-Result-Count headers); a response with fewer
rows is refused, so a cut-off download can never look like a complete one.
"""
import csv
import hashlib
import io
import time
import urllib.parse
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from core.importers.usgs import MAX_RETRY_WAIT, RETRY_STATUSES, USER_AGENT, _retry_after, urllib_transport

BASE_URL = 'https://www.waterqualitydata.us/data'
LOCAL_TZ = ZoneInfo('America/New_York')
# WQP time zone codes seen in New York data, as fixed UTC offsets (EST is -5 even in summer: it is what was written).
TIME_ZONES = {'EST': -5, 'EDT': -4, 'CST': -6, 'CDT': -5, 'MST': -7, 'MDT': -6, 'PST': -8, 'PDT': -7,
              'UTC': 0, 'GMT': 0, 'Z': 0}


class WqpError(Exception):
    """The Water Quality Portal could not be reached or did not answer as documented."""


@dataclass(frozen=True)
class Station:
    site_id: str          # MonitoringLocationIdentifier, e.g. '21NYDECA_WQX-24230', 'USGS-420133077554501'
    organization: str
    name: str
    type_name: str        # 'River/Stream', 'Well', 'Reservoir', ...
    lat: float | None
    lon: float | None


@dataclass(frozen=True)
class Result:
    organization: str
    activity_id: str      # one sampling visit
    activity_type: str    # 'Sample-Routine', 'Field Msr/Obs', or a quality-control type
    site_id: str
    observed_at: datetime | None   # aware; None when the date cannot be read
    characteristic: str
    fraction: str         # '' when not given
    value: str            # raw text: the loader decides whether it is a usable number
    unit: str
    detection: str        # e.g. 'Not Detected'; '' for a measured value
    limit_value: str      # detection or quantitation limit, raw text
    limit_unit: str
    status: str           # 'Accepted', 'Final', 'Preliminary', ...
    value_type: str       # 'Actual', 'Estimated', 'Calculated', ...
    measure_qualifier: str  # WQX MeasureQualifierCode, e.g. 'J' (estimated), 'CON' (confirmed); '' when none
    usgs_pcode: str       # USGS parameter code, '' for other organizations


def wqp_date(day):
    """date(2016, 1, 1) -> '01-01-2016' (WQP's MM-DD-YYYY)."""
    return day.strftime('%m-%d-%Y')


class WqpClient:
    def __init__(self, *, base_url=BASE_URL, transport=urllib_transport, sleep=time.sleep, tries=3, timeout=180):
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

    # --- queries ------------------------------------------------------------------------------------
    def stations(self, county_fips, since):
        """Every monitoring location in the county with data since `since`. county_fips: '36003'."""
        rows = self._csv('Station', county_fips, since, count_header='total-site-count')
        return [Station(site_id=r.get('MonitoringLocationIdentifier', '').strip(),
                        organization=r.get('OrganizationIdentifier', '').strip(),
                        name=' '.join(r.get('MonitoringLocationName', '').split()),
                        type_name=r.get('MonitoringLocationTypeName', '').strip(),
                        lat=_coordinate(r.get('LatitudeMeasure'), 90), lon=_coordinate(r.get('LongitudeMeasure'), 180))
                for r in rows]

    def results(self, county_fips, since):
        """Every result in the county since `since`, as (results, problems)."""
        results, problems = [], []
        for r in self._csv('Result', county_fips, since, count_header='total-result-count'):
            when = _observed_at(r.get('ActivityStartDate'), r.get('ActivityStartTime/Time'),
                                r.get('ActivityStartTime/TimeZoneCode'))
            if when is None:
                problems.append(f"result in {r.get('ActivityIdentifier')!r}: unreadable date or time zone "
                                f"{r.get('ActivityStartDate')!r} {r.get('ActivityStartTime/TimeZoneCode')!r}")
            text = lambda key: (r.get(key) or '').strip()
            results.append(Result(
                organization=text('OrganizationIdentifier'), activity_id=text('ActivityIdentifier'),
                activity_type=text('ActivityTypeCode'), site_id=text('MonitoringLocationIdentifier'),
                observed_at=when, characteristic=text('CharacteristicName'), fraction=text('ResultSampleFractionText'),
                value=text('ResultMeasureValue'), unit=text('ResultMeasure/MeasureUnitCode'),
                detection=text('ResultDetectionConditionText'),
                limit_value=text('DetectionQuantitationLimitMeasure/MeasureValue'),
                limit_unit=text('DetectionQuantitationLimitMeasure/MeasureUnitCode'),
                status=text('ResultStatusIdentifier'), value_type=text('ResultValueTypeName'),
                measure_qualifier=text('MeasureQualifierCode'),
                usgs_pcode=text('USGSPCode')))
        return results, problems

    # --- HTTP ---------------------------------------------------------------------------------------
    def _csv(self, endpoint, county_fips, since, count_header):
        if len(county_fips) != 5 or not county_fips.isdigit():
            raise WqpError(f'{county_fips!r} is not a 5-digit county FIPS code.')
        query = urllib.parse.urlencode({'countycode': f'US:{county_fips[:2]}:{county_fips[2:]}',
                                        'startDateLo': wqp_date(since), 'mimeType': 'csv'})
        url = f'{self.base_url}/{endpoint}/search?{query}'
        headers, body = self._get(url)
        try:
            rows = list(csv.DictReader(io.StringIO(body.decode('utf-8-sig'))))
        except (UnicodeDecodeError, csv.Error) as exc:
            raise WqpError(f'The Water Quality Portal sent unreadable CSV for {url}: {exc}') from exc
        if any(str(next(iter(r.values()), '')).startswith('ERROR') for r in rows):
            raise WqpError(f'The Water Quality Portal reported an error inside the data for {url}; run the import again.')
        expected = headers.get(count_header)
        if expected is None or not expected.isdigit():
            raise WqpError(f'The Water Quality Portal did not say how many rows to expect ({count_header}) for {url}.')
        if len(rows) != int(expected):
            raise WqpError(f'The Water Quality Portal sent {len(rows)} rows but announced {expected} for {url}; '
                           'the download was cut off. Run the import again.')
        self._sha256.update(body)
        self.bytes_read += len(body)
        return rows

    def _get(self, url):
        """GET with retries; returns (lower-cased headers, body)."""
        headers = {'Accept': 'text/csv', 'User-Agent': USER_AGENT}
        problem = None
        for attempt in range(1, self.tries + 1):
            wait = None
            try:
                status, response_headers, body = self.transport(url, headers, self.timeout)
            except OSError as exc:  # DNS, refused connection, timeout
                problem = f'network error: {exc}'
            else:
                if status == 200:
                    return response_headers, body
                problem = f'HTTP {status}: {body[:200].decode("utf-8", "replace").strip()}'
                if status not in RETRY_STATUSES:
                    raise WqpError(f'The Water Quality Portal refused {url}: {problem}')
                wait = _retry_after(response_headers)
            if attempt < self.tries:
                self.sleep(min(wait if wait is not None else 2 ** attempt, MAX_RETRY_WAIT))
        raise WqpError(f'The Water Quality Portal did not answer {url} after {self.tries} tries: {problem}')


def _coordinate(value, limit):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if -limit <= number <= limit and number != 0 else None


def _observed_at(day_text, time_text, zone_text):
    """('2016-09-12', '10:30:00', 'EDT') -> aware datetime. Without a time: local midnight (America/New_York).
    None when the date or a given time zone cannot be read."""
    try:
        day = date.fromisoformat((day_text or '').strip())
    except ValueError:
        return None
    time_text, zone_text = (time_text or '').strip(), (zone_text or '').strip().upper()
    if not time_text:
        return datetime.combine(day, datetime.min.time(), tzinfo=LOCAL_TZ)
    if zone_text not in TIME_ZONES:
        return None
    try:
        clock = datetime.strptime(time_text, '%H:%M:%S').time()
    except ValueError:
        return None
    return datetime.combine(day, clock, tzinfo=timezone(timedelta(hours=TIME_ZONES[zone_text])))
