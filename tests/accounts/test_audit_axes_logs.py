import logging

from axes.helpers import get_client_str
from django.test import RequestFactory, SimpleTestCase


class AxesLogTests(SimpleTestCase):
    def test_formatted_warning_omits_browser_and_account_identity(self):
        request = RequestFactory().get('/accounts/login/')
        client = get_client_str('synthetic@example.org', '203.0.113.95', 'SyntheticBrowser/private',
                                '/accounts/login/', request)
        with self.assertLogs('axes.handlers.database', level='WARNING') as captured:
            logging.getLogger('axes.handlers.database').warning('AXES: Locking out %s after repeated login failures.',
                                                               client)
        warning = '\n'.join(captured.output)
        self.assertIn('Locking out', warning)
        for identity in ('synthetic@example.org', '203.0.113.95', 'SyntheticBrowser/private'):
            self.assertNotIn(identity, warning)
