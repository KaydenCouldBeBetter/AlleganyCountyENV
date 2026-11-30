import time
from urllib.parse import urlencode

from django.contrib.auth import REDIRECT_FIELD_NAME, logout
from django.shortcuts import redirect
from django.urls import reverse

from . import twostep
from .staff import STAFF_ROLES, database_role

IDLE_LIMIT_SECONDS = 30 * 60           # NFR S3 / A-6: staff are signed out after 30 minutes without a request
LAST_SEEN = 'accounts.last_seen'       # Unix time of the last request, in staff sessions only
EXPIRED_EMAIL = 'accounts.expired_email'  # put in the new, signed-out session so G-09 can fill in the email box


class StaffIdleTimeoutMiddleware:
    """Sign out a Steward or Admin whose previous request was more than 30 minutes ago (A-6), and send them to G-09:
    /accounts/login/?expired=1&next=<the page they asked for>. Analysts keep Django's 2-week session.

    Must follow core.middleware.DatabaseIdentityMiddleware: the role comes from app_role(), which needs app.user_id.
    That one query is all that runs under the old identity; an expired request gets only the redirect. A request that
    isn't a GET gets no next (repeating a POST target after sign-in would be a surprise)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and database_role(request) in STAFF_ROLES:
            now = time.time()
            last_seen = request.session.get(LAST_SEEN)
            if last_seen is not None and now - last_seen > IDLE_LIMIT_SECONDS:
                email = request.user.email
                logout(request)  # a new, empty session; the old one is deleted
                request.session[EXPIRED_EMAIL] = email
                query = {'expired': '1'}
                if request.method == 'GET':
                    query[REDIRECT_FIELD_NAME] = request.get_full_path()
                return redirect(f"{reverse('accounts:login')}?{urlencode(query)}")
            request.session[LAST_SEEN] = now
        return self.get_response(request)


class AdminSecondStepMiddleware:
    """Sign out an Admin session that didn't pass the second step with a device that still exists (A-4): a session
    from before two-step sign-in existed, someone made an Admin while signed in, or an authenticator removed by
    reset_2fa. accounts.twostep makes sure a normal Admin sign-in never gets here.

    Must follow core.middleware.DatabaseIdentityMiddleware (the role comes from app_role()). The role check is the
    only query under the Admin identity; a session that fails gets only the redirect to sign in again."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and database_role(request) == 'admin' and not twostep.passed(request):
            logout(request)
            query = {REDIRECT_FIELD_NAME: request.get_full_path()} if request.method == 'GET' else {}
            return redirect(f"{reverse('accounts:login')}{'?' + urlencode(query) if query else ''}")
        return self.get_response(request)
