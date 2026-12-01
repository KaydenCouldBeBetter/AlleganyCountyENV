"""Two-step sign-in for Admins (G-07; A-4, NFR S10; docs/session-8-overnight-plan.md, step 9).

The rule: the database sees an Admin identity only after both steps. DatabaseIdentityMiddleware sends app.user_id for
any signed-in session, so after an Admin's password this module does NOT call login(). It keeps a *pending* record in
the session instead, and login() runs only once a code from the Admin's authenticator app (or an unused recovery
code) is right. Until then the visitor is Public to the database.

django-otp supplies the device models (a TOTP authenticator, and a "static" device holding single-use recovery codes)
and their throttling (1, 2, 4, 8... seconds after each wrong code, stored on the device). Its own middleware and login
views are not used: they sign in after the password.
"""
import time
from base64 import b32encode

import segno
from django.contrib.auth import get_user_model, login
from django.db import connection, transaction
from django.utils import timezone
from django_otp.models import Device
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from core.models import Account

PENDING = 'accounts.twostep.pending'         # {user_id, backend, auth_hash, started, next, wrong}
SETUP_DEVICE = 'accounts.twostep.setup'      # the unconfirmed TOTP device this pending is setting up
PASSED = 'accounts.twostep.device'           # after both steps: the persistent id of the device that passed
NEW_CODES = 'accounts.twostep.new_codes'     # recovery codes to show once, with where to go next

PENDING_SECONDS = 10 * 60   # the second step must follow the password within 10 minutes
MAX_WRONG = 5               # wrong codes per pending before the password must be typed again
RECOVERY_CODES = 10

User = get_user_model()


def is_admin(user):
    """Whether this active user is an Admin, asked while the visitor is still Public (app_user_is_admin, 0028)."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT app_user_is_admin(%s)', [user.pk])
        return cursor.fetchone()[0]


def confirmed_totp(user):
    return TOTPDevice.objects.filter(user=user, confirmed=True).first()


# --- the pending record ----------------------------------------------------------------------------------------------

def begin(request, user, next_url):
    """The password was right and this is an Admin: remember them without signing in."""
    request.session.cycle_key()  # a new session key now, so a key planted before the password is worthless
    request.session.pop(SETUP_DEVICE, None)
    request.session[PENDING] = {
        'user_id': user.pk, 'backend': user.backend, 'auth_hash': user.get_session_auth_hash(),
        'started': time.time(), 'next': next_url, 'wrong': 0,
    }


def pending_user(request):
    """The user waiting for their second step, or None: no pending record, older than 10 minutes, deactivated, no
    longer an Admin, or their password changed since. An unusable record is removed."""
    pending = request.session.get(PENDING)
    if not pending:
        return None
    user = User.objects.filter(pk=pending['user_id'], is_active=True).first()
    if (user is None or time.time() - pending['started'] > PENDING_SECONDS
            or user.get_session_auth_hash() != pending['auth_hash'] or not is_admin(user)):
        end(request)
        return None
    user.backend = pending['backend']
    return user


def count_wrong(request):
    """Record a wrong code. Returns True when that was the last one allowed (the pending record is then gone)."""
    pending = request.session[PENDING]
    pending['wrong'] += 1
    request.session.modified = True
    if pending['wrong'] >= MAX_WRONG:
        end(request)
        return True
    return False


def end(request):
    request.session.pop(PENDING, None)
    request.session.pop(SETUP_DEVICE, None)


def complete(request, user, device):
    """Both steps passed: sign in, then record which device passed (AdminSecondStepMiddleware checks it on every
    request). Returns where to go next."""
    next_url = request.session[PENDING]['next']
    end(request)
    login(request, user, backend=user.backend)
    request.session[PASSED] = device.persistent_id
    return next_url


def passed(request):
    """Whether this signed-in session passed the second step with a device that still exists and is confirmed."""
    persistent_id = request.session.get(PASSED)
    if not persistent_id:
        return False
    device = Device.from_persistent_id(persistent_id)
    return device is not None and device.confirmed and device.user_id == request.user.pk


# --- setup -------------------------------------------------------------------------------------------------------------

def setup_device(request, user):
    """The unconfirmed authenticator this pending is setting up: the same one on a reload (the QR code already shown
    keeps working), otherwise a new one, after removing any left from an abandoned setup."""
    device_id = request.session.get(SETUP_DEVICE)
    device = TOTPDevice.objects.filter(pk=device_id, user=user, confirmed=False).first() if device_id else None
    if device is None:
        TOTPDevice.objects.filter(user=user, confirmed=False).delete()
        device = TOTPDevice.objects.create(user=user, name='Authenticator app', confirmed=False)
        request.session[SETUP_DEVICE] = device.pk
    return device


def qr_svg(device):
    """The provisioning QR code as inline SVG, drawn by segno from our own otpauth:// URI (never from typed text: the
    template marks this one value safe). accounts.css sets its size: omitsize gives it a viewBox, so the browser scales
    it; with a width and height alone it would be cropped and could not be scanned. A white border 4 modules wide is
    part of the QR standard."""
    return segno.make(device.config_url, error='m').svg_inline(scale=4, border=4, omitsize=True,
                                                               dark='#1b1b1b', light='#ffffff')


def secret_key(device):
    """The key in base32, in groups of four, for typing into an app that can't scan."""
    key = b32encode(device.bin_key).decode()
    return ' '.join(key[i:i + 4] for i in range(0, len(key), 4))


@transaction.atomic
def confirm_setup(user, device):
    """The first right code: confirm the authenticator and replace any recovery codes with 10 new ones. Returns the
    codes, which can't be read back later (they are shown once)."""
    device.confirmed = True
    device.save(update_fields=['confirmed'])
    TOTPDevice.objects.filter(user=user).exclude(pk=device.pk).delete()
    StaticDevice.objects.filter(user=user).delete()
    recovery = StaticDevice.objects.create(user=user, name='Recovery codes', confirmed=True)
    codes = [StaticToken.random_token() for _ in range(RECOVERY_CODES)]
    StaticToken.objects.bulk_create([StaticToken(device=recovery, token=code) for code in codes])
    return codes


# --- the code page -------------------------------------------------------------------------------------------------------

def recovery_device(user):
    return StaticDevice.objects.filter(user=user, confirmed=True).first()


def wait_seconds(device):
    """Seconds django-otp's throttle still asks for after earlier wrong codes, 0 when a try is allowed."""
    allowed, data = device.verify_is_allowed()
    if allowed or not data or 'locked_until' not in data:
        return 0
    return max(1, int((data['locked_until'] - timezone.now()).total_seconds() + 0.999))


def clean_recovery_code(code):
    """Recovery codes are 8 lower-case base32 characters; accept them in any case and with spaces or dashes."""
    return ''.join(code.split()).replace('-', '').lower()


def has_devices(user):
    return TOTPDevice.objects.filter(user=user).exists() or StaticDevice.objects.filter(user=user).exists()


def remove_devices(user, using=None):
    """The authenticator and the recovery codes go; an Admin's next sign-in sets up again (reset_2fa and S-12). Returns
    False when there were none.

    The date goes on the account row because that table is audited and django-otp's are not (0031): the audit log then
    shows who reset it and when, and holds no secret."""
    apps, _ = TOTPDevice.objects.using(using).filter(user=user).delete()
    codes, _ = StaticDevice.objects.using(using).filter(user=user).delete()
    if not apps and not codes:
        return False
    Account.objects.using(using).filter(user=user).update(two_step_reset_at=timezone.now())
    return True
