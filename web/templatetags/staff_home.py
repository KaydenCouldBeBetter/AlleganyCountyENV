"""What the staff home pages (S-01, S-11; templates/admin/index.html) show. Everything is read as the signed-in person,
so row-level security decides, and the review count is S-02's own definition (core.admin_observations.review_queue)."""
from django import template
from django.contrib.auth import get_user_model

from accounts.staff import database_role
from core.admin_imports import import_counties
from core.admin_observations import review_queue
from core.models import AuditLog, ImportRun, StewardAssignment
from web.display import site_display_name
from web.sites import EASTERN

register = template.Library()
AUDIT_ENTRIES = 4
RUN_BADGES = {'succeeded': 'validated', 'failed': 'exceeds', 'running': 'neutral'}


def _when(moment):
    return moment.astimezone(EASTERN).strftime('%Y-%m-%d %H:%M')


def _queue(request):
    waiting = review_queue(request)
    oldest = waiting.select_related('site', 'parameter').order_by('observed_at', 'pk').first()
    return {'count': waiting.count(), 'oldest': oldest and {
        'date': oldest.observed_at.astimezone(EASTERN).date().isoformat(), 'measure': oldest.parameter.name,
        'site': site_display_name(oldest.site.name)}}


def _towns():
    # Row-level security shows a Steward only their own assignments.
    assigned = StewardAssignment.objects.select_related('locality').order_by('locality__name')
    return [f'{a.locality.name}, all its towns' if a.locality.level == 'county' else f'Town of {a.locality.name}'
            for a in assigned]


def _latest_import():
    run = ImportRun.objects.select_related('data_source', 'locality').order_by('-started_at', '-pk').first()
    if run is None:
        return None
    return {'pk': run.pk, 'source': run.data_source.name,
            'area': run.locality.name if run.locality_id else 'All your towns', 'when': _when(run.started_at),
            'status': run.get_status_display(), 'badge': RUN_BADGES.get(run.status, 'neutral'),
            'counts': f'{run.rows_added:,} added · {run.rows_updated:,} updated · {run.rows_rejected:,} rejected'}


def _audit():
    entries = list(AuditLog.objects.order_by('-occurred_at', '-id')[:AUDIT_ENTRIES])
    names = dict(get_user_model().objects.filter(pk__in=[e.user_id for e in entries if e.user_id])
                 .values_list('pk', 'username'))
    return [{'pk': e.pk, 'when': _when(e.occurred_at), 'action': e.action.lower(), 'table': e.table_name,
             'row': e.row_pk,
             'who': names.get(e.user_id, f'user #{e.user_id}') if e.user_id else f'system ({e.db_role})'}
            for e in entries]


@register.simple_tag(takes_context=True)
def staff_home(context):
    request = context['request']
    role = database_role(request)
    cards = {'role': role, 'queue': _queue(request), 'run': _latest_import(),
             'may_import': import_counties(request).exists()}     # the same rule as the Run an import page
    if role == 'steward':
        cards['towns'] = _towns()
    elif role == 'admin':
        cards['audit'] = _audit()
    return cards
