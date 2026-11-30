"""Shared harness for the public page tests (web app).

Builds on the security fixtures (tests/security/base.py): the made-up county 99001 ('Test County') with
towns Alfred (9900101000), Almond and Wellsville; users jordan (Analyst), sam (Steward), kayden (Admin);
and 'Test source', which has no home_url.

Same approach as tests/security/test_audit_page.py: Django's default connection is pointed at the
rolled-back superuser connection, and each request runs after SET LOCAL ROLE envdb_web, so the
identity middleware and row-level security behave exactly as in production.
"""
from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client, override_settings

from tests.security.base import DB, SecurityTestCase, pass_second_step


@override_settings(ALLOWED_HOSTS=['testserver'], HOME_COUNTY_FIPS='99001')  # the home map shows the fixture county
class PageTestCase(SecurityTestCase):
    def setUp(self):
        self._orig = connections['default']
        connections['default'] = connections[DB]

    def tearDown(self):
        super().tearDown()  # RESET ROLE
        connections['default'] = self._orig

    def get(self, path, who=None):
        """GET `path` as Public (who=None) or as a fixture user ('jordan', 'sam', 'kayden')."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')  # force_login writes auth_user.last_login: do it as the fixture writer
        client = Client()
        if who:
            user = get_user_model().objects.using(DB).get(pk=self.users[who])
            client.force_login(user)
            pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        return client.get(path)
