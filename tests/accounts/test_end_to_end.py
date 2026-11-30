"""Accounts step 11: three journeys through the real pages, each from nothing to what the accounts work unlocks, on
the site-page fixture (tests/pages/test_site.py: the charted stream has a provisional 9 mg/L reading, 50 days ago).

EndToEndTests borrows the sign-in helpers (AccountPageTestCase) and the site fixture and page helpers
(SitePageTests) by inheritance; the site page tests it inherits are switched off at the bottom of this file, so only
the journeys run here."""
import re
import time

from django.core import mail
from django.test import Client
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.middleware import LAST_SEEN
from tests.pages import test_site
from tests.pages.base import DB

from . import test_sign_in
from .test_sign_in import GOOD

# The modules, not the classes, are imported: a TestCase class in this module's namespace would be collected and its
# tests run again here.


class EndToEndTests(test_sign_in.AccountPageTestCase, test_site.SitePageTests):
    def site(self, query=''):
        self.as_web()
        return self.browser.get(f'/sites/{self.charted}/{query}').content.decode()

    def test_journey_an_analyst_registers_confirms_and_sees_provisional_data(self):
        self.assertIsNone(self.toggle(self.site()))                        # Public: no switch
        self.as_web()
        with self.captureOnCommitCallbacks(using=DB, execute=True):
            self.browser.post('/accounts/register/', {'full_name': 'River Stone', 'email': 'river@example.org',
                                                      'password1': GOOD, 'password2': GOOD, 'role': 'Admin'})
        token = re.search(r'/accounts/verify/([A-Za-z0-9_-]{43})/', mail.outbox[-1].body).group(1)
        self.as_web()
        self.assertContains(self.browser.get(f'/accounts/verify/{token}/', follow=True), 'Email confirmed')
        self.assertRedirects(self.sign_in('river@example.org', next=f'/sites/{self.charted}/'),
                             f'/sites/{self.charted}/', fetch_redirect_response=False)

        page = self.site()
        self.assertEqual(self.toggle(page), 'off')                         # there, and off by default
        self.assertIn('River Stone<span class="ae-role">Analyst</span>', page)
        page = self.site('?provisional=1')
        self.assertEqual(self.toggle(page), 'on')
        self.assertIn('9 mg/L Provisional Meets standard', self.readings(page))
        self.as_web()
        self.assertContains(self.browser.get('/accounts/profile/'), '<span class="ae-badge ae-badge--neutral">Analyst</span>')

        self.as_web()
        self.browser.post('/accounts/logout/')
        page = self.site('?provisional=1')
        self.assertIsNone(self.toggle(page))                               # signed out: Public again
        self.assertNotIn('Provisional', self.readings(page))

    def test_journey_a_steward_reaches_staff_and_is_signed_out_when_idle(self):
        self.sign_in('sam@example.org')
        self.assertIn('<a href="/staff/" class="ae-staff-link ae-hide-sm">', self.site())  # the header's Staff link
        self.assertEqual(self.visit('/staff/').status_code, 200)
        session = self.browser.session
        session[LAST_SEEN] = time.time() - 31 * 60
        session.save()
        expired = self.visit(f'/sites/{self.charted}/')
        self.assertEqual(expired['Location'], f'/accounts/login/?expired=1&next=%2Fsites%2F{self.charted}%2F')
        self.assertIn('value="sam@example.org"', self.visit(expired['Location']).content.decode())
        self.assertRedirects(self.sign_in('sam@example.org', next=f'/sites/{self.charted}/'),
                             f'/sites/{self.charted}/', fetch_redirect_response=False)

    def test_journey_an_admin_sets_up_two_step_sign_in_first(self):
        self.assertRedirects(self.sign_in('kayden@example.org'), '/accounts/2fa/setup/', fetch_redirect_response=False)
        self.assertIsNone(self.toggle(self.site()))                        # still Public between the steps
        self.visit('/accounts/2fa/setup/')
        self.as_owner()
        device = TOTPDevice.objects.get(user_id=self.kayden, confirmed=False)
        self.as_web()
        self.browser.post('/accounts/2fa/setup/', {'code': self.code_for(device)})
        codes = re.findall(r'<span class="ae-code">([a-z2-7]{8})</span>', self.visit('/accounts/2fa/recovery-codes/')
                           .content.decode())
        self.assertEqual(len(codes), 10)
        self.assertEqual(self.visit('/staff/').status_code, 200)
        self.assertEqual(self.toggle(self.site()), 'off')
        # The same account signed in some other way, without the second step, is signed out at its first request.
        other = Client()
        self.as_owner()
        from django.contrib.auth import get_user_model
        other.force_login(get_user_model().objects.get(pk=self.kayden))
        self.as_web()
        self.assertEqual(other.get('/staff/').status_code, 302)

    def as_owner(self):
        from django.db import connections
        connections[DB].cursor().execute('RESET ROLE')


# Only the journeys run in this class: the site page tests it inherits already run in tests/pages/test_site.py.
for _name in [n for n in dir(test_site.SitePageTests) if n.startswith('test_')]:
    setattr(EndToEndTests, _name, None)
