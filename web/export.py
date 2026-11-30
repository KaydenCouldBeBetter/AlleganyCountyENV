"""CSV exports from the Analyze tools (A-07, US-11; docs/session-9-analyst-plan.md, section 2).

The file is built inside the request, as the user, with the same filters and provisional setting as the page, and
the core_exportlog row is written in the same transaction (the identity middleware's): if the log row cannot be
written, nothing is downloaded. Row-level security lets a user log only their own export, with their real role
(0009: own_insert).
"""
import csv
import hashlib
import io
from decimal import Decimal

from django.db import connection

from core.models import ExportLog

# A cell a spreadsheet would read as a formula. Only text is checked: numbers and dates are written by the app.
FORMULA_STARTS = ('=', '+', '-', '@', '\t', '\r')


def cell(value):
    """One CSV cell: text that could start a formula gets a leading apostrophe; numbers lose trailing zeros."""
    if value is None:
        return ''
    if isinstance(value, str):
        return f"'{value}" if value.startswith(FORMULA_STARTS) else value
    if isinstance(value, Decimal):
        return format(value.normalize(), 'f')
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return str(value)


def build_csv(header_lines, columns, rows):
    """UTF-8 with a byte-order mark (so spreadsheets read accents), CRLF line ends. `header_lines` come first, each
    as one cell starting with '#'; then the column names; then the rows."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\r\n')
    for line in header_lines:
        writer.writerow([f'# {line}'])
    writer.writerow(columns)
    for row in rows:
        writer.writerow([cell(v) for v in row])
    return out.getvalue().encode('utf-8-sig')


def import_run_dates(run_ids):
    """{import run id: local date it finished}, through the narrow definer function of migration 0029 (Q1)."""
    run_ids = sorted({r for r in run_ids if r is not None})
    if not run_ids:
        return {}
    with connection.cursor() as cursor:
        cursor.execute('SELECT import_run_id, retrieved FROM public.import_run_dates(%s::bigint[])', [run_ids])
        return dict(cursor.fetchall())


def log_export(user, tool, filters, row_count, content):
    """The core_exportlog row: who (with their role as the database sees it), when, which tool, the filters, the row
    count and the file's SHA-256. Must succeed before the file is sent."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT public.app_role()')
        role = cursor.fetchone()[0]
    return ExportLog.objects.create(user=user, role=role, tool=tool, filters=filters, row_count=row_count,
                                    file_sha256=hashlib.sha256(content).hexdigest())
