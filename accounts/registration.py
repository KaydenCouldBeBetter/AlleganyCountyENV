"""Registering and confirming an email (G-03 to G-05; A-1, US-05). The views call these; they run as envdb_web inside
the request's transaction, signed out, so the database treats the visitor as Public throughout.

What the visitor sees never depends on whether the email already had an account. Behind the same page:

- New email: an inactive user (A-1), its account row, an Analyst membership, and a verification link.
- An account still waiting for its link: the new name, organization and password replace the old ones and a new link
  replaces the old one, so whoever registers last decides the password the link switches on. Within 60 seconds of the
  last link nothing changes (otherwise a second registration could swap the password under a link already sent).
- A confirmed (or deactivated) account: nothing changes; the address gets the "already registered" email, at most once
  a minute.

Every branch hashes the typed password, even when it is thrown away, so the time taken doesn't tell them apart either.
"""
from hashlib import sha256

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from core.models import Account, AccountToken

from . import emails, tokens

User = get_user_model()


def _lock(email):
    """One registration or resend per address at a time (two at once would both find no account and the second
    would hit the unique email index). Released when the transaction ends."""
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', [f'accounts.register:{email}'])


def _find(email):
    """The user with this email and its account row (None when it has none, as for fixtures made outside here)."""
    user = User.objects.filter(email__iexact=email).first()
    account = Account.objects.filter(user=user).first() if user else None
    return user, account


def _waiting(user, account):
    """True while an account has never been confirmed: no verified time and not switched on by anyone."""
    return account is not None and account.email_verified_at is None and not user.is_active


def _last_link(user):
    return AccountToken.objects.filter(user=user, purpose=AccountToken.VERIFY).values_list('sent_at', flat=True).first()


def _send_link(request, user, full_name, now):
    token = tokens.issue(user, AccountToken.VERIFY, now=now)
    emails.send_after_commit('verify', user.email, {
        'verify_url': request.build_absolute_uri(reverse('accounts:verify', args=[token])),
        'full_name': full_name,
        'valid_hours': tokens.VALID_HOURS,
    })


def _tell_already_registered(request, email):
    # cache.add only succeeds when the key is absent, so at most one of these per address per RESEND_AFTER. The key
    # holds a hash, not the address. The default cache lives in the server process (one process in development);
    # Phase 7 with several workers needs a shared cache for the limit to hold across them.
    key = 'accounts.already_registered:' + sha256(email.encode()).hexdigest()
    if cache.add(key, 1, timeout=int(tokens.RESEND_AFTER.total_seconds())):
        emails.send_after_commit('already_registered', email, {
            'login_url': request.build_absolute_uri(reverse('accounts:login')),
            # Step 7 (password reset) replaces this with the reset request page, accounts:password_reset.
            'reset_request_url': request.build_absolute_uri(reverse('accounts:login')),
        })


def register(request, *, full_name, email, organization, password, now=None):
    now = now or timezone.now()
    hashed = make_password(password)  # every branch pays for the hash (see the module docstring)
    _lock(email)
    user, account = _find(email)
    if user is None:
        user = User.objects.create(username=email, email=email, password=hashed, is_active=False)
        Account.objects.create(user=user, full_name=full_name, organization=organization)
        # A Public visitor may add exactly this membership (join_analyst_or_admin); any other group is refused by
        # the database with 42501, whatever the form or this code does.
        user.groups.add(Group.objects.get(name='Analyst'))
        _send_link(request, user, full_name, now)
    elif _waiting(user, account):
        if tokens.cooldown_left(_last_link(user), now) == 0:
            user.password = hashed
            user.save(update_fields=['password'])
            account.full_name, account.organization = full_name, organization
            account.save(update_fields=['full_name', 'organization'])
            _send_link(request, user, full_name, now)
    else:
        _tell_already_registered(request, email)


def resend(request, email, now=None):
    """G-04 "Send the link again" / G-05 "Send a new link". No account: nothing is sent. The page is the same."""
    now = now or timezone.now()
    _lock(email)
    user, account = _find(email)
    if user is None:
        return
    if _waiting(user, account):
        if tokens.cooldown_left(_last_link(user), now) == 0:
            _send_link(request, user, account.full_name, now)
    else:
        _tell_already_registered(request, email)


def confirm(token, now=None):
    """Use a verification link. Returns (state, email): 'confirmed' switches the account on and uses up the link;
    'expired' keeps it so the page can offer a new one to that address; 'invalid' names no address."""
    now = now or timezone.now()
    row = tokens.find(token, AccountToken.VERIFY)
    if row is None:
        return 'invalid', None
    if tokens.expired(row, now):
        return 'expired', row.user.email
    user = row.user
    user.is_active = True
    user.save(update_fields=['is_active'])
    Account.objects.filter(user=user, email_verified_at__isnull=True).update(email_verified_at=now)
    row.delete()
    return 'confirmed', user.email
