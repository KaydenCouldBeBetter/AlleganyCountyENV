"""My account (G-08): changing the email (A-7) and checking the current password (review findings 2 and 5).

An email change never happens on the spot. With the current password, a one-time link (core_accounttoken, purpose
email_change, 24 hours, a newer request replaces it) goes to the new address and a notice to the old one; only the
link changes the address. Because the email is also the username (create_admin, registration), the link changes
both, in one transaction, after checking again that no other account uses the address as either (review 2: Django
keeps usernames unique only case-sensitively).

A new password, from My account or a reset, cancels a waiting email change: the notice tells an owner who didn't ask
for it to reset their password, so that must stop the link. Saving a password locks the user's row until the request
ends, so checking a password and using a link take the same lock first and only then read the password or the link.
Neither can act on what it read before a password change that finished meanwhile.
"""
from django.contrib.auth import authenticate, get_user_model
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from core.models import Account, AccountToken

from . import emails, tokens
from .registration import _lock

User = get_user_model()


def lock_user(user_id):
    """Wait for any password change in progress for this user, and hold off the next one until the request ends."""
    return User.objects.select_for_update(no_key=True).get(pk=user_id)


def cancel_email_change(user):
    """Stop a waiting email-change link. Call it after saving a new password. True when a link still worked."""
    waiting = pending_email(user) is not None
    AccountToken.objects.filter(user=user, purpose=AccountToken.EMAIL_CHANGE).delete()
    return waiting


def password_is_right(request, user, password):
    """Check a current password through authenticate(), so django-axes counts a wrong one against this email exactly
    like a failed sign-in (review 5): someone holding a stolen session can't guess the password here without limit.
    When this failure, or earlier ones, lock the email, axes sets request.axes_locked_out."""
    lock_user(user.pk)  # before authenticate() reads the password, so an old one can't pass during a reset
    found = authenticate(request, username=user.username, password=password)
    return found is not None and found.pk == user.pk


def locked_out(request):
    return bool(getattr(request, 'axes_locked_out', False))


def mask(email):
    """r***@example.org: enough for the owner to recognise, not a copy of the address for whoever reads the old inbox."""
    local, _, domain = email.partition('@')
    return f'{local[:1]}***@{domain}'


def in_use_by_someone_else(user, email):
    return User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exclude(pk=user.pk).exists()


def pending_email(user):
    """The new address waiting for its link, or None (no request, or its link has expired)."""
    row = AccountToken.objects.filter(user=user, purpose=AccountToken.EMAIL_CHANGE).first()
    return row.new_email if row and not tokens.expired(row) else None


def request_email_change(request, user, new_email, now=None):
    """Send the link (to the new address) and the notice (to the old one). Returns False when an earlier request is
    less than a minute old, in which case nothing changes (its link stays the one that works).

    An address another account already uses gets no link, but everything the requester sees is the same: the pending
    banner, the notice to their old address. So this page can't be used to find out which emails have accounts; the
    link would fail anyway ("already in use")."""
    now = now or timezone.now()
    _lock(new_email)
    earlier = AccountToken.objects.filter(user=user, purpose=AccountToken.EMAIL_CHANGE).first()
    if earlier and tokens.cooldown_left(earlier.sent_at, now):
        return False
    token = tokens.issue(user, AccountToken.EMAIL_CHANGE, new_email=new_email, now=now)
    full_name = Account.objects.filter(user=user).values_list('full_name', flat=True).first() or ''
    common = {'full_name': full_name, 'valid_hours': tokens.VALID_HOURS}
    if not in_use_by_someone_else(user, new_email):
        emails.send_after_commit('email_change_confirm', new_email, {
            **common, 'confirm_url': request.build_absolute_uri(reverse('accounts:email_change', args=[token]))})
    emails.send_after_commit('email_change_notice', user.email, {
        **common, 'new_email_masked': mask(new_email),
        'reset_request_url': request.build_absolute_uri(reverse('accounts:password_reset'))})
    return True


def confirm_email_change(token, now=None):
    """Use an email-change link. Returns (state, new_email): 'changed', 'expired' (the link stays, so the page can
    name the address), 'taken' (another account got the address meanwhile; the link is used up) or 'invalid'."""
    row = tokens.find(token, AccountToken.EMAIL_CHANGE)
    if row is None:
        return 'invalid', None
    user = lock_user(row.user_id)
    row = tokens.find(token, AccountToken.EMAIL_CHANGE)  # again: a password change may have just cancelled it
    if row is None or not user.is_active:
        return 'invalid', None
    if tokens.expired(row, now):
        return 'expired', row.new_email
    new_email = row.new_email
    _lock(new_email)
    if in_use_by_someone_else(user, new_email):
        row.delete()
        return 'taken', new_email
    user.email = user.username = new_email
    user.save(update_fields=['email', 'username'])
    row.delete()
    return 'changed', new_email
