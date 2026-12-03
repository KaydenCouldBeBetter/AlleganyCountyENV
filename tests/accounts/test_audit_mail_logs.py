"""Exercise both real delivery wrappers with unsafe provider exception text."""
import logging
from io import StringIO
from smtplib import SMTPRecipientsRefused
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.test import SimpleTestCase

from accounts.emails import _send
from accounts.forms import ResetRequestForm


class MailLogTests(SimpleTestCase):
    def test_both_senders_log_failure_without_provider_details(self):
        secret = 'recipient@example.org token=synthetic-token password=synthetic-password'
        for sender in ('verify', 'reset'):
            with self.subTest(sender=sender):
                cache.clear()
                stream = StringIO()
                handler = logging.StreamHandler(stream)
                root = logging.getLogger()
                root.addHandler(handler)
                try:
                    with patch.object(EmailMultiAlternatives, 'send',
                                      side_effect=SMTPRecipientsRefused({secret: (550, secret)})):
                        if sender == 'verify':
                            _send('verify', EmailMultiAlternatives(to=['recipient@example.org']))
                        else:
                            with patch('accounts.emails.render_to_string', return_value='Synthetic message'):
                                ResetRequestForm().send_mail('subject', 'body', {'user': SimpleNamespace(pk=1)},
                                                             'sender@example.org', 'recipient@example.org', 'html')
                finally:
                    root.removeHandler(handler)
                output = stream.getvalue()
                self.assertIn('SMTPRecipientsRefused', output)
                for sensitive in ('recipient@example.org', 'synthetic-token', 'synthetic-password', 'Traceback'):
                    self.assertNotIn(sensitive, output)
