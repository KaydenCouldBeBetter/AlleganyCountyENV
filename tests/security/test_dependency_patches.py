"""Behavioral checks for the Django security patches required by audit H3."""
from django.http import HttpRequest
from django.test import SimpleTestCase, override_settings


@override_settings(ALLOWED_HOSTS=['testserver'])
class DependencyPatchTests(SimpleTestCase):
    def test_absolute_uri_preserves_dot_segments(self):
        # CVE-2026-125673: distinct paths must not collapse into one cache key.
        for path in ['/towns/../staff/', '/towns/./', '/towns/']:
            with self.subTest(path=path):
                request = HttpRequest()
                request.META['SERVER_NAME'] = 'testserver'
                request.META['SERVER_PORT'] = '80'
                request.path = path
                self.assertEqual(request.build_absolute_uri(), 'http://testserver' + path)
