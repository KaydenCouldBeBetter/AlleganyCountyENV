"""S-02 to S-06 Readings (US-14, US-15, US-17), for Stewards in their towns and Admins everywhere. Plan:
docs/session-11-staff-readings.md.

Row-level security lets any signed-in role read provisional readings in every town, so a Steward's list is limited to
their towns here. Who may change a reading, and what, is the database's decision (0009, 0032).
"""
from datetime import datetime, time, timedelta, timezone as datetime_timezone

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.db.models import Q
from django.http import Http404, HttpResponseRedirect, QueryDict
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from accounts.staff import STAFF_ROLES, database_role
from web.display import censored_value, format_number, in_sentence

from .admin_sites import staff_towns
from .admin_text import DISPLAY_TZ, eastern_minute, person_name
from .importers.usgs_loader import SOURCE_NAME as USGS, owned_by_importer
from .models import DataSource, Locality, Observation, ObservationQualifier, Parameter, Qualifier, Site
from .staff_access import RoleModelAdmin

PROVISIONAL, VALIDATED, REJECTED = 'provisional', 'validated', 'rejected'
# USGS normally approves or revises its provisional readings itself, and stops updating one that a person has reviewed
# (D54), so the queue leaves them out unless asked (R1).
USGS_PROVISIONAL = Q(data_source__name=USGS, status=PROVISIONAL)


def staff_readings(request):
    """The readings this person works on: a Steward's towns, every town for an Admin, none for anyone else."""
    role = database_role(request)
    if role == 'admin':
        return Observation.objects.all()
    if role == 'steward':
        return Observation.objects.filter(site__locality__in=staff_towns(request))
    return Observation.objects.none()


def review_queue(request):
    """What S-02 opens on. The staff home pages (S-01, S-11) count this too, so their number always matches the list."""
    return staff_readings(request).filter(status=PROVISIONAL).exclude(USGS_PROVISIONAL)


MAX_AT_ONCE = 200
REVIEWS = {  # what: (new status, verb, verb after the count)
    'validate': (VALIDATED, 'Validate', 'validated'),
    'reject': (REJECTED, 'Reject', 'rejected'),
}
NOT_YOURS = 'Some of these readings are not in your towns, or no longer exist. Nothing was changed.'
REJECT_REASONS = ['Instrument fault', 'Sampling or handling error', 'Wrong site, time or unit', 'Implausible value',
                  'Duplicate', 'Other']


class ReviewStopped(Exception):
    """Ends a review with a message. Raised inside its transaction, so nothing is saved."""


class RejectForm(forms.Form):
    reason = forms.ChoiceField(choices=[('', 'Choose a reason'), *((r, r) for r in REJECT_REASONS)], error_messages={
        'required': 'Choose a reason for rejecting.', 'invalid_choice': 'Choose a reason for rejecting.'})
    details = forms.CharField(min_length=10, max_length=500, widget=forms.Textarea(attrs={'rows': 3}), error_messages={
        'required': 'Explain why in a sentence or two (at least 10 characters).',
        'min_length': 'Explain why in a sentence or two (at least 10 characters).'},
        help_text='Shown in the audit log and in the reading’s history. At least 10 characters.')


FIRST_YEAR = 2016  # readings are kept from 2016 on (requirements, section 2)
FIRST, SECOND = 'first', 'second'
# The flags a person may set. The others are USGS's own.
FLAGS = [('<', '< The actual value is less than the value shown (below the detection limit)'),
         ('>', '> The actual value is greater than the value shown'), ('e', 'e Estimated value')]


def staff_sites(request):
    """The monitoring sites this person may add readings at. Wells, spills and cleanup sites have none."""
    sites = Site.objects.filter(site_type__kind='monitoring').select_related('locality').order_by('name', 'pk')
    role = database_role(request)
    if role == 'admin':
        return sites
    return sites.filter(locality__in=staff_towns(request)) if role == 'steward' else sites.none()


def eastern_to_utc(day, at, repeated_hour):
    """The moment a date and time typed in Eastern time means. settings.TIME_ZONE is UTC, so Django would take it as
    UTC. Call it only with a date that has been checked: near year 9999 the conversion overflows."""
    typed = datetime.combine(day, at)
    first, second = (typed.replace(tzinfo=DISPLAY_TZ, fold=fold).astimezone(datetime_timezone.utc) for fold in (0, 1))
    if first.astimezone(DISPLAY_TZ).replace(tzinfo=None) != typed:
        raise ValidationError('This time doesn’t exist: the clocks went forward an hour that night.')
    if first != second and not repeated_hour:
        raise ValidationError('This time happened twice, because the clocks went back that night. Choose which one below.')
    return second if repeated_hour == SECOND else first


def lock_reading_slot(site_id, parameter_id, observed_at):
    """One person at a time may add a reading for this site, measure and moment, until their request ends. Without it,
    the same form sent twice at once would pass the duplicate check twice."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',
                       [f'reading:{site_id}:{parameter_id}:{observed_at.isoformat()}'])


def check_range(form, measure, value):
    """The database refuses these too (observation_check_range); this says it beside the value."""
    if measure and value is not None and not measure.plausible_min <= value <= measure.plausible_max:
        unit = measure.canonical_unit.symbol
        form.add_error('value', f'{format_number(value)} {unit} is outside the plausible range for '
                                f'{in_sentence(measure.name)} ({format_number(measure.plausible_min)}–'
                                f'{format_number(measure.plausible_max)} {unit}). Check the decimal point or the unit.')


def may_change(request, reading):
    """Whether the pages offer this person changes to this reading. Row-level security decides for real."""
    role = database_role(request)
    return role == 'admin' or (role == 'steward'
                               and staff_towns(request).filter(pk=reading.site.locality_id).exists())


class SiteChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f'{obj.name} · {obj.locality.name}'


class MeasureChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        low, high = format_number(obj.plausible_min), format_number(obj.plausible_max)
        return f'{obj.name} ({obj.canonical_unit.symbol}, {low}–{high})'


class AddForm(forms.ModelForm):
    """S-04. The site list, range and duplicate check come first here; row-level security, the range trigger and 0032's
    insert rule have the last word."""
    site = SiteChoice(Site.objects.none(), label='Monitoring site', error_messages={
        'required': 'Choose a monitoring site.', 'invalid_choice': 'Choose a monitoring site from the list.'})
    parameter = MeasureChoice(Parameter.objects.select_related('canonical_unit').order_by('name'), label='Measure',
                              help_text='With its unit and plausible range.')
    day = forms.DateField(label='Date observed', widget=forms.DateInput(attrs={'type': 'date'}))
    time = forms.TimeField(label='Time observed', widget=forms.TimeInput(attrs={'type': 'time'}),
                           help_text='Eastern time, as on a clock in New York.')
    repeated_hour = forms.ChoiceField(
        label='If that time happened twice', required=False,
        choices=[('', 'It didn’t'), (FIRST, 'The first time (daylight time)'), (SECOND, 'The second time (standard time)')],
        help_text='Only for 1:00 to 1:59 AM on the day the clocks go back.')
    value = forms.DecimalField(label='Value', max_digits=20, decimal_places=6,
                               widget=forms.NumberInput(attrs={'step': 'any'}), help_text='In the measure’s unit.')
    flags = forms.MultipleChoiceField(label='Flags', required=False, choices=FLAGS, widget=forms.CheckboxSelectMultiple)
    request = None  # set by ObservationAdmin.get_form

    class Meta:
        model = Observation
        fields = ['site', 'parameter', 'value']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['site'].queryset = sites = staff_sites(self.request)
        if database_role(self.request) == 'steward' and not sites.exists():
            self.fields['site'].help_text = 'There are no monitoring sites in your assigned towns.'

    def clean_flags(self):
        flags = self.cleaned_data['flags']
        if '<' in flags and '>' in flags:
            raise ValidationError('A value can’t be both less than and greater than the one shown.')
        return flags

    def clean(self):
        cleaned = super().clean()
        check_range(self, cleaned.get('parameter'), cleaned.get('value'))
        if cleaned.get('day') and cleaned.get('time') is not None and 'repeated_hour' in cleaned:
            try:
                cleaned['observed_at'] = self.moment(cleaned)
            except ValidationError as error:
                self.add_error('time', error)
        if cleaned.get('site') and cleaned.get('parameter') and cleaned.get('observed_at'):
            self.check_duplicate(cleaned)
        return cleaned

    @staticmethod
    def moment(cleaned):
        now = timezone.now()
        if cleaned['day'].year < FIRST_YEAR:
            raise ValidationError(f'Readings are kept from {FIRST_YEAR} on.')
        future = ValidationError('The time can’t be in the future.')
        if cleaned['day'] > now.astimezone(DISPLAY_TZ).date():
            raise future
        moment = eastern_to_utc(cleaned['day'], cleaned['time'], cleaned['repeated_hour'])
        if moment > now:
            raise future
        return moment

    def check_duplicate(self, cleaned):
        site, measure, moment = cleaned['site'], cleaned['parameter'], cleaned['observed_at']
        lock_reading_slot(site.pk, measure.pk, moment)
        same = Observation.objects.filter(
            site=site, parameter=measure, observed_at=moment, data_source__name=DataSource.MANUAL,
        ).exclude(status=REJECTED).values_list('pk', flat=True).first()
        if same:
            self.add_error(None, f'This site already has a reading entered by hand for this measure and time (#{same}). '
                                 'Nothing was saved. To change that reading, correct it or reject it.')


NEED_REASON = 'Give a reason for the correction (at least 10 characters).'
STALE = ('Someone else changed this reading, or an import did, while you had it open. Nothing was saved. Open the reading '
         'again to see it as it is now.')


class CorrectForm(forms.ModelForm):
    """S-05. Only the value, with a new reason each time (0032). The status stays as it is (answer 6)."""
    value = forms.DecimalField(label='Value', max_digits=20, decimal_places=6,
                               widget=forms.NumberInput(attrs={'step': 'any'}))
    reason = forms.CharField(
        label='Reason for the correction', required=False, min_length=10, max_length=500,
        widget=forms.Textarea(attrs={'rows': 3}), error_messages={'min_length': NEED_REASON},
        help_text='Needed when the value changes: at least 10 characters. Saved in the audit log and the reading’s history.')
    opened = forms.CharField(widget=forms.HiddenInput, required=False)

    class Meta:
        model = Observation
        fields = ['value']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # As they are now: a save locks the reading before reading it (ObservationAdmin.get_object).
        self.state, self.before = snapshot(self.instance), self.instance.value
        self.initial.update(opened=self.state, value=f'{self.before.normalize():f}')

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('opened') != self.state:
            raise ValidationError(STALE, code='stale')
        value, reason = cleaned.get('value'), cleaned.get('reason')
        if value is None or 'reason' in self.errors:
            return cleaned
        if value == self.before:
            if reason:
                self.add_error('value', 'The value hasn’t changed. Change it, or clear the reason.')
            return cleaned
        check_range(self, self.instance.parameter, value)
        if not reason:
            self.add_error('reason', NEED_REASON)
        elif reason == self.instance.correction_reason:
            self.add_error('reason', 'This is the same as for the last correction. Say why you are changing it this time.')
        return cleaned


def flag_codes(reading):
    return sorted(q.code for q in reading.qualifiers.all())


def snapshot(reading):
    """What a page showed of a reading. A save is refused when this has changed: it could be a different number."""
    return f'{reading.pk}|{reading.value}|{reading.observed_at.isoformat()}|{reading.status}|{",".join(flag_codes(reading))}'


def lock_readings(readings):
    """Lock these readings until the request ends, in id order (two people can't deadlock), and return their ids. A
    change in progress finishes first. Row-level security leaves out any this person may not change."""
    return [r.pk for r in readings.order_by('pk').select_for_update(no_key=True, of=('self',)).only('pk')]


def save_review(readings, **values):
    return readings.update(**values)


def _id(value):
    """An id from the URL, or None. ASCII digits only, and few enough for a bigint (int() raises past 4,300)."""
    return int(value) if value and value.isascii() and value.isdigit() and len(value) < 19 else None


HISTORY = ('occurred_at', 'user_name', 'db_role', 'action', 'old_value', 'new_value', 'old_status', 'new_status',
           'old_observed_at', 'new_observed_at', 'reject_reason', 'correction_reason', 'flag_id', 'import_run_id')


def history_rows(reading):
    """S-06's rows, oldest first: one for each thing an audit entry changed. Plain text; the template escapes it."""
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT {", ".join(HISTORY)} FROM public.observation_history(%s)', [reading.pk])
        entries = [dict(zip(HISTORY, row, strict=True)) for row in cursor.fetchall()]
    flags = {q.pk: f'{q.code}: {q.meaning}' for q in Qualifier.objects.filter(pk__in=[e['flag_id'] for e in entries])}
    unit, rows = reading.parameter.canonical_unit.symbol, []
    for e in entries:
        imported = e['db_role'] == 'envdb_import'
        run = f'Import #{e["import_run_id"]}' if e['import_run_id'] and (imported or e['action'] == 'INSERT') else ''
        who = e['user_name'] or ('Import' if imported else 'System')  # never a database login's name
        rows += [{'when': eastern_minute(e['occurred_at']), 'who': who, 'action': action, 'field': field, 'old': old,
                  'new': new, 'reason': reason or run} for action, field, old, new, reason in _changes(e, unit, flags)]
    return rows


def _changes(e, unit, flags):
    """(action, field, old, new, reason) for each thing one entry of observation_history changed."""
    def value(number):
        return f'{format_number(number)} {unit}'

    flag = flags.get(e['flag_id'], 'Unknown flag')
    if e['action'] == 'INSERT':
        return [('Created', 'Value and status', '', f'{value(e["new_value"])} · {e["new_status"].capitalize()}', '')]
    if e['action'] == 'DELETE':
        return [('Deleted', 'Value and status', f'{value(e["old_value"])} · {e["old_status"].capitalize()}', '', '')]
    if e['action'] == 'FLAG_ADDED':
        return [('Flag added', 'Flag', '', flag, '')]
    if e['action'] == 'FLAG_REMOVED':
        return [('Flag removed', 'Flag', flag, '', '')]
    if e['action'] == 'FLAG_CHANGED':
        return [('Flag changed', 'Flag', '', flag, '')]
    changes = []
    if e['old_value'] != e['new_value']:
        changes.append(('Corrected' if e['user_name'] else 'Updated', 'Value', value(e['old_value']),
                        value(e['new_value']), e['correction_reason']))
    if e['old_observed_at'] != e['new_observed_at']:
        changes.append(('Updated', 'Time observed (ET)', eastern_minute(e['old_observed_at']),
                        eastern_minute(e['new_observed_at']), ''))
    if e['old_status'] != e['new_status']:
        action = {VALIDATED: 'Validated again' if e['old_status'] == REJECTED else 'Validated', REJECTED: 'Rejected',
                  PROVISIONAL: 'Returned to provisional'}[e['new_status']]
        changes.append((action, 'Status', e['old_status'].capitalize(), e['new_status'].capitalize(), e['reject_reason']))
    return changes or [('Updated', 'Other details', '', '', '')]


class _DefaultFilter(admin.SimpleListFilter):
    """A filter whose first choice is a default that still narrows the list, so it isn't called "All"."""
    default = None

    def choices(self, changelist):
        first, *rest = super().choices(changelist)
        values = {str(value) for value, _ in self.lookup_choices}
        yield {**first, 'display': self.default, 'selected': self.value() not in values}
        yield from rest


class StatusFilter(_DefaultFilter):
    title = 'status'
    parameter_name = 'status'
    default = 'Provisional'

    def lookups(self, request, model_admin):
        return [(VALIDATED, 'Validated'), (REJECTED, 'Rejected'), ('all', 'All')]

    def queryset(self, request, queryset):
        if self.value() == 'all':
            return queryset
        return queryset.filter(status=self.value() if self.value() in (VALIDATED, REJECTED) else PROVISIONAL)


class SourceFilter(_DefaultFilter):
    title = 'source'
    parameter_name = 'source'
    default = 'All but USGS provisional'

    def lookups(self, request, model_admin):
        return [('all', 'All sources')] + [
            (str(pk), name) for pk, name in DataSource.objects.order_by('name').values_list('pk', 'name')]

    def queryset(self, request, queryset):
        if self.value() == 'all':
            return queryset
        if self.value() in {value for value, _ in self.lookup_choices}:
            return queryset.filter(data_source_id=int(self.value()))
        return queryset.exclude(USGS_PROVISIONAL)


class TownFilter(admin.SimpleListFilter):
    title = 'town'
    parameter_name = 'town'

    def lookups(self, request, model_admin):
        towns = (staff_towns(request) if database_role(request) == 'steward'
                 else Locality.objects.filter(level='town').order_by('name'))
        return [(str(pk), name) for pk, name in towns.values_list('pk', 'name')]

    def queryset(self, request, queryset):
        town = _id(self.value())
        return queryset if town is None else queryset.filter(site__locality_id=town)


class MeasureFilter(admin.SimpleListFilter):
    title = 'measure'
    parameter_name = 'measure'

    def lookups(self, request, model_admin):
        return [(str(pk), name) for pk, name in Parameter.objects.order_by('name').values_list('pk', 'name')]

    def queryset(self, request, queryset):
        measure = _id(self.value())
        return queryset if measure is None else queryset.filter(parameter_id=measure)


class ObservedFilter(admin.SimpleListFilter):
    title = 'date observed'
    parameter_name = 'observed'

    def lookups(self, request, model_admin):
        return [('week', 'Past 7 days'), ('month', 'This month'), ('year', 'This year')]

    def queryset(self, request, queryset):
        today = timezone.now().astimezone(DISPLAY_TZ).date()
        first = {'week': today - timedelta(days=6), 'month': today.replace(day=1),
                 'year': today.replace(month=1, day=1)}.get(self.value())
        if first is None:
            return queryset
        return queryset.filter(observed_at__gte=datetime.combine(first, time.min, tzinfo=DISPLAY_TZ))


@admin.register(Observation)
class ObservationAdmin(RoleModelAdmin):
    change_list_template = 'admin/core/observation/change_list.html'
    list_display = ('reading_id', 'site_text', 'town_text', 'measure', 'value_text', 'observed', 'provenance',
                    'status_badge')
    list_display_links = ('reading_id',)
    list_filter = (StatusFilter, SourceFilter, TownFilter, MeasureFilter, ObservedFilter)
    search_fields = ('=id', 'site__name', 'site__source_site_id')
    list_per_page = 50
    show_full_result_count = False
    actions = ['validate_selected', 'reject_selected']
    change_form_template = 'admin/core/observation/change_form.html'
    details = ('site_text', 'town_text', 'measure', 'observed', 'value_text', 'flags_text', 'status_badge', 'review_text',
               'provenance', 'correction_text')

    view_roles = ('steward', 'admin')
    add_roles = ('steward', 'admin')
    change_roles = ('steward', 'admin')

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (obj is None or may_change(request, obj))

    def lookup_allowed(self, lookup, value, request=None):
        """Only the filters above: no reading other fields (or people's) through the URL."""
        return lookup in {f.parameter_name for f in self.list_filter}

    def get_object(self, request, object_id, from_field=None):
        """Any reading this person may read, not only those they list: one in another town opens view-only and says
        why. For a save, lock it first, so every check sees what a change in progress left."""
        pk = _id(object_id)
        if pk is None:
            return None
        if request.method == 'POST':
            lock_readings(Observation.objects.filter(pk=pk))
        return self.with_details(Observation.objects.filter(pk=pk)).first()

    # --- add (S-04) and correct (S-05) ------------------------------------------------------------------
    def get_readonly_fields(self, request, obj=None):
        return () if obj is None else self.details

    def get_fieldsets(self, request, obj=None):
        # A description isn't escaped: format_html escapes the names put into it.
        if obj is not None and not self.has_change_permission(request, obj):
            mine = ', '.join(t.name for t in staff_towns(request)) or 'none'
            return [('Reading', {'fields': self.details, 'description': format_html(
                'This reading is at a site in the Town of {}, which isn’t one of your assigned towns ({}), so you can’t '
                'change it. Ask an Admin to assign {} to you, or open a reading in your towns.',
                obj.site.locality.name, mine, obj.site.locality.name)})]
        if obj is not None:
            about = ['The old value is kept in the history. The status doesn’t change.']
            if obj.status == VALIDATED:
                about.append('This reading is validated, so the corrected value appears on public pages at once.')
            if obj.import_run_id and owned_by_importer(obj):
                about.append(f'Once corrected, it will no longer be updated by imports from {obj.data_source.name}.')
            return [('Reading', {'fields': self.details}),
                    ('Correct the value', {'fields': ('value', 'reason', 'opened'),
                                           'description': format_html('{}', ' '.join(about))})]
        # A description isn't escaped, so format_html escapes the name.
        about = format_html('Entered by {} (manual entry), from the source Manual entry. The reading is provisional until '
                            'someone reviews it.', person_name(request.user))
        return [('Where and what', {'fields': ('site', 'parameter')}),
                ('Reading', {'fields': ('day', 'time', 'repeated_hour', 'value', 'flags'), 'description': about})]

    def get_form(self, request, obj=None, change=False, **kwargs):
        if obj is None:
            kwargs['form'] = AddForm
        elif self.has_change_permission(request, obj):
            kwargs['form'] = CorrectForm
        form = super().get_form(request, obj, change=change, **kwargs)
        form.request = request
        return form

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        return db_field.formfield(**kwargs)  # no "add another" or "view" links beside the lists

    def save_model(self, request, obj, form, change):
        if change:
            if form.cleaned_data['value'] != form.before:
                obj.correction_reason = form.cleaned_data['reason']
                # Only these two: anything else someone has just changed stays. If row-level security hides the row,
                # this raises NotUpdated, which refusal_message explains.
                obj.save(update_fields=['value', 'correction_reason'])
            return
        obj.observed_at = form.cleaned_data['observed_at']
        obj.entered_by, obj.status = request.user, PROVISIONAL
        obj.data_source = DataSource.objects.get(name=DataSource.MANUAL)
        obj.save(force_insert=True)
        for flag in Qualifier.objects.filter(code__in=form.cleaned_data['flags']):
            ObservationQualifier.objects.create(observation=obj, qualifier=flag)
        messages.info(request, 'It is provisional until someone reviews it.')

    def render_change_form(self, request, context, add=False, change=False, form_url='', obj=None):
        # The template shows the history link and these buttons only where show_tools is true.
        context.update(show_tools=bool(obj) and self.has_change_permission(request, obj), reviews=[
            {'what': what, 'label': f'{verb}…'} for what, (status, verb, _) in REVIEWS.items()
            if obj and obj.status != status])
        return super().render_change_form(request, context, add=add, change=change, form_url=form_url, obj=obj)

    # --- history (S-06) ---------------------------------------------------------------------------------
    def history_view(self, request, object_id, extra_context=None):
        """The audit log's entries for one reading, instead of Django's own log, so imports show too. What a Steward
        may see is decided by observation_history (0033), not by the check here."""
        reading = self.get_object(request, object_id)
        if not self.has_view_permission(request, reading):
            raise PermissionDenied
        if reading is None:
            return self._get_obj_does_not_exist_redirect(request, self.opts, object_id)
        if not may_change(request, reading):
            raise PermissionDenied
        return TemplateResponse(request, 'admin/core/observation/history.html', {
            **self.admin_site.each_context(request), 'opts': self.opts, 'title': f'Change history: reading {reading.pk}',
            'reading': reading, 'about': f'{reading.site.name} · {reading.parameter.name} · '
                                         f'{eastern_minute(reading.observed_at)} ET',
            'rows': history_rows(reading), **(extra_context or {})})

    def has_review_permission(self, request):
        return self._role_in(request, STAFF_ROLES)

    def get_queryset(self, request):
        return self.with_details(staff_readings(request))

    @staticmethod
    def with_details(readings):
        return (readings
                .select_related('site__locality', 'parameter__canonical_unit', 'data_source', 'entered_by__account',
                                'reviewed_by__account', 'corrected_by__account')
                .prefetch_related('qualifiers').order_by('observed_at', 'pk'))

    def changelist_view(self, request, extra_context=None):
        reviewing = request.GET.get('status') not in (VALIDATED, REJECTED, 'all')
        known = {'all', *(str(pk) for pk in DataSource.objects.values_list('pk', flat=True))}
        show_usgs = request.GET.copy()
        show_usgs['source'] = 'all'
        show_usgs.pop('p', None)  # the page number
        return super().changelist_view(request, {
            'title': 'Review queue: provisional readings' if reviewing else 'Readings',
            'unfiltered_queue': reviewing and not set(request.GET) - {'status', 'p', 'o'},
            'show_usgs': f'?{show_usgs.urlencode()}',
            # Whether the default source filter is hiding something this person could otherwise see here.
            'usgs_hidden': (request.GET.get('source') not in known
                            and request.GET.get('status') not in (VALIDATED, REJECTED)
                            and staff_readings(request).filter(USGS_PROVISIONAL).exists()),
            'no_towns': database_role(request) == 'steward' and not staff_towns(request).exists(),
            **(extra_context or {})})

    # --- validate and reject (S-02, S-03) ---------------------------------------------------------------
    @admin.action(description='Validate selected readings', permissions=['review'])
    def validate_selected(self, request, queryset):
        return self.review_chosen(request, 'validate', queryset)

    @admin.action(description='Reject selected readings…', permissions=['review'])
    def reject_selected(self, request, queryset):
        return self.review_chosen(request, 'reject', queryset)

    def review_chosen(self, request, what, queryset):
        ids = list(queryset.order_by('pk').values_list('pk', flat=True)[:MAX_AT_ONCE + 1])
        if len(ids) > MAX_AT_ONCE:
            messages.error(request, f'Choose up to {MAX_AT_ONCE} readings at a time (you chose {queryset.count():,}).')
            return None
        return self.review(request, what, ids, request.GET.urlencode(), confirmed=False)

    def get_urls(self):
        return [path('review/<str:what>/', self.admin_site.admin_view(self.review_view),
                     name='core_observation_review')] + super().get_urls()

    def review_view(self, request, what):
        """The confirmation page posts here, and so does a reading's own page (S-05). A GET names no readings, so it
        goes back to the list."""
        if what not in REVIEWS:
            raise Http404
        if not self.has_review_permission(request):
            raise PermissionDenied
        ids = [_id(value) for value in request.POST.getlist('ids')]
        return self.review(request, what, [] if None in ids else sorted(set(ids)), request.POST.get('filters', ''),
                           confirmed=request.POST.get('confirmed') == 'yes')

    def _review_readings(self, request, ids, status, done_word, *, confirmed):
        if not 0 < len(ids) <= MAX_AT_ONCE:
            raise ReviewStopped(f'Choose 1 to {MAX_AT_ONCE} readings. Nothing was changed.')
        # The changelist filters could quietly drop a reading someone else has just reviewed.
        chosen = staff_readings(request).filter(pk__in=ids)
        found = lock_readings(chosen) if confirmed else list(chosen.values_list('pk', flat=True))
        if len(found) != len(ids):
            raise ReviewStopped(NOT_YOURS)
        readings = list(self.with_details(Observation.objects.filter(pk__in=found)))
        already = [f'#{r.pk}' for r in readings if r.status == status]
        if already:
            raise ReviewStopped(f'Already {done_word}: {", ".join(already)}. Nothing was changed.')
        return found, readings

    def review(self, request, what, ids, filters, confirmed):
        """Ask first, showing every reading; then save all of them or none, and only what the page showed."""
        status, verb, done_word = REVIEWS[what]
        kept = QueryDict(mutable=True)  # only the list's own filters, so this can't lead anywhere else
        filter_names = {f.parameter_name for f in self.list_filter} | {'q', 'o'}
        for name, values in QueryDict(filters).lists():
            if name in filter_names:
                kept.setlist(name, values)
        back = reverse('admin:core_observation_changelist') + (f'?{kept.urlencode()}' if kept else '')
        form = RejectForm(request.POST if confirmed else None) if what == 'reject' else None
        changed = []
        try:
            # Keep the locks through the snapshot check, update and audit log.
            with transaction.atomic():
                found, readings = self._review_readings(request, ids, status, done_word, confirmed=confirmed)
                if confirmed:
                    seen = set(request.POST.getlist('seen'))
                    now = {snapshot(r): r.pk for r in readings}
                    changed = sorted(pk for shown, pk in now.items() if shown not in seen)
                    if not changed and (form is None or form.is_valid()) and seen == set(now):
                        reason = f'{form.cleaned_data["reason"]}: {form.cleaned_data["details"]}' if form else ''
                        if save_review(Observation.objects.filter(pk__in=found),
                                       status=status, reject_reason=reason) != len(found):
                            raise ReviewStopped(NOT_YOURS)
                        LogEntry.objects.log_actions(request.user.pk, readings, CHANGE, f'{done_word.capitalize()}.')
                        messages.success(request, self.review_message(what, len(found)))
                        return HttpResponseRedirect(back)
        except ReviewStopped as stopped:
            messages.error(request, str(stopped))
            return HttpResponseRedirect(back)
        except DatabaseError as error:
            refused = self.refusal_message(request, error)
            if not refused:
                raise
            messages.error(request, refused)
            return HttpResponseRedirect(back)

        count = len(readings)
        return TemplateResponse(request, 'admin/core/observation/review.html', {
            **self.admin_site.each_context(request), 'opts': self.opts, 'what': what, 'form': form, 'back': back,
            'title': f'{verb} {count} reading{"" if count == 1 else "s"}{"?" if what == "validate" else ""}',
            'button': f'{verb} {count} reading{"" if count == 1 else "s"}', 'filters': kept.urlencode(),
            'changed': ', '.join(f'#{pk}' for pk in changed),
            'rows': [{'id': r.pk, 'seen': snapshot(r), 'site': r.site.name, 'town': r.site.locality.name,
                      'measure': r.parameter.name, 'value': self.value_text(r), 'observed': eastern_minute(r.observed_at),
                      'provenance': self.provenance(r), 'status': self.status_badge(r), 'changed': r.pk in changed,
                      'source': r.data_source.name if r.import_run_id and owned_by_importer(r) else '',
                      'own': what == 'validate' and r.entered_by_id == request.user.pk} for r in readings]})

    @staticmethod
    def review_message(what, count):
        one = count == 1
        if what == 'validate':
            return f'{count} reading{"" if one else "s"} validated. {"It" if one else "They"} now ' \
                   f'appear{"s" if one else ""} on public pages.'
        return f'{count} reading{"" if one else "s"} rejected. {"It is" if one else "They are"} left out of every ' \
               'analysis and hidden from the public and Analysts.'

    # --- columns and read-only values -------------------------------------------------------------------
    @admin.display(description='ID', ordering='id')
    def reading_id(self, obj):
        return str(obj.pk)

    @admin.display(description='Site', ordering='site__name')
    def site_text(self, obj):
        return obj.site.name

    @admin.display(description='Town', ordering='site__locality__name')
    def town_text(self, obj):
        return obj.site.locality.name

    @admin.display(description='Measure', ordering='parameter__name')
    def measure(self, obj):
        return obj.parameter.name

    @admin.display(description='Value', ordering='value')
    def value_text(self, obj):
        """With its "<" or ">" flag, as the public pages show it: "< 5" is not 5."""
        flags = ''.join(code for code in flag_codes(obj) if code in ('<', '>'))
        return f'{censored_value(obj.value, flags)} {obj.parameter.canonical_unit.symbol}'

    @admin.display(description='Flags')
    def flags_text(self, obj):
        return ', '.join(f'{q.code}: {q.meaning}' for q in sorted(obj.qualifiers.all(), key=lambda q: q.code)) or 'None'

    @admin.display(description='Reviewed')
    def review_text(self, obj):
        if not obj.reviewed_by_id:
            return 'Not reviewed by a person'
        text = f'{person_name(obj.reviewed_by)}, {eastern_minute(obj.reviewed_at)} ET'
        return f'{text}: “{obj.reject_reason}”' if obj.status == REJECTED else text

    @admin.display(description='Last correction')
    def correction_text(self, obj):
        if not obj.corrected_at:
            return 'Not corrected'
        return f'{person_name(obj.corrected_by)}, {eastern_minute(obj.corrected_at)} ET: “{obj.correction_reason}”'

    @admin.display(description='Observed (ET)', ordering='observed_at')
    def observed(self, obj):
        return eastern_minute(obj.observed_at)

    @admin.display(description='Provenance')
    def provenance(self, obj):
        if obj.import_run_id:
            text = f'Import #{obj.import_run_id}'
        else:
            how = 'Manual ·' if obj.data_source.name == DataSource.MANUAL else 'Submitted by'
            text = f'{how} {person_name(obj.entered_by)}'
        return f'{text} · corrected' if obj.corrected_at else text

    @admin.display(description='Status', ordering='status')
    def status_badge(self, obj):
        return format_html('<span class="ae-badge ae-badge--{}">{}</span>', obj.status, obj.get_status_display())
