"""Synthetic failure payload regressions for the December audit."""
from axes.models import AccessAttempt

from .test_profile import NEW_PASSWORD, WRONG, ProfileTestCase


class FailurePayloadTests(ProfileTestCase):
    def test_both_profile_forms_store_no_request_payload(self):
        self.save_profile(email='changed@example.net', current_password=WRONG,
                          csrfmiddlewaretoken='synthetic-csrf', extra='unrecognized-secret')
        self.change_password(old=WRONG, new=NEW_PASSWORD)
        self.as_owner()
        attempt = AccessAttempt.objects.get(username='jordan@example.org')
        self.assertEqual(attempt.failures_since_start, 2)
        self.assertEqual(attempt.post_data.replace('\n---------\n', ''), '')
        self.assertEqual(attempt.get_data.replace('\n---------\n', ''), '')
