"""Idle retention and ingestion use only synthetic failed sign-ins."""
from datetime import timedelta
from io import StringIO

from axes.models import AccessAttempt
from django.core.management import call_command
from django.utils import timezone

from .test_profile import WRONG, ProfileTestCase


class RetentionTests(ProfileTestCase):
    def test_failure_does_not_store_network_or_browser_metadata(self):
        self.browser.defaults.update(REMOTE_ADDR='203.0.113.93', HTTP_USER_AGENT='synthetic-browser',
                                     HTTP_ACCEPT='synthetic-accept')
        self.change_password(old=WRONG)
        self.as_owner()
        row = AccessAttempt.objects.get(username='jordan@example.org')
        self.assertEqual(row.ip_address, '0.0.0.0')
        self.assertEqual((row.user_agent, row.http_accept, row.path_info), ('', '', ''))
        self.assertEqual(row.failures_since_start, 1)

    def test_idle_cleanup_preserves_active_lockout(self):
        self.change_password(old=WRONG)
        self.as_owner()
        active = AccessAttempt.objects.get(username='jordan@example.org')
        AccessAttempt.objects.filter(pk=active.pk).update(failures_since_start=5)
        stale = AccessAttempt.objects.create(username='synthetic-old@example.org', failures_since_start=5,
                                            attempt_time=timezone.now() - timedelta(minutes=16))
        AccessAttempt.objects.filter(pk=stale.pk).update(attempt_time=timezone.now() - timedelta(minutes=16))
        call_command('prune_login_attempts', database='superuser', stdout=StringIO())
        self.assertFalse(AccessAttempt.objects.filter(pk=stale.pk).exists())
        self.assertEqual(AccessAttempt.objects.get(pk=active.pk).failures_since_start, 5)
