"""A per-network cap on the emails visitors can ask for (review finding 9).

Register, "Send the link again" and password reset each send an email to an address the visitor types. Each address
already gets at most one of each kind a minute (accounts.emails.once_a_minute), but nothing stopped one visitor from
asking for mail to thousands of addresses: using up the mail provider's quota, getting the sending domain blocklisted,
or filling auth_user with inactive accounts. These three pages share one budget per IP address, ACCOUNTS_EMAILS_PER_IP_
PER_HOUR, counted from the first request in the hour.

The cap is per network, not per address, so hitting it says nothing about which emails have accounts.

The four production Gunicorn workers share the fixed-window counter in PostgreSQL.
Development uses the process-local cache.
Behind Caddy, RealClientAddressMiddleware puts the visitor's address in REMOTE_ADDR.
"""
from hashlib import sha256

from django.conf import settings
from django.core.cache import cache

WINDOW_SECONDS = 60 * 60
TOO_MANY = 'Too many requests from your network in the last hour. Try again later.'


def network_allows_email(request):
    """Count one email request from this network and say whether it is within the hour's budget."""
    address = request.META.get('REMOTE_ADDR', '')
    key = 'accounts.network_emails:' + sha256(address.encode()).hexdigest()
    if hasattr(cache, 'increment_window'):
        return cache.increment_window(key, WINDOW_SECONDS) <= settings.ACCOUNTS_EMAILS_PER_IP_PER_HOUR
    cache.add(key, 0, timeout=WINDOW_SECONDS)
    try:
        count = cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, timeout=WINDOW_SECONDS)
        count = 1
    return count <= settings.ACCOUNTS_EMAILS_PER_IP_PER_HOUR
