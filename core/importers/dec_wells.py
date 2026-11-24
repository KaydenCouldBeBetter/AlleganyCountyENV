"""NYS DEC Oil, Gas & Other Regulated Wells client (R5): fetch a county's wells from data.ny.gov (Socrata SODA 2).

No database access. Returns plain dataclasses; core/importers/dec_wells_loader.py maps them to Site + WellDetail.
Dataset szye-wmt3, checked Nov 23, 2026: one row per well (unique 14-digit API number), updated quarterly.
Code meanings are copied from DEC's data dictionary (NYSDEC_OilGasAndOtherRegulatedWells_DataDictionary.pdf).
"""
import hashlib
import json
import time
import urllib.parse
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from core.importers.usgs import RETRY_STATUSES, MAX_RETRY_WAIT, USER_AGENT, _retry_after, urllib_transport

BASE_URL = 'https://data.ny.gov/resource/szye-wmt3.json'
PAGE_LIMIT = 10000
NY_STATE_FIPS = '36'

# Only what the loader stores or reports. county is read only to report rows DEC files under another county.
COLUMNS = ('api_well_number', 'well_name', 'company_name', 'well_type', 'well_status', 'status_date',
           'date_spudded', 'true_vertical_depth_ft', 'drilled_depth_ft', 'surface_latitude', 'surface_longitude',
           'county')

WELL_TYPES = {
    'BR': 'Brine', 'DH': 'Dry hole', 'DS': 'Disposal', 'DW': 'Dry wildcat', 'GD': 'Gas development',
    'GE': 'Gas extension', 'GW': 'Gas wildcat', 'IG': 'Injection gas', 'IW': 'Enhanced oil recovery, injection',
    'LP': 'Liquefied petroleum gas storage', 'MB': 'Monitoring brine', 'MM': 'Monitoring, miscellaneous',
    'MS': 'Monitoring storage', 'NL': 'Not listed', 'OD': 'Oil development', 'OE': 'Oil extension',
    'OW': 'Oil wildcat', 'SG': 'Stratigraphic', 'ST': 'Storage', 'TH': 'Geothermal',
}

WELL_STATUSES = {
    'AC': 'Active', 'AR': 'Application received', 'CA': 'Cancelled', 'DC': 'Drilling completed',
    'DD': 'Drilled deeper', 'DG': 'Drilling in progress', 'EX': 'Expired permit', 'IN': 'Inactive',
    'NR': 'Not reported on annual well report', 'PA': 'Plugged and abandoned', 'PI': 'Permit issued',
    'PB': 'Plugged back', 'PM': 'Plugged back multilateral', 'RE': 'Refunded fee', 'RW': 'Released, water well',
    'SI': 'Shut-in', 'TA': 'Temporarily abandoned', 'TR': 'Transferred permit', 'UN': 'Unknown',
    'UL': 'Unknown, located', 'UM': 'Unknown, not found', 'VP': 'Voided permit',
}
# Not every code in the data is in the dictionary (Nov 2026: 'CO', 11 Allegany rows). Pages show such a code as is.

LOADED_STATUSES = frozenset({'AC', 'IN'})  # D63: Active and Inactive wells only


class DecError(Exception):
    """data.ny.gov could not be reached or did not answer as documented."""


@dataclass(frozen=True)
class WellRecord:
    api_well_number: str        # 14 digits, e.g. '31003721660000'
    name: str
    company: str
    well_type: str              # DEC code, e.g. 'OD'
    well_status: str            # DEC code, e.g. 'AC'
    status_date: date | None
    spud_date: date | None
    total_depth_ft: int | None  # true vertical depth, else drilled depth; DEC writes 0 for unknown
    lat: float | None           # None when DEC has no usable surface location
    lon: float | None
    county: str                 # DEC's county name, for reporting only (filtering is by code, never by name)


def format_api(number):
    """'31003721660000' -> '31-003-72166-00-00' (state, county, hole, sidetrack, completion)."""
    return f'{number[:2]}-{number[2:5]}-{number[5:10]}-{number[10:12]}-{number[12:14]}'


class DecWellsClient:
    def __init__(self, *, base_url=BASE_URL, transport=urllib_transport, sleep=time.sleep, tries=3, timeout=60,
                 page_limit=PAGE_LIMIT):
        self.base_url = base_url
        self.transport = transport
        self.sleep = sleep
        self.tries = tries
        self.timeout = timeout
        self.page_limit = page_limit
        self._sha256 = hashlib.sha256()
        self.bytes_read = 0

    @property
    def checksum(self):
        """SHA-256 over every response body accepted so far, in fetch order (ImportRun.file_sha256)."""
        return self._sha256.hexdigest()

    def get(self, url):
        """GET one page and return its JSON list, retrying transient failures."""
        headers = {'Accept': 'application/json', 'User-Agent': USER_AGENT}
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
                    raise DecError(f'data.ny.gov refused {url}: {problem}')
                wait = _retry_after(response_headers)
            if attempt < self.tries:
                self.sleep(min(wait if wait is not None else 2 ** attempt, MAX_RETRY_WAIT))
        raise DecError(f'data.ny.gov did not answer {url} after {self.tries} tries: {problem}')

    def _accept(self, url, body):
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise DecError(f'data.ny.gov sent something other than JSON for {url}: {exc}') from exc
        if not isinstance(data, list):
            raise DecError(f'data.ny.gov sent an unexpected JSON document for {url}.')
        self._sha256.update(body)
        self.bytes_read += len(body)
        return data

    def county_wells(self, county_fips):
        """Every well DEC files under this county code, as (records, problems). county_fips is the 5-digit state +
        county code; DEC's county_code is the county part (Allegany 36003 -> 3). Problems are row-level
        messages for rows that could not be read; they are reported, not fatal."""
        if len(county_fips) != 5 or not county_fips.isdigit() or county_fips[:2] != NY_STATE_FIPS:
            raise DecError(f'{county_fips!r} is not a New York county FIPS code (36xxx); DEC covers New York only.')
        records, problems, seen = [], [], set()
        offset = 0
        while True:
            query = urllib.parse.urlencode({
                '$select': ','.join(COLUMNS),
                '$where': f'county_code={int(county_fips[2:])}',
                '$order': 'api_well_number',   # stable order, so offset paging neither skips nor repeats rows
                '$limit': self.page_limit,
                '$offset': offset,
            })
            page = self.get(f'{self.base_url}?{query}')
            for row in page:
                record, problem = parse_row(row)
                if problem:
                    problems.append(problem)
                    continue
                if record.api_well_number in seen:
                    raise DecError(f'data.ny.gov returned well {record.api_well_number} twice; the dataset may have '
                                   'changed during the download. Run the import again.')
                seen.add(record.api_well_number)
                records.append(record)
            if len(page) < self.page_limit:
                return records, problems
            offset += self.page_limit


def parse_row(row):
    """One data.ny.gov row -> (WellRecord, None), or (None, problem) when it cannot be used at all."""
    if not isinstance(row, dict):
        return None, 'a row that is not a JSON object'
    number = str(row.get('api_well_number') or '').strip()
    if len(number) != 14 or not number.isdigit():
        return None, f'a row with API well number {number!r} (expected 14 digits)'
    lat, lon = _number(row.get('surface_latitude')), _number(row.get('surface_longitude'))
    located = lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0, 0)
    depth = _number(row.get('true_vertical_depth_ft')) or _number(row.get('drilled_depth_ft'))
    return WellRecord(
        api_well_number=number,
        name=_text(row.get('well_name')),
        company=_text(row.get('company_name')),
        well_type=_text(row.get('well_type')).upper(),
        well_status=_text(row.get('well_status')).upper(),
        status_date=_date(row.get('status_date')),
        spud_date=_date(row.get('date_spudded')),
        total_depth_ft=int(depth) if depth and depth > 0 else None,
        lat=float(lat) if located else None,
        lon=float(lon) if located else None,
        county=_text(row.get('county')),
    ), None


def _text(value):
    return ' '.join(str(value).split()) if value is not None else ''


def _number(value):
    try:
        return Decimal(str(value)) if value not in (None, '') else None
    except InvalidOperation:
        return None


def _date(value):
    """Socrata floating timestamps: '1902-09-19T00:00:00.000' -> date(1902, 9, 19)."""
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _api_message(body):
    """Socrata errors carry a JSON 'message' (e.g. 'No such column')."""
    try:
        message = json.loads(body).get('message')
    except (ValueError, AttributeError):
        return ''
    return f': {str(message)[:200]}' if message else ''
