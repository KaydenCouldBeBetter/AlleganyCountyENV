"""Turn audit.audit_log JSON snapshots into readable before/after text (S-16, and later S-06).

Everything returned is plain data or already-escaped HTML; callers never mark audit values safe.
"""
import json

from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

# The 18 tables audit.log_change() is attached to (core/sql/0007_audit.sql).
AUDITED_TABLES = [
    'core_observation', 'core_observationqualifier', 'core_site', 'core_welldetail', 'core_spilldetail',
    'core_remediationdetail', 'core_standard', 'core_parameter', 'core_unit', 'core_waterclass',
    'core_datasource', 'core_sitetype', 'core_qualifier', 'core_locality', 'core_stewardassignment',
    'core_importrun', 'auth_user', 'auth_user_groups',
]

MAX_VALUE_CHARS = 80
MAX_LIST_FIELDS = 6


def short(value, limit=MAX_VALUE_CHARS):
    if value is None:
        text = 'null'
    elif isinstance(value, bool):
        text = 'true' if value else 'false'
    elif isinstance(value, (dict, list)):
        text = json.dumps(value, sort_keys=True)
    else:
        text = str(value)
    return text if len(text) <= limit else text[:limit - 1] + '…'


def changed_fields(old, new):
    """(field, old value, new value) for what the entry is about: only changed fields of an update, every field of an insert or delete."""
    old, new = old or {}, new or {}
    keys = list(dict.fromkeys([*new, *old]))
    if old and new:
        keys = [k for k in keys if old.get(k) != new.get(k)]
    return [(k, old.get(k), new.get(k)) for k in keys]


def side_html(old, new, side):
    """The Before (side='old') or After (side='new') cell of the list: a few `field: value` lines, or a dash."""
    snapshot = old if side == 'old' else new
    if not snapshot:
        return mark_safe('<div class="ae-small">—</div>')
    fields = changed_fields(old, new)
    shown = fields[:MAX_LIST_FIELDS]
    lines = format_html_join(
        mark_safe('<br>'), '{}: {}',
        ((k, short(o if side == 'old' else n)) for k, o, n in shown),
    )
    more = len(fields) - len(shown)
    if more > 0:
        lines = format_html('{}<br>+{} more', lines, more)
    return format_html('<div class="ae-small">{}</div>', lines)


def diff_table_html(old, new):
    """Full field-by-field table for the entry's detail page."""
    rows = changed_fields(old, new)
    if not rows:
        return mark_safe('<p>No field values were recorded.</p>')
    body = format_html_join(
        '', '<tr><th scope="row"><span class="ae-code">{}</span></th><td>{}</td><td>{}</td></tr>',
        ((k, short(o, 500), short(n, 500)) for k, o, n in rows),
    )
    return format_html(
        '<table><thead><tr><th scope="col">Field</th><th scope="col">Before</th><th scope="col">After</th></tr></thead>'
        '<tbody>{}</tbody></table>', body)
