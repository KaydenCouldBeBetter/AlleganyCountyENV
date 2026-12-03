from datetime import timedelta

from django.core import mail

from .test_register import RegisterTestCase


class VerificationGreetingTests(RegisterTestCase):
    def test_registration_and_resend_never_relay_the_chosen_name(self):
        self.register(full_name='Synthetic Unverified Name')
        self.age_link(timedelta(seconds=61))
        self.age_session(timedelta(seconds=61))
        self.resend()
        self.assertEqual(len(mail.outbox), 2)
        for message in mail.outbox:
            self.assertNotIn('Synthetic Unverified Name', message.body + message.alternatives[0].content)
            self.assertTrue(message.body.startswith('Hello,'))
            self.assertIn('/accounts/verify/', message.body)
