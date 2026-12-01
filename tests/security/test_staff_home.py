"""S-01 and S-11 staff home pages (templates/admin/index.html, web/templatetags/staff_home.py).

The security fixtures: sam is Alfred's Steward, casey the county's; alfred_P and almond_P are provisional readings."""
import re
from unittest import mock

from django.db import connections
from django.test import override_settings

from core.models import DataSource

from .base import DB
from .staff_page import StaffPageCase

HOME = '/staff/'
QUEUE = '/staff/core/observation/?status=provisional'


@override_settings(HOME_COUNTY_FIPS='99001')
class HomeCase(StaffPageCase):
    url = HOME

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else cur.rowcount

    def card(self, who, card_id):
        response = self.get(who)
        self.assertEqual(response.status_code, 200)
        found = re.search(rf'<section class="module" aria-labelledby="{card_id}">(.*?)</section>',
                          response.content.decode(), re.S)
        return found and ' '.join(re.sub(r'<[^>]+>', ' ', found.group(1)).split())

    def raw_card(self, who, card_id):
        html = self.get(who).content.decode()
        return re.search(rf'<section class="module" aria-labelledby="{card_id}">(.*?)</section>', html, re.S).group(1)

    def add_run(self, by, locality, started, status='succeeded', source=None):
        return self.sql(
            'INSERT INTO core_importrun (data_source_id, locality_id, run_by_id, started_at, finished_at, status, '
            "rows_added, rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) "
            "VALUES (%s, %s, %s, %s, %s, %s, 412, 1208, 3, 0, '', '') RETURNING id",
            [source or self.source, locality, by, started, started, status])[0][0]


class QueueCardTests(HomeCase):
    def waiting(self, who):
        return self.card(who, 'home-queue')

    def test_counts_what_the_review_queue_shows_for_each_role(self):
        for who, count in (('sam', 1), ('casey', 2), ('kayden', 2)):
            with self.subTest(who=who):
                listed = self.get(who, '/staff/core/observation/', status='provisional')
                self.assertEqual(len(self.col(listed, 'status_badge')), count)
                self.assertRegex(self.waiting(who), rf'\b{count} provisional readings?\b')
        self.assertIn(f'href="{QUEUE}"', self.raw_card('sam', 'home-queue'))

    def test_the_oldest_reading_is_named(self):
        self.sql("UPDATE core_observation SET observed_at = '2024-03-05 18:00+00' WHERE id = %s", [self.obs['almond_P']])
        said = self.waiting('kayden')
        self.assertIn('Oldest: 2024-03-05, Dissolved oxygen at Almond gage', said)
        self.assertNotIn('2024-03-05', self.waiting('sam'))      # not their town

    def test_usgs_provisional_readings_are_not_counted_and_the_card_says_so(self):
        usgs = self.sql("SELECT id FROM core_datasource WHERE name = 'USGS Water Data APIs'")[0][0]
        self.sql('UPDATE core_observation SET data_source_id = %s WHERE id = %s', [usgs, self.obs['alfred_P']])
        said = self.waiting('sam')
        self.assertIn('Nothing is waiting for review.', said)
        self.assertIn('USGS provisional readings aren’t counted', said)
        self.assertNotIn('Oldest:', said)

    def test_names_are_escaped(self):
        self.sql("UPDATE core_site SET name = '<b>x</b>' WHERE id = %s", [self.alfred_site])
        self.assertNotIn('<b>x</b>', self.get('sam').content.decode().split('id="recent-actions-module"')[0])


class StewardCardTests(HomeCase):
    def test_only_stewards_and_admins_get_the_page(self):
        self.assertEqual(self.get(None).status_code, 302)
        self.assertEqual(self.get('jordan').status_code, 403)

    def test_your_towns(self):
        self.assertIn('Town of Alfred', self.card('sam', 'home-towns'))
        self.assertNotIn('Almond', self.card('sam', 'home-towns'))
        self.assertIn('Test County, all its towns', self.card('casey', 'home-towns'))
        self.assertIsNone(self.card('kayden', 'home-towns'))
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.sam])
        self.assertIn('You have no assigned towns', self.card('sam', 'home-towns'))

    def test_latest_import_is_the_newest_one_the_steward_may_see(self):
        self.assertIn('No import runs you can see.', self.card('sam', 'home-import'))
        self.add_run(self.sam, self.alfred, '2026-09-01 10:00+00')
        mine = self.add_run(self.sam, self.alfred, '2026-10-27 10:00+00')
        self.add_run(self.casey, self.almond, '2026-11-30 10:00+00')        # newer, but not Sam's to see
        said = self.card('sam', 'home-import')
        for text in ('Test source', 'Alfred', '2026-10-27 06:00 ET', 'Succeeded',
                     '412 added · 1,208 updated · 3 rejected'):
            with self.subTest(text=text):
                self.assertIn(text, said)
        self.assertNotIn('2026-11-30', said)
        self.assertIn(f'href="/staff/core/importrun/{mine}/change/"', self.raw_card('sam', 'home-import'))
        self.assertIn('The latest run you can see.', said)

    def test_a_county_run_hidden_from_a_town_steward_is_not_called_missing(self):
        """Every importer covers the whole county, which row-level security shows only to Admins and the county's
        Stewards."""
        self.add_run(self.casey, self.county, '2026-11-20 10:00+00')
        said = self.card('sam', 'home-import')
        self.assertIn('No import runs you can see. Imports cover the whole county, so they’re shown to Admins and the '
                      'county’s Stewards.', said)
        self.assertNotIn('No import runs yet', said)
        self.assertIn('2026-11-20', self.card('casey', 'home-import'))

    def test_no_audit_card_and_no_backup_card(self):
        html = self.get('sam').content.decode()
        self.assertNotIn('home-audit', html)
        self.assertNotIn('ackup', html)


class OnlyTheHomePageTests(HomeCase):
    def test_the_app_pages_have_no_cards_and_run_none_of_their_queries(self):
        """Django's admin/app_index.html extends admin/index.html."""
        for who, path in (('kayden', '/staff/core/'), ('kayden', '/staff/auth/'), ('sam', '/staff/core/')):
            with self.subTest(who=who, path=path), mock.patch('web.templatetags.staff_home.review_queue') as queue:
                html = self.get(who, path).content.decode()
                self.assertNotIn('staff-home', html)
                self.assertNotIn('aria-labelledby="home-', html)
                queue.assert_not_called()
        self.assertIn('aria-labelledby="home-queue"', self.get('kayden').content.decode())


class AdminCardTests(HomeCase):
    def test_the_four_latest_audit_entries(self):
        for n in range(6):
            self.q('kayden', 'UPDATE core_parameter SET plausible_max = %s WHERE id = %s', [30 + n, self.param])
        raw = self.raw_card('kayden', 'home-audit')
        self.assertEqual(len(re.findall(r'<li>', raw)), 4)
        said = ' '.join(re.sub(r'<[^>]+>', ' ', raw).split())
        self.assertIn('kayden', said)
        self.assertIn('update', said)
        self.assertIn('core_parameter', said)
        self.assertIn('href="/staff/core/auditlog/"', raw)
        ids = [int(i) for i in re.findall(r'href="/staff/core/auditlog/(\d+)/change/"', raw)]
        self.assertEqual(ids, sorted(ids, reverse=True))

    def test_no_backup_card(self):
        self.assertNotIn('ackup', self.get('kayden').content.decode())


class ImportCardTests(HomeCase):
    """The card is for Admins and Stewards, and its link is for whoever may use the Run an import page."""
    LINK = 'href="/staff/imports/run/">Run an import</a>'

    def test_the_link_is_for_admins_and_the_countys_steward_only(self):
        for who, shown in (('kayden', 1), ('casey', 1), ('sam', 0)):
            with self.subTest(who=who):
                self.assertEqual(self.raw_card(who, 'home-import').count(self.LINK), shown)
                self.assertEqual(self.get(who).status_code, 200)

    def test_it_follows_the_run_an_import_page(self):
        for who in ('kayden', 'casey', 'sam'):
            with self.subTest(who=who):
                self.assertEqual(self.LINK in self.raw_card(who, 'home-import'), self.get(who, '/staff/imports/run/').status_code == 200)

    def test_a_steward_who_loses_the_county_loses_the_link(self):
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.casey])
        self.assertNotIn(self.LINK, self.raw_card('casey', 'home-import'))

    def test_an_analyst_has_no_card_and_no_page(self):
        self.assertEqual(self.get('jordan').status_code, 403)

    def test_admins_see_the_latest_run_of_any_town_and_no_steward_wording(self):
        self.assertIn('No imports have run yet.', self.card('kayden', 'home-import'))
        run = self.add_run(self.casey, self.almond, '2026-11-30 10:00+00')
        said = self.card('kayden', 'home-import')
        self.assertIn('Almond', said)
        self.assertIn('2026-11-30', said)
        self.assertNotIn('you can see', said)
        self.assertIn(f'href="/staff/core/importrun/{run}/change/"', self.raw_card('kayden', 'home-import'))
