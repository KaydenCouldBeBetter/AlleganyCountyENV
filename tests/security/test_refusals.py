"""When the database refuses a save in the staff site (core/refusals.py, core/staff_access.py): the form comes back
with what was typed and the reason, and nothing is saved. An error that isn't a rule is still an error."""
from unittest import mock

from django.contrib import admin
from django.db import DatabaseError, connections, transaction
from django.test.utils import CaptureQueriesContext

from core.models import Standard, Unit
from core.refusals import NOT_ALLOWED, refusal_message

from .base import DB
from .staff_page import StaffPageCase

STEWARD = ('steward', 'admin')


class RefusedSaveTests(StaffPageCase):
    """Units, as if the staff site let Stewards edit them: row-level security still lets only Admins."""
    url = '/staff/core/unit/'

    def setUp(self):
        super().setUp()
        self.unit = self.scalar('kayden', "SELECT id FROM core_unit WHERE symbol = 'mg/L'")
        self.name = self.scalar('kayden', 'SELECT name FROM core_unit WHERE id = %s', [self.unit])
        unit_admin = admin.site._registry[Unit]
        for roles in ('view_roles', 'add_roles', 'change_roles'):
            patch = mock.patch.object(unit_admin, roles, STEWARD)
            patch.start()
            self.addCleanup(patch.stop)

    def assertRefused(self, response, typed, message=NOT_ALLOWED):
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, message, count=1)
        self.assertContains(response, f'value="{typed}"')

    def test_a_refused_add_keeps_what_was_typed(self):
        self.assertRefused(self.post('sam', f'{self.url}add/', {'name': 'furlongs', 'symbol': 'fur'}), 'furlongs')
        self.assertEqual(self.scalar('kayden', "SELECT count(*) FROM core_unit WHERE symbol = 'fur'"), 0)

    def test_a_change_to_a_row_the_database_hides_is_refused_not_inserted(self):
        path = f'{self.url}{self.unit}/change/'
        with CaptureQueriesContext(connections[DB]) as queries:
            self.assertRefused(self.post('sam', path, {'name': 'furlongs', 'symbol': 'mg/L'}), 'furlongs')
        # An INSERT here is refused too, with the same words. Where someone may insert but not update (a Steward moving
        # another town's site into their own), it would hit the primary key instead, and that is a 500.
        self.assertEqual([q['sql'] for q in queries if 'INSERT INTO "core_unit"' in q['sql']], [])
        self.assertTrue([q for q in queries if 'UPDATE "core_unit"' in q['sql']])
        self.assertEqual(self.scalar('kayden', 'SELECT name FROM core_unit WHERE id = %s', [self.unit]), self.name)

    def test_an_allowed_save_still_works(self):
        r = self.post('kayden', f'{self.url}add/', {'name': 'furlongs', 'symbol': 'fur'})
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        r = self.post('kayden', f'{self.url}{self.unit}/change/', {'name': 'renamed', 'symbol': 'mg/L'})
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.assertEqual(self.scalar('kayden', 'SELECT name FROM core_unit WHERE id = %s', [self.unit]), 'renamed')

    def test_any_other_database_error_is_not_hidden(self):
        def missing_grant(*args, **kwargs):
            connections[DB].cursor().execute('SELECT * FROM pg_authid')

        with mock.patch.object(Unit, 'save', missing_grant), self.assertRaisesMessage(DatabaseError, 'permission denied'):
            self.post('kayden', f'{self.url}add/', {'name': 'furlongs', 'symbol': 'fur'})


class StandardSavedMeanwhileTests(StaffPageCase):
    def test_an_overlap_saved_after_the_check_is_a_form_error(self):
        values = {'parameter': self.param, 'water_class': '', 'comparator': 'max', 'limit_value': '6',
                  'compare_statistic': 'value', 'averaging_period': 'single_sample', 'citation': '6 NYCRR typed',
                  'effective_from': '2022-01-01', 'effective_to': ''}
        self.assertEqual(self.post('kayden', '/staff/core/standard/add/', values).status_code, 302)
        # Two Admins at once: neither form's checks can see the other's standard, so only the constraint is left.
        with (mock.patch('core.admin.StandardForm.clean', lambda form: form.cleaned_data),
              mock.patch('core.admin.StandardForm.validate_constraints', lambda form: None)):
            r = self.post('kayden', '/staff/core/standard/add/', values)
        self.assertContains(r, 'These dates overlap another standard that was just saved.', count=1)
        self.assertContains(r, 'value="6 NYCRR typed"')
        self.assertEqual(Standard.objects.using(DB).filter(parameter_id=self.param).count(), 1)


class MessageTests(StaffPageCase):
    def message(self, who, sql, params=None):
        with self.assertRaises(DatabaseError) as caught, transaction.atomic(using=DB):
            self.q(who, sql, params)
        return refusal_message(caught.exception)

    def test_a_rule_in_the_databases_own_words(self):
        said = self.message('kayden', 'UPDATE core_observation SET value = 91 WHERE id = %s', [self.obs['alfred_P']])
        self.assertRegex(said, r'^Value .*plausible range.*\. Nothing was saved\.$')
        said = self.message('kayden', 'UPDATE auth_user SET is_active = false WHERE id = %s', [self.kayden])
        self.assertEqual(said, 'The last active Admin cannot be removed or deactivated. Nothing was saved.')

    def test_row_level_security_is_a_rule_and_a_missing_grant_or_a_plain_check_is_not(self):
        self.assertEqual(self.message('sam', "INSERT INTO core_unit (name, symbol) VALUES ('furlongs', 'fur')"), NOT_ALLOWED)
        self.assertIsNone(self.message('kayden', 'DELETE FROM core_observation'))
        self.assertIsNone(self.message(
            'kayden', "UPDATE core_observation SET status = 'rejected', reject_reason = '' WHERE id = %s",
            [self.obs['alfred_P']]))
