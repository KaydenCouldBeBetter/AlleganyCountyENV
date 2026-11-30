"""One-time email links (G-04, G-05; the email change in step 10 uses the same rows).

The link carries a random token (32 bytes, URL-safe, 43 characters); the database keeps only its SHA-256 in
core_accounttoken, so a copy of the database or a backup holds no working link. There is one row per user and purpose:
issuing a new link overwrites it, so every older link for that user stops working ("only the newest one works"), and
its sent_at restarts both clocks below.
"""
import hashlib
import math
import re
import secrets
from datetime import timedelta

from django.utils import timezone

from core.models import AccountToken

VALID_FOR = timedelta(hours=24)       # how long a link works (G-05; the emails say valid_hours)
VALID_HOURS = int(VALID_FOR.total_seconds() // 3600)
RESEND_AFTER = timedelta(seconds=60)  # the wait between two emails to one address (G-04)

_TOKEN_BYTES = 32
_TOKEN_SHAPE = re.compile(r'[A-Za-z0-9_-]{43}')  # what secrets.token_urlsafe(32) produces


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(user, purpose, *, new_email='', now=None):
    """Make a new link for this user and purpose, replacing any older one, and return the token for the email."""
    token = secrets.token_urlsafe(_TOKEN_BYTES)
    AccountToken.objects.update_or_create(
        user=user, purpose=purpose,
        defaults={'token_hash': hash_token(token), 'new_email': new_email, 'sent_at': now or timezone.now()})
    return token


def find(token, purpose):
    """The row a link's token belongs to, with its user, or None: the wrong shape, never issued, already used, or
    replaced by a newer link. Expiry is checked separately (expired()), so the page can name the address."""
    if not isinstance(token, str) or not _TOKEN_SHAPE.fullmatch(token):
        return None
    return (AccountToken.objects.select_related('user')
            .filter(token_hash=hash_token(token), purpose=purpose).first())


def expired(row, now=None):
    return (now or timezone.now()) - row.sent_at >= VALID_FOR


def cooldown_left(sent_at, now=None):
    """Whole seconds before another email may go to the same address, 0 when it may go now. Rounded up, so the page
    never says "0 seconds" while the send is still refused."""
    if sent_at is None:
        return 0
    left = (RESEND_AFTER - ((now or timezone.now()) - sent_at)).total_seconds()
    return max(0, math.ceil(left))
