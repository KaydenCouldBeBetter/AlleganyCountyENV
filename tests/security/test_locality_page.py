"""S-15 localities page (US-21): Admin-only and read-only; counties are added by the command line, not here."""
from .staff_page import StaffPageCase

URL = '/staff/core/locality/'


class LocalityPageTests(StaffPageCase):
    url = URL

    def test_admin_sees_the_county_and_its_towns(self):
        r = self.get('kayden', q='99001')
        names = self.col(r, 'name')
        self.assertEqual(sorted(names), ['Alfred', 'Almond', 'Test County', 'Wellsville'])
        county = names.index('Test County')
        self.assertEqual(self.col(r, 'level_text')[county], 'County')
        self.assertEqual(self.col(r, 'town_count')[county], '3')
        self.assertEqual(self.col(r, 'part_of')[names.index('Alfred')], 'Test County')

    def test_everyone_else_is_refused(self):
        self.assertEqual(self.get(None).status_code, 302)
        for who in ('jordan', 'sam', 'casey'):
            with self.subTest(who=who):
                self.assertEqual(self.get(who).status_code, 403)
        self.assertIn(self.get('pat').status_code, (302, 403))

    def test_nothing_can_be_added_changed_or_deleted(self):
        r = self.get('kayden')
        self.assertNotContains(r, '/staff/core/locality/add/')
        self.assertContains(r, 'manage.py add_locality')           # says how a county is added instead
        self.assertEqual(self.get('kayden', f'{URL}add/').status_code, 403)
        self.assertEqual(self.get('kayden', f'{URL}{self.county}/delete/').status_code, 403)
        detail = self.get('kayden', f'{URL}{self.county}/change/')
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(detail, 'name="_save"')

    def test_filter_by_level_and_search(self):
        towns = self.get('kayden', level__exact='town', q='99001')
        self.assertEqual(sorted(self.col(towns, 'name')), ['Alfred', 'Almond', 'Wellsville'])
        self.assertEqual(self.col(self.get('kayden', q='Almond'), 'name'), ['Almond'])
        self.assertEqual(self.col(self.get('kayden', q='9900103000'), 'name'), ['Wellsville'])
