"""S-14 reference data pages (US-20): Admins add and change; nobody deletes; Stewards and Analysts are refused."""
from .staff_page import StaffPageCase

MODELS = {
    'unit': ('core_unit', {'name': 'test furlongs per fortnight', 'symbol': 'fur/fn'}),
    'waterclass': ('core_waterclass', {'code': 'ZZ', 'description': 'Test class', 'citation': ''}),
    'sitetype': ('core_sitetype', {'code': 'test_type', 'name': 'Test type', 'kind': 'monitoring'}),
    'qualifier': ('core_qualifier', {'code': 'zz', 'meaning': 'A test flag'}),
    'datasource': ('core_datasource', {'name': 'Another test source', 'home_url': '', 'terms': '', 'terms_url': '',
                                       'attribution': 'Test attribution'}),
}


class ReferencePageTests(StaffPageCase):
    def url_for(self, model, suffix=''):
        return f'/staff/core/{model}/{suffix}'

    def count(self, table, where='true', params=None):
        return self.scalar('kayden', f'SELECT count(*) FROM {table} WHERE {where}', params)

    # --- access ------------------------------------------------------------------------------------------
    def test_admin_lists_every_reference_table_and_others_are_refused(self):
        for model in [*MODELS, 'parameter']:
            with self.subTest(model=model):
                self.assertEqual(self.get('kayden', self.url_for(model)).status_code, 200)
                self.assertEqual(self.get(None, self.url_for(model)).status_code, 302)
                for who in ('jordan', 'sam'):
                    self.assertEqual(self.get(who, self.url_for(model)).status_code, 403)
                    self.assertEqual(self.get(who, self.url_for(model, 'add/')).status_code, 403)
                self.assertIn(self.get('pat', self.url_for(model)).status_code, (302, 403))

    def test_a_steward_cannot_add_by_posting(self):
        for model, (table, form) in MODELS.items():
            with self.subTest(model=model):
                before = self.count(table)
                self.assertEqual(self.post('sam', self.url_for(model, 'add/'), form).status_code, 403)
                self.assertEqual(self.count(table), before)

    # --- add, change, never delete -----------------------------------------------------------------------
    def test_admin_adds_a_row_and_it_is_audited(self):
        for model, (table, form) in MODELS.items():
            with self.subTest(model=model):
                before = self.count(table)
                r = self.post('kayden', self.url_for(model, 'add/'), form)
                self.assertEqual(r.status_code, 302, getattr(r, 'context', None) and r.context['adminform'].form.errors)
                self.assertEqual(self.count(table), before + 1)
                logged = self.scalar('kayden', "SELECT count(*) FROM audit.audit_log WHERE table_name = %s AND action = 'INSERT'", [table])
                self.assertGreaterEqual(logged, 1)

    def test_admin_changes_a_row(self):
        form = {'code': 'DO', 'name': 'Dissolved oxygen (renamed)', 'canonical_unit': self.scalar('kayden', 'SELECT canonical_unit_id FROM core_parameter WHERE id = %s', [self.param]),
                'plausible_min': '0', 'plausible_max': '25'}
        r = self.post('kayden', self.url_for('parameter', f'{self.param}/change/'), form)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.scalar('kayden', 'SELECT name FROM core_parameter WHERE id = %s', [self.param]), 'Dissolved oxygen (renamed)')

    def test_nobody_can_delete_a_reference_row(self):
        for model, (table, _form) in [*MODELS.items(), ('parameter', ('core_parameter', {}))]:
            with self.subTest(model=model):
                pk = self.scalar('kayden', f'SELECT min(id) FROM {table}')
                self.assertEqual(self.get('kayden', self.url_for(model, f'{pk}/delete/')).status_code, 403)
                self.assertEqual(self.post('kayden', self.url_for(model, f'{pk}/delete/'), {'post': 'yes'}).status_code, 403)
                self.assertNotContains(self.get('kayden', self.url_for(model, f'{pk}/change/')), 'deletelink')

    # --- form errors, never a 500 ------------------------------------------------------------------------
    def test_a_duplicate_code_is_a_form_error(self):
        before = self.count('core_qualifier')
        self.post('kayden', self.url_for('qualifier', 'add/'), {'code': 'dup', 'meaning': 'First'})
        r = self.post('kayden', self.url_for('qualifier', 'add/'), {'code': 'dup', 'meaning': 'Second'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'already exists')
        self.assertEqual(self.count('core_qualifier'), before + 1)

    def test_a_range_that_is_not_ordered_is_a_form_error(self):
        unit = self.scalar('kayden', 'SELECT canonical_unit_id FROM core_parameter WHERE id = %s', [self.param])
        form = {'code': 'BAD', 'name': 'Bad range', 'canonical_unit': unit, 'plausible_min': '10', 'plausible_max': '5'}
        r = self.post('kayden', self.url_for('parameter', 'add/'), form)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.count('core_parameter', "code = 'BAD'"), 0)
        self.assertContains(r, 'errornote')

    def test_an_unknown_site_kind_is_a_form_error(self):
        r = self.post('kayden', self.url_for('sitetype', 'add/'), {'code': 'x', 'name': 'X', 'kind': 'both'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.count('core_sitetype', "code = 'x'"), 0)
