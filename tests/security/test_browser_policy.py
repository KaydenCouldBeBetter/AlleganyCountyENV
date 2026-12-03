from django.test import SimpleTestCase, override_settings

from tests.pages.base import PageTestCase

from .test_production_settings import PRODUCTION, load


class BrowserPolicySettingsTests(SimpleTestCase):
    def test_enforcement_is_an_explicit_switch(self):
        report_only = load({**PRODUCTION, 'DJANGO_CSP_ENFORCE': ''})
        enforced = load({**PRODUCTION, 'DJANGO_CSP_ENFORCE': '1'})
        self.assertEqual(report_only['SECURE_CSP'], {})
        self.assertEqual(enforced['SECURE_CSP_REPORT_ONLY'], {})
        self.assertEqual(report_only['SECURE_CSP_REPORT_ONLY'], enforced['SECURE_CSP'])

    def test_policy_limits_external_origins_and_has_no_report_endpoint(self):
        policy = load({**PRODUCTION, 'DJANGO_CSP_ENFORCE': ''})['SECURE_CSP_REPORT_ONLY']
        self.assertEqual(policy['default-src'], ["'none'"])
        self.assertEqual(policy['frame-ancestors'], ["'none'"])
        self.assertEqual(policy['script-src'], ["'self'"])
        self.assertEqual(policy['font-src'], ["'self'"])
        self.assertEqual(policy['img-src'], ["'self'", 'data:', 'https://tile.openstreetmap.org'])
        self.assertNotIn('report-uri', policy)
        self.assertNotIn('report-to', policy)


class BrowserPolicyResponseTests(PageTestCase):
    @override_settings(SECURE_CSP={}, SECURE_CSP_REPORT_ONLY={'default-src': ["'none'"]})
    def test_report_only_and_permissions_headers_on_pages_and_errors(self):
        for path, status in (('/', 200), ('/no-such-page/', 404)):
            with self.subTest(path=path):
                response = self.get(path)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response['Content-Security-Policy-Report-Only'], "default-src 'none'")
                self.assertNotIn('Content-Security-Policy', response)
                self.assertEqual(response['Permissions-Policy'], 'camera=(), microphone=(), geolocation=()')

    @override_settings(SECURE_CSP={'default-src': ["'none'"]}, SECURE_CSP_REPORT_ONLY={})
    def test_enforced_policy_header(self):
        response = self.get('/')
        self.assertEqual(response['Content-Security-Policy'], "default-src 'none'")
        self.assertNotIn('Content-Security-Policy-Report-Only', response)
