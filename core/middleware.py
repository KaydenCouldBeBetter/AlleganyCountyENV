from django.db import connection, transaction


class DatabaseIdentityMiddleware:
    """Tell PostgreSQL who is asking (D37). Must sit right after AuthenticationMiddleware.

    set_config(..., is_local => true) lasts only until the transaction ends, so it is safe with
    connection reuse, but it needs a transaction to live in. ATOMIC_REQUESTS wraps only the view,
    so this middleware opens its own around everything downstream (views, template rendering,
    streaming bodies); the view's atomic block becomes a savepoint inside it.

    The value is always set: the user id when signed in, empty otherwise, which the database
    reads as Public. Inactive or unknown ids also read as Public (app_user_id()).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user  # lazy: loads the session and auth_user, which are outside RLS
        uid = str(user.pk) if user.is_authenticated else ''
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.user_id', %s, true)", [uid])
            response = self.get_response(request)
            if response.streaming:
                # Exports are built here, inside the transaction: once the response leaves, the
                # setting is gone and a lazy generator would query as Public.
                response.streaming_content = list(response.streaming_content)
            if response.status_code >= 500:
                transaction.set_rollback(True)
        return response
