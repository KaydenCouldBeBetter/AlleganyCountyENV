"""data.ny.gov (Socrata SODA 2) client shared by the DEC importers (wells R5, remediation sites R10, spills R11).

No database access. Each importer subclasses SocrataClient with its dataset id and turns rows into dataclasses:

    class DecWellsClient(SocrataClient):
        DATASET = 'szye-wmt3'
    for row in client.rows(select=[...], where='county_code=3', order='api_well_number'): ...

Retries 429/5xx and network errors, checks every page is a JSON list, and keeps a SHA-256 over every response
body (ImportRun.file_sha256). Paging is by $offset over a stable $order, so it neither skips nor repeats rows.
"""
import hashlib
import json
import time
import urllib.parse
from datetime import date
from decimal import Decimal, InvalidOperation

from core.importers.usgs import MAX_RETRY_WAIT, RETRY_STATUSES, USER_AGENT, _retry_after, urllib_transport

BASE_URL = 'https://data.ny.gov/resource/'
PAGE_LIMIT = 10000
NY_STATE_FIPS = '36'


class SocrataError(Exception):
    """data.ny.gov could not be reached or did not answer as documented."""


def ny_county_code(county_fips):
    """'36003' -> 3. DEC datasets number counties by the FIPS county part; refuses anything outside New York."""
    if len(county_fips) != 5 or not county_fips.isdigit() or county_fips[:2] != NY_STATE_FIPS:
        raise SocrataError(f'{county_fips!r} is not a New York county FIPS code (36xxx); DEC covers New York only.')
    return int(county_fips[2:])


class SocrataClient:
    DATASET = None   # set by each subclass, e.g. 'szye-wmt3'

    def __init__(self, *, base_url=BASE_URL, transport=urllib_transport, sleep=time.sleep, tries=3, timeout=60,
                 page_limit=PAGE_LIMIT):
        self.url = f'{base_url}{self.DATASET}.json'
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

    def rows(self, *, select, where, order):
        """Yield every row matching `where`, page by page. `order` must be unique per row (e.g. the record id)."""
        offset = 0
        while True:
            query = urllib.parse.urlencode({'$select': ','.join(select), '$where': where, '$order': order,
                                            '$limit': self.page_limit, '$offset': offset})
            page = self.get(f'{self.url}?{query}')
            yield from page
            if len(page) < self.page_limit:
                return
            offset += self.page_limit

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
                    raise SocrataError(f'data.ny.gov refused {url}: {problem}')
                wait = _retry_after(response_headers)
            if attempt < self.tries:
                self.sleep(min(wait if wait is not None else 2 ** attempt, MAX_RETRY_WAIT))
        raise SocrataError(f'data.ny.gov did not answer {url} after {self.tries} tries: {problem}')

    def _accept(self, url, body):
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise SocrataError(f'data.ny.gov sent something other than JSON for {url}: {exc}') from exc
        if not isinstance(data, list):
            raise SocrataError(f'data.ny.gov sent an unexpected JSON document for {url}.')
        self._sha256.update(body)
        self.bytes_read += len(body)
        return data


def _api_message(body):
    """Socrata errors carry a JSON 'message' (e.g. 'No such column')."""
    try:
        message = json.loads(body).get('message')
    except (ValueError, AttributeError):
        return ''
    return f': {str(message)[:200]}' if message else ''


# --- row helpers shared by the dataset parsers -----------------------------------------------------------------

def text(value):
    """Collapse whitespace; None -> ''."""
    return ' '.join(str(value).split()) if value is not None else ''


def number(value):
    """Socrata numbers arrive as strings: '42.0384299' -> Decimal; missing or unreadable -> None."""
    try:
        return Decimal(str(value)) if value not in (None, '') else None
    except InvalidOperation:
        return None


def day(value):
    """Socrata floating timestamps: '1902-09-19T00:00:00.000' -> date(1902, 9, 19); missing or unreadable -> None."""
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None
