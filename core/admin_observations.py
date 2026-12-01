"""S-02 to S-06 Readings (US-14, US-15, US-17), for Stewards in their towns and Admins everywhere. Plan:
docs/session-11-staff-readings.md.

Row-level security lets any signed-in role read provisional readings in every town, so a Steward's list is limited to
their towns here. Who may change a reading, and what, is the database's decision (0009, 0032).
"""
from datetime import datetime, time, timedelta

from django.contrib import admin
from django.db.models import Q
from django.utils import timezone
from django.utils.html import format_html

from accounts.staff import database_role
from web.display import censored_value

from .admin_sites import staff_towns
from .admin_text import DISPLAY_TZ, eastern_minute
from .importers.usgs_loader import SOURCE_NAME as USGS
from .models import DataSource, Locality, Observation, Parameter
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


def person_name(user):
    """Their name, never their email (a username is an email)."""
    account = getattr(user, 'account', None)
    return account.full_name if account else f'User #{user.pk}'


def _id(value):
    """An id from the URL, or None. ASCII digits only, and few enough for a bigint (int() raises past 4,300)."""
    return int(value) if value and value.isascii() and value.isdigit() and len(value) < 19 else None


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
    actions = None
    fields = readonly_fields = ('site_text', 'town_text', 'measure', 'observed', 'value_text', 'status_badge',
                                'provenance')

    view_roles = ('steward', 'admin')

    def lookup_allowed(self, lookup, value, request=None):
        """Only the filters above: no reading other fields (or people's) through the URL."""
        return lookup in {f.parameter_name for f in self.list_filter}

    def get_queryset(self, request):
        return (staff_readings(request)
                .select_related('site__locality', 'parameter__canonical_unit', 'data_source', 'entered_by__account')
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
        flags = ''.join(sorted(q.code for q in obj.qualifiers.all() if q.code in ('<', '>')))
        return f'{censored_value(obj.value, flags)} {obj.parameter.canonical_unit.symbol}'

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
