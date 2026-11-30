"""Sign-in lockout (NFR S4, A-3): django-axes, configured in config/settings.py (AXES_*), plus what axes calls back
into: how an attempt is counted against an email, and the locked-out sign-in page (G-02, G02-locked.html).

How axes counts (axes/handlers/database.py, 9.0.0): one row per email, IP and browser, whose failure count lives on
until 15 minutes pass with no new failure on it; an email is locked while its rows add up to 5 or more. So five
failures spread over an hour still lock, which is stricter than "5 in 15 minutes". Failures made while locked are
not recorded (AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False), so the lock lasts a fixed 15 minutes from the
last counted failure instead of growing while someone keeps guessing at a known address."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from axes.helpers import get_cool_off
from axes.models import AccessAttempt
from django.conf import settings
from django.db.models import Max
from django.shortcuts import render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import SignInForm

EASTERN = ZoneInfo('America/New_York')


def username(request, credentials):
    """AXES_USERNAME_CALLABLE: the email an attempt counts against, cleaned as the sign-in form cleans it (trimmed,
    lower case), so 'A@x.org' and 'a@x.org' share one count. None when there is no email: axes then records nothing."""
    value = (credentials or {}).get('username')
    if value is None and request is not None:
        value = request.POST.get('username')
    return (value or '').strip().lower() or None


def tries_left(request):
    """Failed sign-ins this email may still make before the lock, or None when axes counted nothing on this request
    (for example a form sent with an empty field, which never reaches authentication)."""
    failures = getattr(request, 'axes_failures_since_start', None)
    if failures is None:
        return None
    return max(settings.AXES_FAILURE_LIMIT - failures, 0)


def unlock_at(request, email):
    """When the lock on this email lifts, at the latest: its newest counted failure plus the cool-off, rounded up to
    the minute so the page never names a time that is too early. None if nothing is recorded."""
    newest = AccessAttempt.objects.filter(username=email).aggregate(at=Max('attempt_time'))['at']
    if newest is None:
        return None
    at = newest + get_cool_off(request)
    if at.second or at.microsecond:
        at = at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return at


def eastern(moment):
    """'1:52 PM', in New York time (the mockups say ET)."""
    return timezone.localtime(moment, EASTERN).strftime('%I:%M %p').lstrip('0')


def lockout_response(request, original_response, credentials):
    """AXES_LOCKOUT_CALLABLE: the sign-in page in its locked state, status 429, instead of axes's plain page. The same
    for every email, known or not (axes counts unknown emails too), so the page reveals nothing about accounts."""
    email = username(request, credentials)
    at = unlock_at(request, email) if email else None
    nxt = request.POST.get('next') or request.GET.get('next') or ''
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = ''
    return render(request, 'accounts/login.html', {
        'form': SignInForm(request, initial={'username': email or ''}),
        'locked_until': eastern(at) if at else None,
        'failure_limit': settings.AXES_FAILURE_LIMIT,
        'next': nxt,
    }, status=429)
