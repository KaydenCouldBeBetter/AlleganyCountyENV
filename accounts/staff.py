"""Who may use the staff site, /staff/ (A-5; review finding 1 in docs/session-8-review-findings.md).

Django's admin admits `is_active and is_staff`. Here `is_staff` is never used: groups decide roles and sit under
row-level security, `is_staff` doesn't (D42). The staff site asks the database instead, with app_role(), the same
function every policy uses, so the site and the data can never disagree about who is staff.

- Signed out: sent to the one sign-in page, /accounts/login/?next=...
- Signed in without a staff role (an Analyst): 403, not the admin's login form.
- Steward or Admin: in. (Admins also need two-step sign-in once step 9 lands; until then a password is enough.)
- /staff/login/ never signs anyone in, for GET or POST. Django's own admin login calls login() after a password
  alone; with it gone there is exactly one way in, through accounts:login (and, for Admins, step 9's second step).

What each role may do inside the admin (Django model permissions per group) comes with the staff screens.
"""
from functools import update_wrapper
from urllib.parse import urlencode

from django.contrib.admin import AdminSite
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

STAFF_ROLES = ('steward', 'admin')


def database_role(request):
    """app_role() for this request: 'admin', 'steward', 'analyst' or 'public'. The identity middleware has already
    told the database who is asking (app.user_id), so this is the role row-level security applies. Asked once per
    request."""
    if not request.user.is_authenticated:
        return 'public'
    if not hasattr(request, '_database_role'):
        with connection.cursor() as cursor:
            cursor.execute('SELECT app_role()')
            request._database_role = cursor.fetchone()[0]
    return request._database_role


def is_staff_member(request):
    return request.user.is_active and database_role(request) in STAFF_ROLES


class StaffSite(AdminSite):
    site_header = 'Allegany Env — Staff'
    site_title = 'Allegany Env — Staff'
    index_title = 'Staff'

    def has_permission(self, request):
        return is_staff_member(request)

    def admin_view(self, view, cacheable=False):
        """Django's wrapper sends anyone without permission to the admin login page. Someone signed in already has
        signed in; for them the answer is 403."""
        inner = super().admin_view(view, cacheable)

        def staff_view(request, *args, **kwargs):
            if request.user.is_authenticated and not self.has_permission(request):
                raise PermissionDenied
            return inner(request, *args, **kwargs)

        return update_wrapper(staff_view, inner)

    def login(self, request, extra_context=None):
        """Not a sign-in page (review finding 1): every request, POST included, is sent on without reading any
        password. A signed-out visitor goes to accounts:login with a safe next; a signed-in one to the staff index
        (or a 403 without a staff role)."""
        if request.user.is_authenticated:
            if not self.has_permission(request):
                raise PermissionDenied
            return redirect('admin:index')
        target = request.GET.get(REDIRECT_FIELD_NAME, '')
        if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
            target = reverse('admin:index')
        return redirect(f"{reverse('accounts:login')}?{urlencode({REDIRECT_FIELD_NAME: target})}")
