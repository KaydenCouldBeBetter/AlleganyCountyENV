"""Proxy and browser policy middleware."""
import ipaddress

from django.conf import settings


class RealClientAddressMiddleware:
    """Behind Caddy, REMOTE_ADDR is Caddy's own address, so every visitor would share one email limit
    (accounts/limits.py) and django-axes would record the proxy. Caddy works out the visitor's address and always
    replaces X-Real-IP with it, so with TRUST_X_REAL_IP (DJANGO_HTTPS=1), and only then, that header becomes
    REMOTE_ADDR. Anything that isn't a single valid address is ignored, and REMOTE_ADDR stays as it was."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.TRUST_X_REAL_IP:
            try:
                request.META['REMOTE_ADDR'] = str(ipaddress.ip_address(request.META.get('HTTP_X_REAL_IP', '').strip()))
            except ValueError:
                pass
        return self.get_response(request)


class PermissionsPolicyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # Keep in sync with the Caddy policy for responses served directly by Caddy.
        response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        return response
