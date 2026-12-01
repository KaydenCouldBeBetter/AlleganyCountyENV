"""A-08 Watchlist (web.watch_views; docs/session-11-watchlist.md): follow and unfollow towns and monitoring sites,
their latest status, and the Follow buttons on the town and site pages. Only your own, by row-level security (0009).

The compare fixture: Alfred has an exceeding chloride brook; Wellsville has one brook. 'Quiet' is added with no
monitoring site, east of Wellsville."""
import re

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client

from tests.security.base import pass_second_step, square

from .base import DB
from .test_analyze_compare import ALFRED, ALMOND, WELLSVILLE, CompareFixture

LIST, FOLLOW = '/watchlist/', '/watchlist/follow/'
QUIET = '9900104000'


class WatchCase(CompareFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cur = cls.cursor()
        cur.execute("INSERT INTO core_locality (name, level, fips, parent_id, boundary) VALUES ('Quiet','town',%s,%s,"
                    f'{square(-107.7, 42.0, -107.6, 42.5)}) RETURNING id', [QUIET, cls.county])
        cls.quiet = cur.fetchone()[0]

    def client_as(self, who):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        client = Client()
        if who:
            user = get_user_model().objects.using(DB).get(pk=self.users[who])
            client.force_login(user)
            pass_second_step(client, user)
        cur.execute('SET LOCAL ROLE envdb_web')
        return client

    def post(self, path, data=None, who='jordan', follow=True):
        return self.client_as(who).post(path, data or {}, follow=follow)

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else cur.rowcount

    def follow(self, target, who='jordan', **extra):
        return self.post(FOLLOW, {'target': target, **extra}, who)

    def watches(self):
        return self.sql('SELECT user_id, locality_id, site_id FROM core_watch ORDER BY id')

    def page(self, who='jordan', path=LIST):
        response = self.get(path, who)
        self.assertEqual(response.status_code, 200)
        return response.content.decode().split('<main', 1)[1].split('</main>', 1)[0]

    def rows(self, who='jordan'):
        """{what is followed: [cells as text]}"""
        found = re.search(r'<tbody>(.*?)</tbody>', self.page(who), re.S)
        rows = {}
        for row in re.findall(r'<tr>(.*?)</tr>', found.group(1) if found else '', re.S):
            cells = [' '.join(re.sub(r'<[^>]+>', ' ', c).split()) for c in re.findall(r'<td[^>]*>(.*?)</td>', row, re.S)]
            name = re.search(r'<strong>(.*?)</strong>', row, re.S).group(1)
            rows[re.sub(r'<[^>]+>', '', name).strip()] = cells
        return rows


class FollowTests(WatchCase):
    def test_only_analysts_and_above(self):
        self.assertEqual(self.get(LIST, None).status_code, 302)
        for who in (None, 'pat'):
            self.follow(f'town-{ALFRED}', who)
        self.assertEqual(self.watches(), [])
        for who in ('jordan', 'sam', 'kayden'):
            self.assertEqual(self.get(LIST, who).status_code, 200)

    def test_only_a_post_follows(self):
        self.assertEqual(self.get(f'{FOLLOW}?target=town-{ALFRED}', 'jordan').status_code, 405)
        self.assertEqual(self.watches(), [])

    def test_follow_a_town_and_a_site_once_each(self):
        response = self.follow(f'town-{ALFRED}')
        self.assertEqual(response.redirect_chain, [(LIST, 302)])
        self.assertIn('Following the Town of Alfred.', response.content.decode())
        self.follow(f'site-{self.alfred_wq}')
        self.assertIn('You already follow', self.follow(f'town-{ALFRED}').content.decode())
        self.assertEqual(self.watches(), [(self.jordan, self.alfred, None), (self.jordan, None, self.alfred_wq)])

    def test_only_towns_of_the_county_and_monitoring_sites(self):
        well = self.sql("SELECT id FROM core_site WHERE name = 'Well A0'")[0][0]
        for target in (f'site-{well}', 'town-99001', 'town-36003', 'site-999999999', 'site-abc', 'nonsense', ''):
            with self.subTest(target=target):
                response = self.follow(target)
                self.assertIn('Choose a town or a monitoring site from the list.', response.content.decode())
        self.assertEqual(self.watches(), [])

    def test_a_nul_in_the_form_is_not_a_server_error(self):
        for target in ('town-\x00', f'town-{ALFRED}\x00', 'site-1\x00', '\x00'):
            with self.subTest(target=repr(target)):
                self.assertIn('Choose a town or a monitoring site from the list.', self.follow(target).content.decode())
        self.assertEqual(self.watches(), [])
        response = self.post(FOLLOW, {'target': f'town-{ALFRED}', 'next': '/towns/\x00'}, follow=False)
        self.assertEqual((response.status_code, response['Location']), (302, LIST))

    def test_it_returns_to_the_page_it_came_from_but_never_off_the_site(self):
        response = self.follow(f'town-{ALFRED}', next=f'/towns/{ALFRED}/')
        self.assertEqual(response.redirect_chain, [(f'/towns/{ALFRED}/', 302)])
        for bad in ('https://example.com/', '//example.com/x'):
            response = self.post(FOLLOW, {'target': f'town-{ALMOND}', 'next': bad}, follow=False)
            self.assertEqual(response['Location'], LIST)

    def test_unfollow_is_your_own_only(self):
        self.follow(f'town-{ALFRED}')
        pk = self.sql('SELECT id FROM core_watch')[0][0]
        path = f'/watchlist/{pk}/unfollow/'
        for who in ('sam', 'kayden'):
            self.assertEqual(self.post(path, who=who).status_code, 404)
            self.assertNotIn('Alfred', ' '.join(self.rows(who)))
        self.assertEqual(self.get(path, 'jordan').status_code, 405)
        self.assertEqual(len(self.watches()), 1)
        self.assertIn('You no longer follow the Town of Alfred.', self.post(path).content.decode())
        self.assertEqual(self.watches(), [])


class ListTests(WatchCase):
    def test_empty_with_a_picker_and_the_notice(self):
        html = self.page()
        self.assertIn('You’re not following anything yet', html)
        self.assertIn('Alerts aren’t switched on yet', html)
        picker = html[html.index('<select'):html.index('</select>')]
        self.assertIn(f'value="town-{ALFRED}"', picker)
        self.assertIn(f'value="site-{self.alfred_wq}"', picker)
        self.assertNotIn('Well A0', picker)

    def test_rows_give_the_latest_status_from_validated_readings(self):
        self.follow(f'town-{ALFRED}')
        self.follow(f'town-{ALMOND}')
        self.follow(f'site-{self.alfred_wq}')
        rows = self.rows()
        self.assertEqual(list(rows), ['Alfred brook', 'Town of Almond', 'Town of Alfred'])   # newest first
        self.assertIn('3 monitoring sites', rows['Town of Alfred'][0])
        # Alfred brook's latest chloride is a non-detect and its latest pH meets; the exceedances are older.
        self.assertIn('Meets standards', rows['Alfred brook'][1])
        self.assertIn('No alerts yet', rows['Alfred brook'][2])
        self.sql("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                 "entered_by_id, status, reject_reason) VALUES (%s, %s, now(), 900, %s, %s, 'provisional', '')",
                 [self.alfred_wq, self.cl, self.source, self.sam])
        self.assertIn('Meets standards', self.rows()['Alfred brook'][1])      # provisional never counts
        self.sql("UPDATE core_observation SET status = 'validated' WHERE value = 900")
        self.assertIn('1 measure exceeds', self.rows()['Alfred brook'][1])
        self.assertIn('1 measure exceeds', self.rows()['Town of Alfred'][1])

    def test_a_town_without_a_site_offers_the_nearest_one(self):
        self.follow(f'town-{QUIET}')
        row = self.rows()['Town of Quiet']
        self.assertIn('no monitoring site', row[0])
        self.assertIn('No site', row[1])
        self.assertIn('No monitoring site, so no alerts', row[2])
        self.assertIn('Wellsville brook', row[2])
        html = self.page()
        self.assertIn(f'name="target" value="site-{self.wells_wq}"', html)
        self.follow(f'site-{self.wells_wq}')
        self.assertNotIn(f'name="target" value="site-{self.wells_wq}"', self.page())

    def test_the_last_alert_is_shown_once_there_is_one(self):
        self.follow(f'town-{ALFRED}')
        self.follow(f'site-{self.alfred_wq}')
        for user in (self.jordan, self.sam):
            self.sql('INSERT INTO core_notification (user_id, observation_id, created_at) VALUES (%s, %s, now())',
                     [user, self.cl_268])
        rows = self.rows()
        self.assertEqual(rows['Alfred brook'][2], '2024-07-01 · xcl')
        self.assertEqual(rows['Town of Alfred'][2], '2024-07-01 · xcl at Alfred brook')

    def test_names_are_escaped(self):
        self.sql("UPDATE core_site SET name = '<b>x</b>' WHERE id = %s", [self.alfred_wq])
        self.follow(f'site-{self.alfred_wq}')
        self.assertNotIn('<b>x</b>', self.page())


class ButtonTests(WatchCase):
    def test_the_town_and_site_pages_offer_follow_to_analysts(self):
        for path, target in ((f'/towns/{ALFRED}/', f'town-{ALFRED}'), (f'/sites/{self.alfred_wq}/', f'site-{self.alfred_wq}')):
            with self.subTest(path=path):
                self.assertNotIn(FOLLOW, self.page(None, path))
                html = self.page('jordan', path)
                self.assertIn(f'action="{FOLLOW}"', html)
                self.assertIn(f'name="target" value="{target}"', html)
                self.assertIn(f'name="next" value="{path}"', html)
                self.follow(target)
                html = self.page('jordan', path)
                self.assertNotIn(f'action="{FOLLOW}"', html)
                self.assertRegex(html, r'action="/watchlist/\d+/unfollow/"')
                self.assertIn('Following', html)
                self.assertIn(f'action="{FOLLOW}"', self.page('sam', path))   # someone else's follow is not yours

    def test_pressure_sites_have_no_button(self):
        well = self.sql("SELECT id FROM core_site WHERE name = 'Well A0'")[0][0]
        self.assertNotIn('/watchlist/', self.page('jordan', f'/sites/{well}/'))

    def test_the_account_menu(self):
        self.assertIn('<a class="ae-dropdown-item" href="/watchlist/">Watchlist</a>',
                      self.get('/', 'jordan').content.decode())
        self.assertNotIn('/watchlist/', self.get('/', None).content.decode())
