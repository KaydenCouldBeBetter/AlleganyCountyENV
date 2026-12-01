"""S-13 standards pages (US-20): Admins add and change; overlapping dates are refused in plain words naming the other
standard; the database's exclusion constraint stays the backstop; nobody deletes."""
from django.db import connections

from .base import DB
from .staff_page import StaffPageCase

URL = '/staff/core/standard/'


class StandardPageTests(StaffPageCase):
    url = URL

    def setUp(self):
        super().setUp()
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT id FROM core_waterclass WHERE code = 'C'")
        self.class_c = cur.fetchone()[0]
        cur.execute("SELECT id FROM core_waterclass WHERE code = 'A'")
        self.class_a = cur.fetchone()[0]
        self.existing = self.standard(from_='2020-01-01', to=None)

    def standard(self, from_, to, water_class=None, comparator='max', limit='5', parameter=None):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(
            "INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, compare_statistic, averaging_period, "
            "citation, effective_from, effective_to) VALUES (%s, %s, %s, %s, 'value', 'single_sample', '6 NYCRR test', %s, %s) RETURNING id",
            [parameter or self.param, water_class or self.class_c, comparator, limit, from_, to])
        return cur.fetchone()[0]

    def form(self, **overrides):
        data = {'parameter': self.param, 'water_class': self.class_c, 'comparator': 'max', 'limit_value': '6',
                'compare_statistic': 'value', 'averaging_period': 'single_sample', 'citation': '6 NYCRR test',
                'effective_from': '2022-01-01', 'effective_to': ''}
        data.update(overrides)
        return data

    def count(self):
        return self.scalar('kayden', 'SELECT count(*) FROM core_standard WHERE parameter_id = %s', [self.param])

    # --- access ------------------------------------------------------------------------------------------
    def test_admin_lists_standards_and_others_are_refused(self):
        r = self.get('kayden', parameter__id__exact=self.param)
        self.assertEqual(self.col(r, 'limit_text'), ['Max 5 mg/L'])
        self.assertEqual(self.col(r, 'water_class_text'), ['C'])
        self.assertEqual(self.get(None).status_code, 302)
        for who in ('jordan', 'sam'):
            self.assertEqual(self.get(who).status_code, 403)
            self.assertEqual(self.post(who, f'{URL}add/', self.form(effective_from='2030-01-01')).status_code, 403)
        self.assertIn(self.get('pat').status_code, (302, 403))

    # --- add, change, never delete -----------------------------------------------------------------------
    def test_admin_adds_a_standard_for_other_dates_and_it_is_audited(self):
        self.post('kayden', f'{URL}{self.existing}/change/', self.form(effective_from='2020-01-01', effective_to='2021-12-31'))
        r = self.post('kayden', f'{URL}add/', self.form(effective_from='2022-01-01'))     # starts the day after
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.count(), 2)
        self.assertGreaterEqual(self.scalar('kayden', "SELECT count(*) FROM audit.audit_log WHERE table_name = 'core_standard' "
                                                      "AND action = 'INSERT'"), 1)

    def test_a_standard_does_not_overlap_itself_when_changed(self):
        r = self.post('kayden', f'{URL}{self.existing}/change/', self.form(effective_from='2020-01-01', limit_value='7'))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.scalar('kayden', 'SELECT limit_value FROM core_standard WHERE id = %s', [self.existing]), 7)

    def test_nobody_can_delete_a_standard(self):
        self.assertEqual(self.get('kayden', f'{URL}{self.existing}/delete/').status_code, 403)
        self.assertEqual(self.post('kayden', f'{URL}{self.existing}/delete/', {'post': 'yes'}).status_code, 403)
        self.assertEqual(self.count(), 1)

    # --- overlapping dates --------------------------------------------------------------------------------
    def test_overlapping_dates_are_refused_naming_the_other_standard(self):
        r = self.post('kayden', f'{URL}add/', self.form(effective_from='2022-01-01'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'overlap another standard: Dissolved oxygen, class C, max, single sample, 2020-01-01 to open-ended')
        self.assertNotContains(r, 'standard_no_overlap')          # not the database's own wording
        self.assertEqual(self.count(), 1)

    def test_a_closed_period_that_runs_into_another_is_refused(self):
        r = self.post('kayden', f'{URL}add/', self.form(effective_from='2018-01-01', effective_to='2020-01-01'))   # touches 2020-01-01
        self.assertContains(r, 'overlap another standard')
        self.assertEqual(self.count(), 1)

    def test_a_period_before_the_other_one_is_accepted(self):
        r = self.post('kayden', f'{URL}add/', self.form(effective_from='2018-01-01', effective_to='2019-12-31'))
        self.assertEqual(r.status_code, 302)

    def test_another_class_or_comparator_may_overlap(self):
        self.assertEqual(self.post('kayden', f'{URL}add/', self.form(water_class=self.class_a)).status_code, 302)
        self.assertEqual(self.post('kayden', f'{URL}add/', self.form(comparator='min')).status_code, 302)

    def test_all_classes_overlaps_only_all_classes(self):
        self.post('kayden', f'{URL}add/', self.form(water_class='', effective_from='2020-01-01'))
        r = self.post('kayden', f'{URL}add/', self.form(water_class='', effective_from='2023-01-01'))
        self.assertContains(r, 'all classes, max, single sample')

    def test_the_database_still_refuses_an_overlap_by_itself(self):
        with self.assertDbError('23P01'):
            self.standard(from_='2021-01-01', to=None)

    # --- other form errors --------------------------------------------------------------------------------
    def test_an_end_before_the_start_is_a_form_error(self):
        # Another class, so nothing overlaps: the dates alone are wrong. (The database cannot even build such a range.)
        r = self.post('kayden', f'{URL}add/', self.form(water_class=self.class_a, effective_from='2030-06-01', effective_to='2030-01-01'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'The end date cannot be before the start date.')
        self.assertEqual(self.count(), 1)

    def test_a_missing_citation_is_a_form_error(self):
        r = self.post('kayden', f'{URL}add/', self.form(citation='', effective_from='2030-01-01'))
        self.assertContains(r, 'This field is required')
