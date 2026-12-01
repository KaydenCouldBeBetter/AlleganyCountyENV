"""S-09 Run an import (US-13; docs/session-11-staff-imports.md): /staff/imports/run/ and each request's own page.

These pages only save and show requests. The worker (core/importers/worker.py) runs them with its own login, so nothing
here may import it or use the import login. Who may ask, and who sees a request, is row-level security's decision (0034).
"""
from datetime import timedelta

from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models import Max
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.http import require_GET

from accounts.staff import database_role

from .admin_text import eastern_minute, person_name
from .importers.registry import IMPORTERS
from .models import ImportRequest, ImportRun, Locality
from .refusals import refusal_message

WAIT = timedelta(minutes=10)              # after a source's last request ended (Kayden, I2)
NO_WORKER_AFTER = timedelta(minutes=2)    # the worker looks every 5 seconds
SLOW_AFTER = timedelta(minutes=15)        # the slowest import so far took under 2 minutes
RECENT = 5
IN_PROGRESS = (ImportRequest.WAITING, ImportRequest.RUNNING)
STATUS_BADGE = {'waiting': 'neutral', 'running': 'neutral', 'succeeded': 'validated', 'failed': 'exceeds'}
COUNTIES = Locality.objects.filter(level='county').only('name', 'level').order_by('name')

# Only the columns 0034 lets the web app insert. The ORM would name every column, and the database would refuse it.
INSERT = 'INSERT INTO core_importrequest (importer, locality_id, requested_by_id) VALUES (%s, %s, %s) RETURNING id'

READINGS = ('New readings, saved as validated or provisional depending on their status at the source.',
            'Readings already here whose value, status or flags have changed at the source.',
            'Values that couldn’t be used, so they weren’t saved.',
            'Readings a person has reviewed or corrected. Imports never change them.')
MEANINGS = {'usgs': READINGS, 'wqp': READINGS, **{
    code: (f'New {things}.', f'{things[:1].upper()}{things[1:]} already here whose details have changed at the source.',
           'Records that couldn’t be used, so nothing was saved from them.')
    for code, things in (('dec_wells', 'wells'), ('dec_remediation', 'cleanup sites'), ('dec_spills', 'spills'))}}


def import_counties(request):
    """The counties this person may import: all of them for an Admin; for a Steward, those they're assigned as a whole.
    app_localities() has a county's id only then, and 0034 uses the same rule."""
    if database_role(request) == 'admin':
        return COUNTIES.all()
    with connection.cursor() as cursor:
        cursor.execute('SELECT app_localities()')
        return COUNTIES.filter(pk__in=cursor.fetchone()[0] or [])


def again_after(ended):
    """When the wait is over, to the next whole minute, so it's never too early."""
    return f'{eastern_minute(ended + WAIT + timedelta(minutes=1, microseconds=-1))[-5:]} ET'


def why_not_now(importer, county):
    """Why this import can't be asked for right now, or None. The form enforces the wait; the database refuses a second
    request while one is waiting or running, even if two people ask at once."""
    label, same = IMPORTERS[importer].label, ImportRequest.objects.filter(importer=importer, locality=county)
    current = same.filter(status__in=IN_PROGRESS).first()
    if current:
        return format_html('{} for {}: this import is already {}. <a href="{}">See its progress</a>', label, county.name,
                           current.status, reverse('staff_import_request', args=[current.pk]))
    ended = same.filter(finished_at__gt=timezone.now() - WAIT).aggregate(m=Max('finished_at'))['m']
    if ended:
        return (f'{label} for {county.name}: the last import ended less than {WAIT.seconds // 60} minutes ago. '
                f'Try again after {again_after(ended)}.')
    return None


class CountyField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.name


class ImportForm(forms.Form):
    importer = forms.ChoiceField(label='Source', choices=[('', 'Choose a source'), *ImportRequest.IMPORTERS])
    county = CountyField(queryset=Locality.objects.none(), label='Area', empty_label=None,
                         help_text='Each import covers the whole county.')

    def __init__(self, *args, counties, **kwargs):
        super().__init__(*args, label_suffix=':', **kwargs)
        self.fields['county'].queryset = counties

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('importer') and cleaned.get('county'):
            problem = why_not_now(cleaned['importer'], cleaned['county'])
            if problem:
                raise ValidationError(problem)
        return cleaned


def save_request(request, importer, county):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(INSERT, [importer, county.pk, request.user.pk])
        return cursor.fetchone()[0]


def last_successes(counties):
    """Each source's last successful import, for each county: [(label, county, when)]."""
    names = [importer.source_name for importer in IMPORTERS.values()]
    found = {(row['data_source__name'], row['locality']): row['last'] for row in
             ImportRun.objects.filter(status='succeeded', locality__in=counties, data_source__name__in=names)
             .values('data_source__name', 'locality').annotate(last=Max('finished_at')).order_by()}
    return [{'label': importer.label, 'county': county.name,
             'when': eastern_minute(found[key]) if (key := (importer.source_name, county.pk)) in found else 'Never'}
            for county in counties for importer in IMPORTERS.values()]


def _requests():
    return ImportRequest.objects.select_related('requested_by__account', 'import_run__data_source').prefetch_related(
        'locality')


def _summary(asked):
    return {'pk': asked.pk, 'label': IMPORTERS[asked.importer].label, 'county': asked.locality.name,
            'asked': eastern_minute(asked.requested_at), 'by': person_name(asked.requested_by),
            'status': asked.get_status_display(), 'badge': STATUS_BADGE[asked.status]}


def _page(request, template, context, status=200):
    return TemplateResponse(request, f'admin/imports/{template}.html',
                            {**admin.site.each_context(request), **context}, status=status)


def run_import(request):
    counties = list(import_counties(request))
    if not counties:
        is_admin = database_role(request) == 'admin'
        return _page(request, 'run', {'title': 'Run an import', 'no_county': is_admin}, status=200 if is_admin else 403)
    allowed = import_counties(request)
    if request.method == 'POST':
        form = ImportForm(request.POST, counties=allowed)
        if form.is_valid():
            importer, county = form.cleaned_data['importer'], form.cleaned_data['county']
            try:
                pk = save_request(request, importer, county)
            except DatabaseError as error:
                taken = isinstance(error, IntegrityError) and 'import_request_one_at_a_time' in str(error)
                said = (why_not_now(importer, county) or 'Someone else has just asked for this import.') if taken \
                    else refusal_message(error)
                if not said:
                    raise
                form.add_error(None, said)
            else:
                return HttpResponseRedirect(reverse('staff_import_request', args=[pk]))
    else:
        chosen = request.GET.get('importer')
        form = ImportForm(counties=allowed, initial={'importer': chosen if chosen in IMPORTERS else ''})
    return _page(request, 'run', {
        'title': 'Run an import', 'form': form, 'last': last_successes(counties),
        'recent': [_summary(asked) for asked in _requests().order_by('-requested_at', '-pk')[:RECENT]]})


def _took(run):
    minutes, seconds = divmod(round((run.finished_at - run.started_at).total_seconds()), 60)
    return f'{minutes} min {seconds} s' if minutes else f'{seconds} s'


@require_GET
def import_request(request, pk):
    asked = get_object_or_404(_requests(), pk=pk)
    run, now = asked.import_run, timezone.now()
    context = {
        'title': {'succeeded': 'Import finished'}.get(asked.status, f'Import {asked.status}'), 'asked': asked,
        'about': _summary(asked), 'run': run, 'in_progress': asked.status in IN_PROGRESS,
        'source_name': IMPORTERS[asked.importer].source_name, 'started': eastern_minute(asked.started_at),
        'finished': eastern_minute(asked.finished_at), 'is_admin': database_role(request) == 'admin'}
    if asked.status == ImportRequest.WAITING:
        context['no_worker'] = (now - asked.requested_at > NO_WORKER_AFTER
                                and not ImportRequest.objects.filter(status=ImportRequest.RUNNING).exists())
    elif asked.status == ImportRequest.RUNNING:
        context['slow'] = now - asked.started_at > SLOW_AFTER
    elif asked.status == ImportRequest.SUCCEEDED and run:
        counts = (('Added', run.rows_added), ('Updated', run.rows_updated), ('Rejected', run.rows_rejected),
                  ('Skipped', run.rows_skipped))
        context.update(took=_took(run), warnings=run.error_message.splitlines(),
                       results=[{'name': name, 'rows': f'{rows:,}', 'meaning': meaning}
                                for (name, rows), meaning in zip(counts, MEANINGS[asked.importer])])
    elif asked.status == ImportRequest.FAILED:
        context.update(may_ask=import_counties(request).filter(pk=asked.locality_id).exists(),
                       says_unchanged='Nothing was changed' in asked.error_message)
    return _page(request, 'request', context)
