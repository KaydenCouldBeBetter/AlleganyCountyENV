"""S-02 review queue (US-15; docs/session-11-staff-readings.md), through the real staff page as envdb_web."""
import re

from django.db import connections
from django.http import QueryDict
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext

from core.admin_observations import review_queue
from core.models import DataSource

from .base import DB
from .staff_page import StaffPageCase

URL = '/staff/core/observation/'
COLUMNS = ('reading_id', 'site_text', 'town_text', 'measure', 'value_text', 'observed', 'provenance', 'status_badge')


class QueueCase(StaffPageCase):
    url = URL

    def setUp(self):
        super().setUp()
        self.usgs = self.one("SELECT id FROM core_datasource WHERE name = 'USGS Water Data APIs'")
        self.manual = self.one('SELECT id FROM core_datasource WHERE name = %s', [DataSource.MANUAL])
        self.run_id = self.one(
            'INSERT INTO core_importrun (data_source_id, started_at, status, finished_at, rows_added, rows_updated, '
            "rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s, now(), 'succeeded', now(), 0, 0, 0, 0, '', '') "
            'RETURNING id', [self.usgs])

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', '', true)")
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else cur.rowcount

    def one(self, sql, params=()):
        return self.sql(sql, params)[0][0]

    def reading(self, site=None, status='provisional', source=None, value=5, when='2026-10-14 14:20+00', by=None):
        """An imported reading, or one entered by `by`."""
        return self.one(
            'INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, '
            'import_run_id, status, reject_reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id',
            [site or self.alfred_site, self.param, when, value, source or self.usgs, by, None if by else self.run_id,
             status, 'A reason to reject' if status == 'rejected' else ''])

    def listed(self, who='kayden', **params):
        """{reading id: {column: text}} for the rows shown."""
        response = self.get(who, **params)
        self.assertEqual(response.status_code, 200)
        rows = zip(*[self.col(response, name) for name in COLUMNS])
        return {int(row[0]): dict(zip(COLUMNS, row)) for row in rows}

    def ids(self, *names):
        return {self.obs[n] for n in names}


class AccessTests(QueueCase):
    def test_staff_only(self):
        path = f'{URL}{self.obs["alfred_P"]}/change/'
        for page in (URL, path):
            with self.subTest(page=page):
                self.assertEqual(self.get(None, page).status_code, 302)
                self.assertEqual(self.get('jordan', page).status_code, 403)
                for who in ('sam', 'casey', 'kayden'):
                    self.assertEqual(self.get(who, page).status_code, 200)

    def test_nobody_deletes(self):
        path = f'{URL}{self.obs["alfred_P"]}/delete/'
        for who in ('sam', 'kayden'):
            self.assertEqual(self.post(who, path, {'post': 'yes'}).status_code, 403)
            self.assertNotContains(self.get(who), 'delete_selected')
        self.assertTrue(self.sql('SELECT 1 FROM core_observation WHERE id = %s', [self.obs['alfred_P']]))

    def test_the_url_cannot_filter_by_field(self):
        for lookup in ({'entered_by__password__startswith': '!'}, {'reviewed_by__email__startswith': 'k'},
                       {'value__gt': '1'}, {'status__exact': 'rejected'}, {'entered_by': '1'}):
            with self.subTest(lookup=lookup):
                self.assertNotEqual(self.get('kayden', **lookup).status_code, 200)

    def test_a_steward_lists_only_their_towns(self):
        """Row-level security lets any signed-in role read provisional readings everywhere, so the list decides this."""
        self.assertEqual(self.scalar('sam', 'SELECT count(*) FROM core_observation WHERE id = %s', [self.obs['almond_P']]), 1)
        for status in ('provisional', 'validated', 'rejected', 'all'):
            with self.subTest(status=status):
                self.assertEqual({r['town_text'] for r in self.listed('sam', status=status).values()}, {'Alfred'})
                for who in ('casey', 'kayden'):
                    self.assertEqual({r['town_text'] for r in self.listed(who, status=status).values()}, {'Alfred', 'Almond'})

    def test_a_steward_without_towns_lists_nothing(self):
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.sam])
        for status in ('provisional', 'validated', 'rejected', 'all'):
            self.assertEqual(self.listed('sam', status=status), {})
        self.assertContains(self.get('sam'), 'You have no assigned towns yet')
        self.assertNotContains(self.get('sam'), 'The review queue is empty')


class FilterTests(QueueCase):
    def test_it_opens_on_provisional_readings(self):
        self.assertEqual(set(self.listed()), self.ids('alfred_P', 'almond_P'))
        self.assertEqual(set(self.listed(status='provisional')), self.ids('alfred_P', 'almond_P'))
        self.assertEqual(set(self.listed(status='validated')), self.ids('alfred_V', 'almond_V'))
        self.assertEqual(set(self.listed(status='rejected')), self.ids('alfred_R', 'almond_R'))
        self.assertEqual(set(self.listed(status='all')), set(self.obs.values()))
        self.assertEqual(set(self.listed(status='nonsense')), self.ids('alfred_P', 'almond_P'))
        self.assertContains(self.get('kayden'), 'Review queue')
        self.assertNotContains(self.get('kayden', status='all'), '<h1>Review queue')

    def test_usgs_provisional_readings_are_hidden_until_asked_for(self):
        """R1. Only the provisional ones: USGS is still updating those."""
        mine = {status: self.reading(status=status) for status in ('provisional', 'validated', 'rejected')}
        self.assertNotIn(mine['provisional'], self.listed())
        self.assertNotIn(mine['provisional'], self.listed(status='all'))
        self.assertIn(mine['validated'], self.listed(status='validated'))
        self.assertIn(mine['rejected'], self.listed(status='rejected'))
        self.assertTrue({mine['validated'], mine['rejected']} <= set(self.listed(status='all')))
        self.assertEqual(set(self.listed(source='all')), self.ids('alfred_P', 'almond_P') | {mine['provisional']})
        self.assertEqual(set(self.listed(source=self.usgs)), {mine['provisional']})
        self.assertEqual(set(self.listed(source=self.source)), self.ids('alfred_P', 'almond_P'))
        for bad in ('nonsense', '999999999', '9' * 40, '²'):
            with self.subTest(source=bad):
                self.assertNotIn(mine['provisional'], self.listed(source=bad))

    def test_the_page_says_they_are_hidden_and_links_to_them(self):
        self.reading()
        page = self.get('kayden').content.decode()
        self.assertIn('USGS provisional readings are hidden', page)
        self.assertIn('href="?source=all"', page)
        self.assertNotIn('USGS provisional readings are hidden', self.get('kayden', source='all').content.decode())

    def test_showing_them_keeps_the_other_filters(self):
        self.reading()
        page = self.get('kayden', status='all', town=self.alfred, p='1', source='nonsense').content.decode()
        link = re.search(r'<a href="\?([^"]*)">Show them</a>', page).group(1).replace('&amp;', '&')
        self.assertEqual(QueryDict(link).dict(), {'status': 'all', 'town': str(self.alfred), 'source': 'all'})

    def test_an_empty_queue_says_so(self):
        self.sql("UPDATE core_observation SET status = 'validated' WHERE status = 'provisional'")
        self.reading()  # USGS, hidden
        for params in ({}, {'status': 'provisional'}):  # the staff home page links with the status
            page = self.get('kayden', **params).content.decode()
            self.assertIn('The review queue is empty', page)
            self.assertIn('USGS provisional readings are hidden', page)
        self.assertNotIn('The review queue is empty', self.get('kayden', town=self.alfred).content.decode())
        self.assertNotIn('The review queue is empty', self.get('kayden', source='all').content.decode())
        self.assertNotIn('The review queue is empty', self.get('kayden', status='rejected', q='nothing matches').content.decode())

    def test_town_measure_and_date(self):
        self.assertEqual(set(self.listed(town=self.almond)), self.ids('almond_P'))
        self.assertEqual(self.listed('sam', town=self.almond), {})
        self.assertNotIn('Almond', self.get('sam').content.decode().split('id="changelist-filter"', 1)[1].split('</nav>')[0])
        self.assertEqual(set(self.listed(measure=self.param)), self.ids('alfred_P', 'almond_P'))
        old = self.reading(source=self.source, when='2020-05-05 12:00+00')
        self.assertIn(old, self.listed())
        for recent in ('week', 'month', 'year'):
            self.assertEqual(set(self.listed(observed=recent)), self.ids('alfred_P', 'almond_P'))
        # int() itself refuses more than 4,300 digits.
        for params in ({'town': 'x'}, {'town': '9' * 40}, {'town': '9' * 5000}, {'measure': '²'},
                       {'measure': '9' * 5000}, {'observed': 'x'}):
            with self.subTest(params=params):
                self.assertEqual(self.get('kayden', **params).status_code, 200)

    def test_search_by_id_site_or_site_code(self):
        self.assertEqual(set(self.listed(q=str(self.obs['alfred_P']))) & self.ids('alfred_P', 'almond_P'), self.ids('alfred_P'))
        self.assertEqual(set(self.listed(q='almond gage')), self.ids('almond_P'))
        self.assertEqual(set(self.listed(q='A1')), self.ids('alfred_P'))
        self.assertEqual(self.get('kayden', q='\x00').status_code, 200)

    def test_the_oldest_comes_first(self):
        old = self.reading(source=self.source, when='2020-05-05 12:00+00')
        self.assertEqual(list(self.listed())[0], old)


class ColumnTests(QueueCase):
    def test_each_column(self):
        self.sql("INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, 'Sam Okafor', '')", [self.sam])
        # 03:30 UTC on Nov 2 is 10:30 PM on Nov 1 in New York (the clocks went back that morning).
        obs = self.reading(source=self.manual, by=self.sam, value='7.300000', when='2026-11-02 03:30+00')
        self.assertEqual(self.listed()[obs], {
            'reading_id': str(obs), 'site_text': 'Alfred gage', 'town_text': 'Alfred', 'measure': 'Dissolved oxygen',
            'value_text': '7.3 mg/L', 'observed': '2026-11-01 22:30', 'provenance': 'Manual · Sam Okafor',
            'status_badge': 'Provisional'})

    def test_provenance_names_people_and_never_shows_an_email(self):
        self.sql('UPDATE auth_user SET username = email')
        imported = self.reading(source=self.source)
        other = self.reading(source=self.source, by=self.jordan)
        manual = self.reading(source=self.manual, by=self.casey)
        rows = self.listed()
        self.assertEqual(rows[imported]['provenance'], f'Import #{self.run_id}')
        self.assertEqual(rows[other]['provenance'], f'Submitted by User #{self.jordan}')
        self.assertEqual(rows[manual]['provenance'], f'Manual · User #{self.casey}')
        html = self.get('kayden')
        for email in ('jordan@example.org', 'casey@example.org'):
            self.assertNotIn(email, self.rows(html))

    def test_a_corrected_reading_is_marked(self):
        self.q('sam', "UPDATE core_observation SET value = 2.5, correction_reason = 'Lab report shows 2.5' WHERE id = %s",
               [self.obs['alfred_P']])
        rows = self.listed()
        self.assertTrue(rows[self.obs['alfred_P']]['provenance'].endswith(' · corrected'))
        self.assertNotIn('corrected', rows[self.obs['almond_P']]['provenance'])

    def test_a_bound_shows_its_sign(self):
        for code, text in (('<', '&lt; 5 mg/L'), ('>', '&gt; 5 mg/L'), ('e', '5 mg/L')):
            obs = self.reading(source=self.source)
            self.sql('INSERT INTO core_observationqualifier (observation_id, qualifier_id) '
                     'SELECT %s, id FROM core_qualifier WHERE code = %s', [obs, code])
            with self.subTest(code=code):
                self.assertEqual(self.listed()[obs]['value_text'], text)

    def test_names_are_escaped(self):
        self.sql("UPDATE core_site SET name = '<script>x()</script>' WHERE id = %s", [self.alfred_site])
        for path in (URL, f'{URL}{self.obs["alfred_P"]}/change/'):
            html = self.get('kayden', path).content.decode()
            self.assertNotIn('<script>x()', html)
            self.assertIn('&lt;script&gt;x()', html)

    def test_more_readings_do_not_mean_more_queries(self):
        def queries():
            client = self.client_for('sam')
            with CaptureQueriesContext(connections[DB]) as captured:
                self.assertEqual(client.get(URL).status_code, 200)
            return len(captured)

        self.reading(source=self.manual, by=self.sam)
        before = queries()
        for n in range(8):
            obs = self.reading(source=self.manual, by=(self.sam, self.casey, self.kayden)[n % 3])
            self.sql('INSERT INTO core_observationqualifier (observation_id, qualifier_id) '
                     "SELECT %s, id FROM core_qualifier WHERE code = 'e'", [obs])
        self.assertEqual(queries(), before)


class SharedQueueTests(QueueCase):
    """S-01 and S-11 count review_queue(request), so it has to be what the list opens on."""

    def test_it_matches_the_list_for_each_role(self):
        self.reading()                                                      # USGS provisional: hidden
        self.reading(site=self.almond_site, source=self.manual, by=self.casey)
        for who in ('sam', 'casey', 'kayden'):
            with self.subTest(who=who):
                listed = set(self.listed(who))
                self.assertTrue(listed)
                self.assertEqual(self.waiting(who), listed)

    def test_nobody_else_has_one(self):
        for who in ('jordan', 'pat', None):
            with self.subTest(who=who):
                self.assertEqual(self.waiting(who), set())

    def waiting(self, who):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import AnonymousUser
        self.sql('SELECT 1')
        request = RequestFactory().get('/staff/')
        request.user = get_user_model().objects.get(pk=self.users[who]) if who else AnonymousUser()
        self.act_as(who)
        return set(review_queue(request).values_list('pk', flat=True))
