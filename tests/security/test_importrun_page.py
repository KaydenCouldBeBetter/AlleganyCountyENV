"""S-10 import runs page (US-13): Stewards and Admins, read-only. What a Steward sees is row-level security's decision
(their own runs, and runs in their towns), not the page's."""
from django.db import connections

from .base import DB
from .staff_page import StaffPageCase

URL = '/staff/core/importrun/'


class ImportRunPageTests(StaffPageCase):
    url = URL

    def run_row(self, run_by=None, locality=None, status='succeeded', added=0, error='', days_ago=0):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(
            "INSERT INTO core_importrun (data_source_id, locality_id, run_by_id, started_at, finished_at, status, rows_added, "
            "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) "
            "VALUES (%s, %s, %s, now() - make_interval(days => %s), now() - make_interval(days => %s), %s, %s, 0, 0, 0, '', %s) "
            "RETURNING id",
            [self.source, locality, self.users[run_by] if run_by else None, days_ago, days_ago, status, added, error])
        return cur.fetchone()[0]

    def seed(self):
        self.mine = self.run_row('sam', self.alfred, added=10)                       # Sam's own run
        self.in_town = self.run_row(None, self.alfred, added=20, days_ago=1)         # scheduled, in Sam's town
        self.elsewhere = self.run_row(None, self.almond, added=30, days_ago=2)       # scheduled, another town
        self.others = self.run_row('casey', self.almond, status='failed', error='source unreachable', days_ago=3)

    # --- access ------------------------------------------------------------------------------------------
    def test_staff_can_open_the_page_and_others_cannot(self):
        self.seed()
        for who in ('kayden', 'sam', 'casey'):
            with self.subTest(who=who):
                self.assertEqual(self.get(who).status_code, 200)
        self.assertEqual(self.get(None).status_code, 302)
        self.assertEqual(self.get('jordan').status_code, 403)
        self.assertIn(self.get('pat').status_code, (302, 403))

    # --- who sees which run (the database decides) -------------------------------------------------------
    def test_admin_sees_every_run(self):
        self.seed()
        r = self.get('kayden')
        self.assertEqual(sorted(self.col(r, 'run')), sorted(f'#{i}' for i in (self.mine, self.in_town, self.elsewhere, self.others)))

    def test_a_steward_sees_own_runs_and_runs_in_their_towns_only(self):
        self.seed()
        sam = self.col(self.get('sam'), 'run')
        self.assertEqual(sorted(sam), sorted(f'#{i}' for i in (self.mine, self.in_town)))
        # Casey is assigned the whole county, so every run in a town of it is theirs to see.
        casey = self.col(self.get('casey'), 'run')
        self.assertEqual(sorted(casey), sorted(f'#{i}' for i in (self.mine, self.in_town, self.elsewhere, self.others)))

    # --- read-only ---------------------------------------------------------------------------------------
    def test_no_add_change_or_delete_even_for_admin(self):
        self.seed()
        self.assertEqual(self.get('kayden', f'{URL}add/').status_code, 403)
        self.assertEqual(self.get('kayden', f'{URL}{self.mine}/delete/').status_code, 403)
        detail = self.get('kayden', f'{URL}{self.mine}/change/')
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(detail, 'name="_save"')

    # --- columns -----------------------------------------------------------------------------------------
    def test_columns(self):
        self.seed()
        r = self.get('kayden')
        self.assertEqual(self.col(r, 'by')[0], f'User #{self.sam}')  # no name on file; never the username, an email
        self.assertIn('scheduled', self.col(r, 'by'))
        self.assertIn('Failed', self.col(r, 'status_badge'))
        self.assertIn('Succeeded', self.col(r, 'status_badge'))
        self.assertIn('Test source', self.col(r, 'source'))
        self.assertIn('Alfred', self.col(r, 'area'))

    def test_the_error_message_is_on_the_detail_page_only(self):
        self.seed()
        self.assertNotContains(self.get('kayden'), 'source unreachable')
        self.assertContains(self.get('kayden', f'{URL}{self.others}/change/'), 'source unreachable')

    # --- filters -----------------------------------------------------------------------------------------
    def test_filter_by_status_source_and_date(self):
        self.seed()
        self.assertEqual(self.col(self.get('kayden', status__exact='failed'), 'run'), [f'#{self.others}'])
        self.assertEqual(len(self.col(self.get('kayden', source=str(self.source)), 'run')), 4)
        self.assertEqual(self.col(self.get('kayden', source='999999'), 'run'), [])
        self.assertEqual(self.col(self.get('kayden', when='today'), 'run'), [f'#{self.mine}'])
