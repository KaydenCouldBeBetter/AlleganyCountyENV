from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from .audit_display import AUDITED_TABLES, diff_table_html, side_html
from .models import AuditLog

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

    def lookups(self, request, model_admin):
        return [('today', 'Today'), ('week', 'Past 7 days')]

    def queryset(self, request, queryset):
        today = datetime.combine(timezone.now().astimezone(DISPLAY_TZ).date(), time.min, tzinfo=DISPLAY_TZ)
        if self.value() == 'today':
            return queryset.filter(occurred_at__gte=today)
        if self.value() == 'week':
            return queryset.filter(occurred_at__gte=today - timedelta(days=6))
        return queryset


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read-only view of audit.audit_log (S-16, US-22). Admins only; the database enforces the same (RLS, no write grants)."""
    list_display = ('when', 'who', 'action_code', 'table_code', 'row_code', 'before', 'after')
    list_display_links = ('when',)
    list_filter = (UserFilter, ActionFilter, TableFilter, DateFilter)
    search_fields = ('=row_pk',)
    list_per_page = 50
    show_full_result_count = False
    actions = None
    fields = readonly_fields = ('when', 'who', 'db_role', 'action_code', 'table_code', 'row_code', 'changes')

    # --- access: role comes from groups, the same source as app_role() in the database -----------------
    def has_view_permission(self, request, obj=None):
        user = request.user
        return user.is_active and user.groups.filter(name='Admin').exists()

    has_module_permission = has_view_permission

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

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
