import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django import forms
from django.contrib import admin
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.contrib.auth import get_user_model
from django.db.models import Count, OuterRef, Q, Subquery
from django.utils import timezone
from django.utils.html import format_html

from .admin_imports import import_counties
from .admin_text import person_name
from .audit_display import AUDITED_TABLES, diff_table_html, short, side_html
from .models import (AuditLog, DataSource, ExportLog, ImportRun, Locality, Parameter, Qualifier, SiteType, Standard,
                     Unit, WaterClass)
from .refusals import sqlstate
from .staff_access import RoleModelAdmin

DISPLAY_TZ = ZoneInfo('America/New_York')  # the S-16 column reads "When (ET)"
SYSTEM = 'system'


class UserFilter(admin.SimpleListFilter):
    title = 'user'
    parameter_name = 'user'

    def lookups(self, request, model_admin):
        ids = list(AuditLog.objects.order_by().values_list('user_id', flat=True).distinct())
        names = dict(get_user_model().objects.filter(pk__in=[i for i in ids if i]).values_list('pk', 'username'))
        people = sorted((names.get(i, f'user #{i}'), str(i)) for i in ids if i is not None)
        return [(SYSTEM, 'import / system')] + [(value, label) for label, value in people]

    def queryset(self, request, queryset):
        value = self.value()
        if value == SYSTEM:
            return queryset.filter(user_id__isnull=True)
        if value and value.isdigit():
            return queryset.filter(user_id=int(value))
        return queryset


class ActionFilter(admin.SimpleListFilter):
    title = 'action'
    parameter_name = 'action'

    def lookups(self, request, model_admin):
        return [(a, a.lower()) for a in ('INSERT', 'UPDATE', 'DELETE')]

    def queryset(self, request, queryset):
        return queryset.filter(action=self.value()) if self.value() in ('INSERT', 'UPDATE', 'DELETE') else queryset


class TableFilter(admin.SimpleListFilter):
    title = 'table'
    parameter_name = 'table'

    def lookups(self, request, model_admin):
        return [(t, t) for t in AUDITED_TABLES]

    def queryset(self, request, queryset):
        return queryset.filter(table_name=self.value()) if self.value() in AUDITED_TABLES else queryset


class DateFilter(admin.SimpleListFilter):
    title = 'date'
    parameter_name = 'when'
    field = 'occurred_at'

    def lookups(self, request, model_admin):
        return [('today', 'Today'), ('week', 'Past 7 days')]

    def queryset(self, request, queryset):
        today = datetime.combine(timezone.now().astimezone(DISPLAY_TZ).date(), time.min, tzinfo=DISPLAY_TZ)
        if self.value() == 'today':
            return queryset.filter(**{f'{self.field}__gte': today})
        if self.value() == 'week':
            return queryset.filter(**{f'{self.field}__gte': today - timedelta(days=6)})
        return queryset


@admin.register(AuditLog)
class AuditLogAdmin(RoleModelAdmin):
    """Read-only view of audit.audit_log (S-16, US-22). Admins only; the database enforces the same (RLS, no write grants)."""
    list_display = ('when', 'who', 'action_code', 'table_code', 'row_code', 'before', 'after')
    list_display_links = ('when',)
    list_filter = (UserFilter, ActionFilter, TableFilter, DateFilter)
    search_fields = ('=row_pk',)
    list_per_page = 50
    show_full_result_count = False
    actions = None
    fields = readonly_fields = ('when', 'who', 'db_role', 'action_code', 'table_code', 'row_code', 'changes')

    view_roles = ('admin',)

    # --- data ------------------------------------------------------------------------------------------
    def get_queryset(self, request):
        username = get_user_model().objects.filter(pk=OuterRef('user_id')).values('username')[:1]
        return super().get_queryset(request).annotate(user_name=Subquery(username)).order_by('-occurred_at', '-id')

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {'title': 'Audit log', **(extra_context or {})})

    # --- columns ---------------------------------------------------------------------------------------
    @admin.display(description='When (ET)', ordering='occurred_at')
    def when(self, obj):
        return obj.occurred_at.astimezone(DISPLAY_TZ).strftime('%Y-%m-%d %H:%M:%S')

    @admin.display(description='User')
    def who(self, obj):
        if obj.user_id is None:
            return f'system ({obj.db_role})'
        return getattr(obj, 'user_name', None) or f'user #{obj.user_id}'

    @admin.display(description='Action', ordering='action')
    def action_code(self, obj):
        return obj.action.lower()

    @admin.display(description='Table', ordering='table_name')
    def table_code(self, obj):
        return obj.table_name

    @admin.display(description='Row')
    def row_code(self, obj):
        return obj.row_pk

    @admin.display(description='Before')
    def before(self, obj):
        return side_html(obj.old_row, obj.new_row, 'old')

    @admin.display(description='After')
    def after(self, obj):
        return side_html(obj.old_row, obj.new_row, 'new')

    @admin.display(description='Changes')
    def changes(self, obj):
        return diff_table_html(obj.old_row, obj.new_row)


class ExportDateFilter(DateFilter):
    field = 'exported_at'


@admin.register(ExportLog)
class ExportLogAdmin(RoleModelAdmin):
    """Read-only view of core_exportlog (S-17, US-11): who exported what, when. Admins only; row-level security lets an
    Admin read every row and an Analyst or Steward only their own, and nobody changes or deletes one."""
    list_display = ('when', 'who', 'role', 'tool', 'filters_text', 'row_count', 'checksum')
    list_display_links = ('when',)
    list_filter = ('tool', 'role', ExportDateFilter)
    search_fields = ('user__username',)
    list_per_page = 50
    show_full_result_count = False
    actions = None
    fields = readonly_fields = ('when', 'who', 'role', 'tool', 'filters_text', 'filters_json', 'row_count', 'file_sha256')

    view_roles = ('admin',)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('user').order_by('-exported_at', '-id')

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {'title': 'Export log', **(extra_context or {})})

    @admin.display(description='When (ET)', ordering='exported_at')
    def when(self, obj):
        return obj.exported_at.astimezone(DISPLAY_TZ).strftime('%Y-%m-%d %H:%M:%S')

    @admin.display(description='User', ordering='user__username')
    def who(self, obj):
        return obj.user.username

    @admin.display(description='Filters')
    def filters_text(self, obj):
        filters = obj.filters if isinstance(obj.filters, dict) else {}
        return filters.get('label') or short(obj.filters)

    @admin.display(description='Filters as recorded')
    def filters_json(self, obj):
        return json.dumps(obj.filters, indent=2, sort_keys=True)

    @admin.display(description='File checksum')
    def checksum(self, obj):
        return obj.file_sha256[:12]


class SourceFilter(admin.SimpleListFilter):
    title = 'source'
    parameter_name = 'source'

    def lookups(self, request, model_admin):
        return [(str(pk), name) for pk, name in DataSource.objects.order_by('name').values_list('pk', 'name')]

    def queryset(self, request, queryset):
        return queryset.filter(data_source_id=int(self.value())) if (self.value() or '').isdigit() else queryset


class RunDateFilter(DateFilter):
    field = 'started_at'


STATUS_BADGE = {'succeeded': 'validated', 'failed': 'exceeds', 'running': 'neutral'}


@admin.register(ImportRun)
class ImportRunAdmin(RoleModelAdmin):
    """Read-only list of import runs (S-10, US-13). Which runs a Steward sees is decided by row-level security (their own
    runs and runs in their towns); this class adds no filter of its own, so the page and the database cannot disagree."""
    list_display = ('run', 'started', 'source', 'area', 'by', 'status_badge', 'rows_added', 'rows_updated', 'rows_rejected')
    list_display_links = ('run',)
    list_filter = ('status', SourceFilter, RunDateFilter)
    list_per_page = 50
    show_full_result_count = False
    actions = None
    fields = readonly_fields = ('run', 'started', 'finished', 'source', 'area', 'by', 'status_badge', 'rows_added',
                                'rows_updated', 'rows_rejected', 'rows_skipped', 'file_size_bytes', 'file_sha256',
                                'error_message')

    view_roles = ('steward', 'admin')

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('data_source', 'locality', 'run_by__account').order_by('-started_at', '-id')

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {'title': 'Import runs', 'may_import': import_counties(request).exists(),
                                                 **(extra_context or {})})

    @admin.display(description='Run', ordering='id')
    def run(self, obj):
        return f'#{obj.pk}'

    @staticmethod
    def _et(moment):
        return moment.astimezone(DISPLAY_TZ).strftime('%Y-%m-%d %H:%M') if moment else '—'

    @admin.display(description='Started (ET)', ordering='started_at')
    def started(self, obj):
        return self._et(obj.started_at)

    @admin.display(description='Finished (ET)')
    def finished(self, obj):
        return self._et(obj.finished_at)

    @admin.display(description='Source', ordering='data_source__name')
    def source(self, obj):
        return obj.data_source.name

    @admin.display(description='Area')
    def area(self, obj):
        return obj.locality.name if obj.locality_id else 'All your towns'

    @admin.display(description='By')
    def by(self, obj):
        return person_name(obj.run_by) if obj.run_by_id else 'scheduled'

    @admin.display(description='Status', ordering='status')
    def status_badge(self, obj):
        return format_html('<span class="ae-badge ae-badge--{}">{}</span>', STATUS_BADGE.get(obj.status, 'neutral'),
                           obj.get_status_display())


@admin.register(Locality)
class LocalityAdmin(RoleModelAdmin):
    """Read-only list of counties and towns (S-15, US-21). A county is added from the command line (`manage.py
    add_locality`, which downloads its boundaries), never here, so there is no add button and nothing to change."""
    list_display = ('name', 'level_text', 'fips', 'part_of', 'town_count', 'land_area_km2')
    list_display_links = ('name',)
    list_filter = ('level',)
    search_fields = ('name', 'fips')
    list_per_page = 50
    show_full_result_count = False
    actions = None
    fields = readonly_fields = ('name', 'level_text', 'fips', 'part_of', 'town_count', 'land_area_km2')

    view_roles = ('admin',)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('parent').annotate(towns=Count('children')).order_by('fips')

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {'title': 'Localities', **(extra_context or {})})

    @admin.display(description='Level', ordering='level')
    def level_text(self, obj):
        return obj.get_level_display()

    @admin.display(description='Part of', ordering='parent__name')
    def part_of(self, obj):
        return obj.parent.name if obj.parent_id else '—'

    @admin.display(description='Towns', ordering='towns')
    def town_count(self, obj):
        return obj.towns if obj.level == 'county' else '—'


class ReferenceAdmin(RoleModelAdmin):
    """The shared pattern for reference data (S-14, US-20): Admins list, add and change; nobody deletes. Rows are
    referenced by readings, sites and standards, so a delete would nearly always be refused by a foreign key; with no
    delete button there is nothing that fails. Form errors for a duplicate code or a bad range come from the model's
    own constraints (Django checks them before it writes), so they read as ordinary field errors, never a 500."""
    view_roles = ('admin',)
    add_roles = ('admin',)
    change_roles = ('admin',)
    list_per_page = 50
    show_full_result_count = False
    actions = None


@admin.register(Unit)
class UnitAdmin(ReferenceAdmin):
    list_display = ('name', 'symbol')
    search_fields = ('name', 'symbol')


@admin.register(WaterClass)
class WaterClassAdmin(ReferenceAdmin):
    list_display = ('code', 'description', 'citation')
    search_fields = ('code', 'description')


@admin.register(SiteType)
class SiteTypeAdmin(ReferenceAdmin):
    list_display = ('code', 'name', 'kind')
    list_filter = ('kind',)
    search_fields = ('code', 'name')


@admin.register(Qualifier)
class QualifierAdmin(ReferenceAdmin):
    list_display = ('code', 'meaning')
    search_fields = ('code', 'meaning')


@admin.register(Parameter)
class ParameterAdmin(ReferenceAdmin):
    list_display = ('code', 'name', 'canonical_unit', 'plausible_min', 'plausible_max')
    list_select_related = ('canonical_unit',)
    search_fields = ('code', 'name')


@admin.register(DataSource)
class DataSourceAdmin(ReferenceAdmin):
    list_display = ('name', 'home_url', 'terms_url')
    search_fields = ('name', 'attribution')


def describe_standard(standard):
    """"pH, class C, max, single sample, 2008-06-12 to open-ended": enough to find the standard in the list."""
    end = standard.effective_to.isoformat() if standard.effective_to else 'open-ended'
    where = f'class {standard.water_class.code}' if standard.water_class_id else 'all classes'
    return (f'{standard.parameter.name}, {where}, {standard.comparator}, {standard.get_averaging_period_display().lower()}, '
            f'{standard.effective_from.isoformat()} to {end}')


class StandardForm(forms.ModelForm):
    """Refuses overlapping effective dates in plain words, naming the other standard. The database's exclusion
    constraint (`standard_no_overlap`) stays the backstop; its own message would only say a constraint was violated."""

    class Meta:
        model = Standard
        fields = '__all__'

    def clean(self):
        data = super().clean()
        if self.errors or not data.get('effective_from'):
            return data
        if data.get('effective_to') and data['effective_to'] < data['effective_from']:
            # Said here because the overlap check below builds a date range, which the database refuses when it ends
            # before it starts. A field with an error is left out of the constraint checks, so none of them runs.
            self.add_error('effective_to', 'The end date cannot be before the start date.')
            return data
        others = Standard.objects.select_related('parameter', 'water_class').filter(
            parameter=data['parameter'], water_class=data.get('water_class'), comparator=data['comparator'],
            averaging_period=data['averaging_period'], effective_from__lte=data['effective_to'] or date.max)
        others = others.filter(Q(effective_to__isnull=True) | Q(effective_to__gte=data['effective_from']))
        if self.instance.pk:
            others = others.exclude(pk=self.instance.pk)
        other = others.first()
        if other:
            raise ValidationError(f'These dates overlap another standard: {describe_standard(other)}. '
                                  'Change the dates here, or end that standard first.', code='overlap')
        return data

    def validate_constraints(self):
        if not self.has_error(NON_FIELD_ERRORS, code='overlap'):   # already said, in better words
            super().validate_constraints()


@admin.register(Standard)
class StandardAdmin(ReferenceAdmin):
    """Water-quality standards (S-13, US-20): the limit, how it is compared, the class it applies to, its citation and
    the dates it is in force. Rows are never deleted: a standard that stops applying gets an end date, so past results
    still say which limit they were measured against."""
    form = StandardForm
    list_display = ('parameter_name', 'water_class_text', 'limit_text', 'compare_statistic', 'averaging_period', 'citation',
                    'effective_from', 'effective_to')
    list_display_links = ('parameter_name',)
    list_filter = ('parameter', 'water_class', 'comparator')
    list_select_related = ('parameter__canonical_unit', 'water_class')
    search_fields = ('parameter__name', 'parameter__code', 'citation')
    ordering = ('parameter__name', 'water_class__code', 'effective_from')

    def refusal_message(self, request, error):
        if sqlstate(error) == '23P01':  # StandardForm found no overlap, so it was saved after that check
            return ('These dates overlap another standard that was just saved. Nothing was saved. Check the list, then '
                    'change the dates here.')
        return super().refusal_message(request, error)

    @admin.display(description='Parameter', ordering='parameter__name')
    def parameter_name(self, obj):
        return obj.parameter.name

    @admin.display(description='Class', ordering='water_class__code')
    def water_class_text(self, obj):
        return obj.water_class.code if obj.water_class_id else 'All classes'

    @admin.display(description='Limit')
    def limit_text(self, obj):
        word = {'max': 'Max', 'min': 'Min'}[obj.comparator]
        return f'{word} {obj.limit_value.normalize():f} {obj.parameter.canonical_unit.symbol}'


# One module per area (docs/session-11-plan.md); each registers its own models.
from . import admin_users  # noqa: E402, F401
from . import admin_sites  # noqa: E402,F401  S-07, S-08
from . import admin_observations  # noqa: E402, F401  S-02 to S-06
