"""HTTP retry policy shared by the Socrata, USGS and WQP clients."""

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRY_WAIT = 60  # seconds


def get_with_retries(url, headers, *, transport, timeout, sleep, tries, service, error_type, error_detail):
    """Return headers and body for an HTTP 200. The caller validates the body."""
    problem = None
    for attempt in range(1, tries + 1):
        wait = None
        try:
            status, response_headers, body = transport(url, headers, timeout)
        except OSError as exc:  # DNS, refused connection, timeout
            problem = f'network error: {exc}'
        else:
            if status == 200:
                return response_headers, body
            problem = f'HTTP {status}{error_detail(body)}'
            if status not in RETRY_STATUSES:
                raise error_type(f'{service} refused {url}: {problem}')
            wait = _retry_after(response_headers)
        if attempt < tries:
            sleep(min(wait if wait is not None else 2 ** attempt, MAX_RETRY_WAIT))
    raise error_type(f'{service} did not answer {url} after {tries} tries: {problem}')


def _retry_after(headers):
    try:
        return max(0, int(headers.get('retry-after')))
    except (TypeError, ValueError):
        return None
