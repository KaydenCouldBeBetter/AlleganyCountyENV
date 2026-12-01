"""S-12 Users (US-19): who may use the site, as what, and where. Plan: docs/session-11-staff-users.md.

This replaces Django's UserAdmin and deliberately does not build on it: no password form, permission picker, add or
delete. Django's GroupAdmin goes too, because the three groups are fixed. auth_user and core_account are outside
row-level security, so for them this class's role check is the only check on who is asking.
"""
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models import Exists, OuterRef, Q
from django.utils.html import format_html

from .admin_text import eastern_minute
from .models import AccountToken
from .staff_access import RoleModelAdmin

User = get_user_model()
ROLES = ('Admin', 'Steward', 'Analyst')  # the groups, highest first, as app_role() ranks them

ACTIVE, WAITING, INACTIVE = 'active', 'waiting', 'inactive'
STATUS = {ACTIVE: ('Active', 'validated'), WAITING: ('Waiting for email confirmation', 'provisional'),
          INACTIVE: ('Inactive', 'neutral')}
# An unconfirmed account still holding its link (accounts.registration._waiting).
IS_WAITING = Q(is_active=False, account__email_verified_at__isnull=True, has_link=True)


def role_of(user):
    """The role app_role() would give this user if they were active, from prefetched groups: 'Admin', 'Steward',
    'Analyst' or None."""
    names = {g.name for g in user.groups.all()}
    return next((role for role in ROLES if role in names), None)


def status_of(user):
    """From the has_link annotation (UserAdmin.get_queryset)."""
    if user.is_active:
        return ACTIVE
    account = getattr(user, 'account', None)
    return WAITING if account and account.email_verified_at is None and user.has_link else INACTIVE


class RoleFilter(admin.SimpleListFilter):
    title = 'role'
    parameter_name = 'role'

    def lookups(self, request, model_admin):
        return [(role.lower(), role) for role in reversed(ROLES)]

    def queryset(self, request, queryset):
        """By highest role, as the column shows it."""
        ranked = [role.lower() for role in ROLES]
        if self.value() not in ranked:
            return queryset
        held = User.groups.through.objects.filter(user_id=OuterRef('pk'))
        rank = ranked.index(self.value())
        return queryset.filter(Exists(held.filter(group__name=ROLES[rank])),
                               ~Exists(held.filter(group__name__in=ROLES[:rank])))


class StatusFilter(admin.SimpleListFilter):
    title = 'status'
    parameter_name = 'status'

    def lookups(self, request, model_admin):
        return [(code, label) for code, (label, _) in STATUS.items()]

    def queryset(self, request, queryset):
        if self.value() == ACTIVE:
            return queryset.filter(is_active=True)
        if self.value() == WAITING:
            return queryset.filter(IS_WAITING)
        if self.value() == INACTIVE:
            return queryset.filter(is_active=False).exclude(pk__in=queryset.filter(IS_WAITING).values('pk'))
        return queryset


admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(RoleModelAdmin):
    list_display = ('email_text', 'full_name', 'role_text', 'localities_text', 'status_badge', 'last_sign_in')
    list_display_links = ('email_text',)
    list_filter = (RoleFilter, StatusFilter)
    search_fields = ('email', 'account__full_name')
    list_per_page = 50
    show_full_result_count = False
    actions = None
    fields = readonly_fields = ('email_text', 'full_name', 'organization', 'role_text', 'localities_text',
                                'status_badge', 'last_sign_in')

    view_roles = ('admin',)

    def lookup_allowed(self, lookup, value, request=None):
        """Only the two filters above, which aren't fields. Filtering by a field in the URL would give away password
        hashes a character at a time (?password__startswith=...)."""
        return lookup in (RoleFilter.parameter_name, StatusFilter.parameter_name)

    def get_queryset(self, request):
        link = AccountToken.objects.filter(user=OuterRef('pk'), purpose=AccountToken.VERIFY)
        return (super().get_queryset(request).select_related('account').annotate(has_link=Exists(link))
                .prefetch_related('groups', 'steward_assignments__locality').order_by('email', 'pk'))

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {'title': 'Users', **(extra_context or {})})

    @admin.display(description='Email', ordering='email')
    def email_text(self, obj):
        return obj.email or obj.username

    @admin.display(description='Name', ordering='account__full_name')
    def full_name(self, obj):
        account = getattr(obj, 'account', None)
        return account.full_name if account else '—'

    @admin.display(description='Organization')
    def organization(self, obj):
        account = getattr(obj, 'account', None)
        return (account.organization if account else '') or '—'

    @admin.display(description='Role')
    def role_text(self, obj):
        return role_of(obj) or 'No role'

    @admin.display(description='Assigned localities')
    def localities_text(self, obj):
        names = ', '.join(sorted(a.locality.name for a in obj.steward_assignments.all()))
        role = role_of(obj)
        if role == 'Admin':
            return f'— (all; {names} have no effect)' if names else '— (all)'
        if role != 'Steward' and names:
            return f'{names} (no effect)'  # kept from when they were a Steward (U3)
        return names or '—'

    @admin.display(description='Status')
    def status_badge(self, obj):
        label, badge = STATUS[status_of(obj)]
        return format_html('<span class="ae-badge ae-badge--{}">{}</span>', badge, label)

    @admin.display(description='Last sign-in (ET)', ordering='last_login')
    def last_sign_in(self, obj):
        return eastern_minute(obj.last_login)
