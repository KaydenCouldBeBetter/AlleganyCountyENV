"""Keep authentication failure records limited to lockout state."""
from axes.handlers.database import AxesDatabaseHandler
from django.http import QueryDict


class MinimalAxesHandler(AxesDatabaseHandler):
    def user_login_failed(self, sender, credentials, request=None, **kwargs):
        # Credentials already carry the normalized account key. Arbitrary GET/POST
        # fields (including future password fields) have no role in lockout state.
        if request is None:
            return super().user_login_failed(sender, credentials, request, **kwargs)
        original_get, original_post = request.GET, request.POST
        try:
            request.GET = QueryDict()
            request.POST = QueryDict()
            return super().user_login_failed(sender, credentials, request, **kwargs)
        finally:
            request.GET, request.POST = original_get, original_post
