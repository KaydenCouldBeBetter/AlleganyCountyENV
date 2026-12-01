"""S-12 Users (US-19): who may use the site, as what, and where. Plan: docs/session-11-staff-users.md.

This replaces Django's UserAdmin and deliberately does not build on it: no password form, permission picker, add or
delete. Django's GroupAdmin goes too, because the three groups are fixed. auth_user and core_account are outside
row-level security, so for them this class's role check is the only check on who is asking.
"""
from django import forms
from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.db.models import Exists, OuterRef, Q
from django.forms.models import BaseInlineFormSet
from django.http import Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts import twostep
from accounts.registration import lock_user

from .admin_text import eastern_minute
from .models import AccountToken, StewardAssignment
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


def unconfirmed(user):
    """Never confirmed its email. Whoever registered the address last chose the password (docs/security.md, section 5),
    which is only acceptable while the account is an inactive Analyst, so nothing here may switch it on or promote it."""
    account = getattr(user, 'account', None)
    return not user.is_active and account is not None and account.email_verified_at is None


def switch_off_links(user):
    """Deactivating ends the account's emailed links. Without this, an unconfirmed account's link, or registering
    again, would switch it back on (review 8)."""
    AccountToken.objects.filter(user=user).delete()


def opened_state(user):
    """What the form shows and can change, as one string: a save is refused when it no longer matches."""
    towns = ','.join(str(pk) for pk in sorted(a.locality_id for a in user.steward_assignments.all()))
    return f'{",".join(sorted(g.name for g in user.groups.all()))}|{int(user.is_active)}|{towns}'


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


ROLE_CHOICES = [
    ('Analyst', 'Analyst — analysis tools and provisional data'),
    ('Steward', 'Steward — imports, entry and review in assigned localities'),
    ('Admin', 'Admin — everything, every locality; two-step sign-in required'),
]
ROLE_HELP = 'Promoting to Steward gives access to the staff site.'
OWN_ACCOUNT = 'This is your own account. Another Admin has to change its role, status or localities.'
UNCONFIRMED = ('This person has not confirmed their email, so this account can’t be switched on, promoted or given '
               'localities. To stop it being confirmed, choose “Deactivate selected users” in the users list.')
STALE = ('Someone else changed this account while you had it open. Nothing was saved. Open the account again to see it '
         'as it is now.')


class UserForm(forms.ModelForm):
    # No help_text: for radio buttons Django points aria-describedby at an id it never adds. ROLE_HELP says it instead.
    role = forms.ChoiceField(label='Role', choices=ROLE_CHOICES, widget=forms.RadioSelect)
    opened = forms.CharField(widget=forms.HiddenInput, required=False)

    class Meta:
        model = User
        fields = ['is_active']
        labels = {'is_active': 'Can sign in'}
        help_texts = {'is_active': 'Untick to deactivate. Accounts are never deleted, so the audit log stays complete.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.state = opened_state(self.instance)  # now: the row was locked before it was read (UserAdmin.get_object)
        self.initial.update(role=role_of(self.instance), opened=self.state)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('opened') != self.state:
            raise ValidationError(STALE, code='stale')
        return cleaned


class AssignmentFormSet(BaseInlineFormSet):
    def add_fields(self, form, index):
        """Django's delete box has only its column heading, so a screen reader can't tell which town it removes."""
        super().add_fields(form, index)
        if 'DELETE' in form.fields and form.instance.pk:
            form.fields['DELETE'].widget.attrs['aria-label'] = f'Remove {form.instance.locality.name}'

    def clean(self):
        super().clean()
        adding = any(form.has_changed() and not self._should_delete_form(form) for form in self.extra_forms)
        # The role is on the same page, in the main form, which has no prefix.
        if adding and self.data.get('role') != 'Steward':
            raise ValidationError('Only a Steward can be given localities. Choose the Steward role, or remove the new ones.')


class AssignmentInline(admin.TabularInline):
    """Rows are added or removed, never edited, so the audit log has one entry for each."""
    model = StewardAssignment
    formset = AssignmentFormSet
    verbose_name, verbose_name_plural = 'locality', 'assigned localities'
    fields = ('locality', 'details')
    readonly_fields = ('details',)
    autocomplete_fields = ('locality',)
    extra = 0

    def has_view_permission(self, request, obj=None):
        return self.admin_site._registry[User].has_view_permission(request, obj)

    def has_add_permission(self, request, obj=None):
        return self.admin_site._registry[User].has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self.admin_site._registry[User].has_change_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('locality').order_by('locality__name')

    @admin.display(description='Details')
    def details(self, obj):
        if not obj.locality_id:
            return '—'
        covers = ' · covers all its towns' if obj.locality.level == 'county' else ''
        return f'{obj.locality.get_level_display()} · FIPS {obj.locality.fips}{covers}'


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
    actions = ['deactivate']
    form = UserForm
    inlines = [AssignmentInline]
    readonly_fields = ('email_text', 'full_name', 'organization', 'two_step', 'role_text', 'status_badge', 'last_sign_in')

    view_roles = ('admin',)
    change_roles = ('admin',)

    def has_change_permission(self, request, obj=None):
        """Never your own account (U1), and nothing about one that never confirmed its email."""
        return (super().has_change_permission(request, obj)
                and (obj is None or (obj.pk != request.user.pk and not unconfirmed(obj))))

    def lookup_allowed(self, lookup, value, request=None):
        """Only the two filters above, which aren't fields. Filtering by a field in the URL would give away password
        hashes a character at a time (?password__startswith=...)."""
        return lookup in (RoleFilter.parameter_name, StatusFilter.parameter_name)

    def get_queryset(self, request):
        link = AccountToken.objects.filter(user=OuterRef('pk'), purpose=AccountToken.VERIFY)
        return (super().get_queryset(request).select_related('account').annotate(has_link=Exists(link))
                .prefetch_related('groups', 'steward_assignments__locality').order_by('email', 'pk'))

    def get_object(self, request, object_id, from_field=None):
        """For a save, lock the account before reading it: a password reset, a link being used or another Admin's save
        finishes first, and every check after this sees what it left."""
        found = super().get_object(request, object_id, from_field)
        if found is None or request.method != 'POST':
            return found
        lock_user(found.pk)
        return super().get_object(request, object_id, from_field)

    def get_fieldsets(self, request, obj=None):
        # A fieldset's description is not escaped: fixed text only, never a name.
        person = ('Person', {'fields': ('email_text', 'full_name', 'organization', 'two_step', 'status_badge', 'last_sign_in')})
        if self.has_change_permission(request, obj):
            return [person, ('Role and access', {'fields': ('role', 'is_active', 'opened'), 'description': ROLE_HELP})]
        return [person, ('Role and access', {
            'fields': ('role_text',),
            'description': OWN_ACCOUNT if obj and obj.pk == request.user.pk else UNCONFIRMED})]

    def save_model(self, request, obj, form, change):
        """Only what the form changes. Writing the whole row would put back the password and email as they were when
        the page loaded it."""
        if 'is_active' in form.changed_data:
            obj.save(update_fields=['is_active'])
            if not obj.is_active:
                switch_off_links(obj)
        if 'role' in form.changed_data:
            obj.groups.set([Group.objects.get(name=form.cleaned_data['role'])])

    def save_related(self, request, form, formsets, change):
        kept = {a.pk for a in form.instance.steward_assignments.all()}
        super().save_related(request, form, formsets, change)
        if form.cleaned_data['role'] != 'Steward':
            return
        now = list(StewardAssignment.objects.filter(user=form.instance).select_related('locality').order_by('locality__name'))
        regained = [a.locality for a in now if a.pk in kept]
        if not now:
            messages.warning(request, 'This Steward has no assigned localities, so they can’t change any data yet.')
        elif 'role' in form.changed_data and regained:
            names = ', '.join(f'{x.name} (all its towns)' if x.level == 'county' else x.name for x in regained)
            messages.warning(request, f'They kept these localities from before, and have access to them again: {names}.')

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(request, {'title': 'Users', **(extra_context or {})})

    # --- deactivate ------------------------------------------------------------------------------------
    @admin.action(description='Deactivate selected users', permissions=['change'])
    def deactivate(self, request, queryset):
        """All of them or none. This is also how an unconfirmed account is kept from being confirmed (review 8)."""
        people = list(queryset.order_by('pk'))
        if any(person.pk == request.user.pk for person in people):
            messages.error(request, 'You can’t deactivate your own account. Nobody was deactivated.')
            return None
        if request.POST.get('confirmed') != 'yes':
            for person in people:
                person.never_confirmed = unconfirmed(person)
            return TemplateResponse(request, 'admin/auth/user/deactivate.html', {
                **self.admin_site.each_context(request), 'title': 'Deactivate these users?', 'opts': self.opts,
                'people': people, 'checkbox_name': admin.helpers.ACTION_CHECKBOX_NAME})
        changed = 0
        try:
            with transaction.atomic():
                for person in people:  # in id order, so two Admins doing this at once can't deadlock
                    user = lock_user(person.pk)
                    had_link = AccountToken.objects.filter(user=user, purpose=AccountToken.VERIFY).exists()
                    if user.is_active:
                        user.is_active = False
                        user.save(update_fields=['is_active'])
                        changed += 1
                    elif unconfirmed(user) and had_link:
                        changed += 1
                    switch_off_links(user)
        except DatabaseError as error:
            refused = self.refusal_message(request, error)
            if not refused:
                raise
            messages.error(request, refused)
            return None
        messages.success(request, f'Deactivated {changed} user{"" if changed == 1 else "s"}.')
        return None

    # --- two-step reset (A-4, U2) ----------------------------------------------------------------------
    def get_urls(self):
        return [path('<int:user_id>/reset-two-step/', self.admin_site.admin_view(self.reset_two_step),
                     name='auth_user_reset_two_step')] + super().get_urls()

    def change_view(self, request, object_id, form_url='', extra_context=None):
        person = self.get_object(request, object_id) if request.method == 'GET' else None
        can_reset = bool(person) and self.has_change_permission(request, person) and twostep.has_devices(person)
        return super().change_view(request, object_id, form_url, {**(extra_context or {}), 'can_reset_two_step': can_reset})

    def reset_two_step(self, request, user_id):
        person = self.get_object(request, str(user_id))  # locked for a POST
        if not self.has_change_permission(request, person):
            raise PermissionDenied
        if person is None:
            raise Http404
        back = HttpResponseRedirect(reverse('admin:auth_user_change', args=[person.pk]))
        if not twostep.has_devices(person):
            messages.info(request, 'Two-step sign-in isn’t set up for this account. Nothing was changed.')
            return back
        if getattr(person, 'account', None) is None:
            # Nowhere to record it, and a reset must never go unrecorded. Accounts made by registering or create_admin
            # always have one.
            messages.error(request, 'This account has no profile to record the reset on. Use manage.py reset_2fa.')
            return back
        if request.method != 'POST':
            return TemplateResponse(request, 'admin/auth/user/reset_two_step.html', {
                **self.admin_site.each_context(request), 'title': 'Reset two-step sign-in?', 'opts': self.opts,
                'person': person})
        twostep.remove_devices(person)
        messages.success(request, 'Two-step sign-in was reset. If they are an Admin, they set it up again at their next '
                                  'sign-in.')
        return back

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

    @admin.display(description='Two-step sign-in')
    def two_step(self, obj):
        """Whether it is set up, never the key or the codes."""
        on = TOTPDevice.objects.filter(user=obj, confirmed=True).exists()
        account = getattr(obj, 'account', None)
        reset = f' · last reset {eastern_minute(account.two_step_reset_at)} ET' if account and account.two_step_reset_at else ''
        return ('On' if on else 'Not set up (only required for Admins)') + reset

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
