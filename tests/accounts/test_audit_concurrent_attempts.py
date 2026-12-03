from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, local
from unittest.mock import patch
from uuid import uuid4

from axes.models import AccessAttempt
from django.contrib.auth import authenticate
from django.db import connections
from django.db.models.query import QuerySet
from django.test import RequestFactory, TestCase


class ConcurrentAttemptTests(TestCase):
    databases = frozenset({'default'})

    def test_concurrent_first_failures_leave_one_usable_lockout_row(self):
        username = f'{uuid4().hex}@example.org'
        barrier, state = Barrier(6), local()
        original_get = QuerySet.get

        def racing_get(queryset, *args, **kwargs):
            try:
                return original_get(queryset, *args, **kwargs)
            except AccessAttempt.DoesNotExist:
                if queryset.model is AccessAttempt and not getattr(state, 'waited', False):
                    state.waited = True
                    barrier.wait(timeout=15)
                raise

        def fail(_):
            try:
                request = RequestFactory().post('/accounts/login/', {'username': username})
                authenticate(request, username=username, password='synthetic-wrong-password')
            finally:
                connections.close_all()

        try:
            with patch.object(QuerySet, 'get', racing_get), ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(fail, range(6)))
            self.assertEqual(AccessAttempt.objects.filter(username=username).count(), 1)
            # The next failed request must be refused normally rather than raising.
            request = RequestFactory().post('/accounts/login/', {'username': username})
            self.assertIsNone(authenticate(request, username=username, password='synthetic-wrong-password'))
            self.assertTrue(request.axes_locked_out)
        finally:
            connection = connections['default'].copy()
            try:
                with connection.cursor() as cursor:
                    cursor.execute('DELETE FROM axes_accessattempt WHERE username = %s', [username])
            finally:
                connection.close()
