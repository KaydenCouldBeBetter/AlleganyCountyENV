"""S-09 Run an import (core/admin_imports.py, US-13; docs/session-11-staff-imports.md): /staff/imports/run/ and each
request's own page. The fixtures: kayden is an Admin, casey the county's Steward, sam a Steward of Alfred only."""
import re
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.db import connections

from core import admin_imports
from core.models import ImportRequest

from .base import DB
from .staff_page import StaffPageCase
from .test_staff_labels import Page

RUN = '/staff/imports/run/'
RUNS = '/staff/core/importrun/'
USGS = 'USGS Water Data APIs'


class ImportPageCase(StaffPageCase):
    url = RUN

    def sql(self, sql, params=()):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', '', true)")
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else cur.rowcount

    def setUp(self):
        super().setUp()
        for who, name in (('casey', 'Casey Lee'), ('kayden', 'Kayden B'), ('sam', 'Sam Okafor')):
            self.sql("INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, %s, '') "
                     'ON CONFLICT (user_id) DO UPDATE SET full_name = EXCLUDED.full_name', [self.users[who], name])

    def ask(self, who='casey', importer='usgs', county=None):
        return self.post(who, RUN, {'importer': importer, 'county': county or self.county})

    def add(self, importer='usgs', who='casey', status='waiting', asked='0 minutes', ended='0 minutes', error='',
            run=None, county=None):
        """A request in any state. `asked` and `ended` are how long ago."""
        started = status != 'waiting'
        return self.sql(
            'INSERT INTO core_importrequest (importer, locality_id, requested_by_id, requested_at, status, started_at, '
            'finished_at, import_run_id, error_message) VALUES (%s, %s, %s, now() - %s::interval, %s, '
            'CASE WHEN %s THEN now() - %s::interval END, CASE WHEN %s THEN now() - %s::interval END, %s, %s) RETURNING id',
            [importer, county or self.county, self.users[who], asked, status, started, asked,
             status in ('succeeded', 'failed'), ended, run, error])[0][0]

    def add_run(self, source=USGS, status='succeeded', finished='2026-11-24 19:02:00+00', counts=(412, 1208, 3, 5880),
                error='', who='casey', locality=None):
        return self.sql(
            'INSERT INTO core_importrun (data_source_id, locality_id, run_by_id, started_at, finished_at, status, rows_added, '
            'rows_updated, rows_rejected, rows_skipped, file_sha256, file_size_bytes, error_message) '
            "SELECT id, %s, %s, %s::timestamptz - interval '98 seconds', %s, %s, %s, %s, %s, %s, 'ab12', 2400000, %s "
            'FROM core_datasource WHERE name = %s RETURNING id',
            [locality or self.county, self.users[who] if who else None, finished, finished, status, *counts, error,
             source])[0][0]

    def show(self, pk, who='casey'):
        return self.get(who, f'/staff/imports/{pk}/')

    @staticmethod
    def text(response):
        html = response.content.decode().split('id="content"', 1)[1]
        return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html))

    def count(self):
        return self.sql('SELECT count(*) FROM core_importrequest')[0][0]


class AccessTests(ImportPageCase):
    def test_admins_and_the_countys_stewards_get_the_form(self):
        for who in ('kayden', 'casey'):
            with self.subTest(who=who):
                page = self.get(who)
                self.assertEqual(page.status_code, 200)
                self.assertContains(page, '<form method="post" novalidate>')

    def test_a_town_steward_is_refused_and_told_why(self):
        for response in (self.get('sam'), self.ask('sam')):
            self.assertEqual(response.status_code, 403)
            self.assertContains(response, 'Only Admins and Stewards assigned the whole county can run imports', status_code=403)
            self.assertNotContains(response, 'name="importer"', status_code=403)
        self.assertEqual(self.count(), 0)

    def test_every_town_is_not_the_county(self):
        for town in (self.almond, self.wellsville):
            self.sql('INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s, %s, now())',
                     [self.sam, town])
        self.assertEqual((self.get('sam').status_code, self.ask('sam').status_code, self.count()), (403, 403, 0))

    def test_nobody_else(self):
        pk = self.add()
        for path in (RUN, f'/staff/imports/{pk}/'):
            with self.subTest(path=path):
                self.assertEqual(self.get('jordan', path).status_code, 403)
                self.assertEqual(self.post('jordan', path, {}).status_code, 403)
                signed_out = self.get(None, path)
                self.assertEqual((signed_out.status_code, signed_out['Location'].split('?')[0]), (302, '/staff/login/'))
                self.assertIn(self.get('pat', path).status_code, (302, 403))

    def test_a_request_page_is_for_those_who_may_see_the_request(self):
        pk = self.add(who='kayden')
        self.assertEqual([self.show(pk, who).status_code for who in ('kayden', 'casey', 'sam')], [200, 200, 404])
        for other in (999999999, 10 ** 30):
            self.assertEqual(self.show(other, 'kayden').status_code, 404)

    def test_a_request_page_only_shows(self):
        pk = self.add()
        self.assertEqual(self.post('casey', f'/staff/imports/{pk}/', {'status': 'failed'}).status_code, 405)

    def test_the_form_needs_its_token(self):
        client = self.client_for('casey')
        client.handler.enforce_csrf_checks = True
        self.assertEqual(client.post(RUN, {'importer': 'usgs', 'county': self.county}).status_code, 403)
        self.assertEqual(self.count(), 0)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"',
                          client.get(RUN).content.decode().split('<form method="post" novalidate>')[1]).group(1)
        self.assertEqual(client.post(RUN, {'importer': 'usgs', 'county': self.county,
                                           'csrfmiddlewaretoken': token}).status_code, 302)


class AskTests(ImportPageCase):
    def test_it_saves_a_waiting_request_and_shows_it(self):
        for who, importer in (('casey', 'usgs'), ('kayden', 'wqp')):
            with self.subTest(who=who):
                response = self.ask(who, importer)
                pk, *saved = self.sql('SELECT id, importer, locality_id, requested_by_id, status, import_run_id '
                                      'FROM core_importrequest ORDER BY id DESC LIMIT 1')[0]
                self.assertEqual(saved, [importer, self.county, self.users[who], 'waiting', None])
                self.assertRedirects(response, f'/staff/imports/{pk}/', fetch_redirect_response=False)

    def test_nothing_else_in_the_post_counts(self):
        self.post('casey', RUN, {'importer': 'usgs', 'county': self.county, 'requested_by': self.kayden,
                                 'requested_by_id': self.kayden, 'status': 'succeeded', 'import_run': 1})
        self.assertEqual(self.sql('SELECT requested_by_id, status, import_run_id FROM core_importrequest'),
                         [(self.casey, 'waiting', None)])

    def test_it_starts_no_import_and_never_uses_the_import_login(self):
        with mock.patch('core.importers.worker.run_request') as run:
            self.ask()  # TestCase also refuses a query on the import alias
        run.assert_not_called()
        self.assertEqual(self.sql('SELECT count(*) FROM core_importrun')[0][0], 0)

    def test_the_choices(self):
        other = self.sql("INSERT INTO core_locality (name, level, fips, boundary) SELECT 'Other County', 'county', '99003', "
                         'ST_Translate(boundary, 5, 0) FROM core_locality WHERE id = %s RETURNING id', [self.county])[0][0]

        def options(who, name):
            select = re.search(rf'<select name="{name}".*?</select>', self.get(who).content.decode(), re.S).group(0)
            return re.findall(r'<option value="([^"]*)"', select)

        self.assertEqual(options('casey', 'importer'), ['', *(code for code, _ in ImportRequest.IMPORTERS)])
        self.assertEqual(options('casey', 'county'), [str(self.county)])
        counties = options('kayden', 'county')
        self.assertIn(str(other), counties)
        self.assertNotIn(str(self.alfred), counties)
        self.assertContains(self.ask('casey', county=other), 'Select a valid choice')
        self.assertEqual(self.count(), 0)

    def test_bad_values_are_form_errors(self):
        for data in ({}, {'importer': 'usgs'}, {'county': self.county}, {'importer': 'air', 'county': self.county},
                     {'importer': 'usgs', 'county': self.alfred}, {'importer': 'usgs', 'county': 'x'},
                     {'importer': 'usgs\x00', 'county': self.county}, {'importer': 'usgs', 'county': '1\x00'},
                     {'importer': 'usgs', 'county': '9' * 5000}):
            with self.subTest(data=str(data)[:60]):
                response = self.post('casey', RUN, data)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="errorlist"')
        self.assertEqual(self.count(), 0)

    def test_try_again_fills_in_the_source(self):
        self.assertContains(self.get('casey', importer='wqp'), '<option value="wqp" selected>')
        for odd in ('air', '<b>', '\x00'):
            self.assertNotContains(self.get('casey', importer=odd), ' selected>Water')

    def test_one_already_waiting_or_running(self):
        for importer, status in (('usgs', 'waiting'), ('wqp', 'running')):
            pk = self.add(importer, who='kayden', status=status)
            with self.subTest(status=status):
                response = self.ask('casey', importer)
                self.assertContains(response, f'already {status}')
                self.assertContains(response, f'<a href="/staff/imports/{pk}/">See its progress</a>')
        self.assertEqual(self.count(), 2)
        self.assertEqual(self.ask('casey', 'dec_wells').status_code, 302)

    def test_two_at_once(self):
        """The check found nothing, but another person's request was saved first: the database refuses the second."""
        pk = self.add(who='kayden')
        real, calls = admin_imports.why_not_now, []

        def first_time_nothing(*args):
            calls.append(args)
            return None if len(calls) == 1 else real(*args)

        with mock.patch.object(admin_imports, 'why_not_now', side_effect=first_time_nothing):
            response = self.ask('casey')
        self.assertEqual((response.status_code, self.count()), (200, 1))
        self.assertContains(response, 'already waiting')
        self.assertContains(response, f'<a href="/staff/imports/{pk}/">See its progress</a>')

    def test_the_database_has_the_last_word(self):
        """Someone who lost the county after the form checked it."""
        with mock.patch.object(admin_imports, 'import_counties', return_value=admin_imports.COUNTIES.all()):
            response = self.ask('sam')
        self.assertContains(response, 'Your role or your assigned towns don’t allow this change')
        self.assertEqual(self.count(), 0)

    def test_another_database_error_stays_an_error(self):
        with (mock.patch.object(admin_imports, 'INSERT', 'SELECT 1/0, %s, %s, %s'),
              self.assertRaisesMessage(Exception, 'division by zero')):
            self.ask()


class WaitTests(ImportPageCase):
    def test_ten_minutes_after_the_last_one_even_if_it_failed(self):
        for importer, status in (('usgs', 'failed'), ('wqp', 'succeeded')):
            run = self.add_run() if status == 'succeeded' else None
            pk = self.add(importer, status=status, asked='30 minutes', ended='9 minutes 50 seconds', run=run)
            with self.subTest(status=status):
                self.assertContains(self.ask('kayden', importer), 'Try again after')
                self.sql("UPDATE core_importrequest SET finished_at = now() - interval '10 minutes 1 second' WHERE id = %s", [pk])
                self.assertEqual(self.ask('kayden', importer).status_code, 302)

    def test_only_that_source_and_county(self):
        self.add('usgs', status='failed', asked='5 minutes', ended='1 minute')
        other = self.sql("INSERT INTO core_locality (name, level, fips, boundary) SELECT 'Other County', 'county', '99003', "
                         'ST_Translate(boundary, 5, 0) FROM core_locality WHERE id = %s RETURNING id', [self.county])[0][0]
        self.assertEqual(self.ask('kayden', 'wqp').status_code, 302)
        self.assertEqual(self.ask('kayden', 'usgs', other).status_code, 302)
        self.assertEqual(self.ask('kayden', 'usgs').status_code, 200)

    def test_a_command_does_not_start_the_wait(self):
        self.sql('UPDATE core_importrun SET finished_at = now() WHERE id = %s', [self.add_run(who=None)])
        self.assertEqual(self.ask().status_code, 302)

    def test_the_time_given_is_eastern_and_never_too_early(self):
        for ended, again in ((datetime(2026, 12, 1, 17, 0, 0, tzinfo=timezone.utc), '12:10 ET'),
                             (datetime(2026, 12, 1, 17, 0, 0, 1, tzinfo=timezone.utc), '12:11 ET'),
                             (datetime(2026, 7, 1, 17, 0, 59, tzinfo=timezone.utc), '13:11 ET')):
            with self.subTest(ended=ended):
                self.assertEqual(admin_imports.again_after(ended), again)


class FormPageTests(ImportPageCase):
    def test_each_sources_last_success(self):
        self.add_run(finished='2026-11-20 12:00:00+00')
        self.add_run(finished='2026-11-24 19:02:00+00')
        self.add_run(finished='2026-11-25 19:02:00+00', status='failed', error='no')
        said = self.text(self.get('casey'))
        self.assertIn('USGS daily values Test County 2026-11-24 14:02', said)
        self.assertIn('DEC spill incidents Test County Never', said)
        self.assertNotIn('2026-11-25', said)

    def test_the_latest_five_requests_by_name(self):
        for n in range(3):
            self.add('usgs', status='failed', asked=f'{n + 3} hours', ended=f'{n + 2} hours', who='kayden')
            self.add('wqp', status='failed', asked=f'{n + 30} hours', ended=f'{n + 29} hours')
        newest = self.add('dec_wells', who='kayden')
        html = self.get('casey').content.decode()
        table = html[html.index('id="recent-requests"'):]
        links = re.findall(r'href="/staff/imports/(\d+)/"', table[:table.index('</table>')])
        self.assertEqual((len(links), links[0]), (5, str(newest)))
        self.assertIn('Kayden B', table)

    def test_no_email_is_shown_to_anyone(self):
        """A username is an email (the fixtures' usernames are 'kayden' and so on, so give them real ones)."""
        self.sql("UPDATE auth_user SET username = username || '@example.org' WHERE id IN (%s, %s)", [self.kayden, self.casey])
        run = self.add_run(who='kayden')
        pk = self.add(status='succeeded', who='kayden', run=run)
        for path in (RUN, f'/staff/imports/{pk}/', RUNS, f'{RUNS}{run}/change/'):
            with self.subTest(path=path):
                said = self.text(self.get('casey', path))
                self.assertIn('Kayden B', said)
                self.assertNotIn('@example.org', said)

    def test_a_steady_number_of_queries(self):
        def queries():
            client, seen = self.client_for('kayden'), []

            def note(execute, *args):
                seen.append(args[0])
                return execute(*args)

            with connections[DB].execute_wrapper(note):
                self.assertEqual(client.get(RUN).status_code, 200)
            return len(seen)

        self.add('usgs', status='failed', asked='3 hours')
        few = queries()
        for n, code in enumerate(('wqp', 'dec_wells', 'dec_spills', 'dec_remediation')):
            self.add(code, status='failed', asked='3 hours', who=('casey', 'kayden')[n % 2])
            self.add_run()
        self.assertEqual(queries(), few)


class RequestPageTests(ImportPageCase):
    def title(self, response):
        return re.search(r'<h1[^>]*>(.*?)</h1>', response.content.decode().split('id="content"')[1]).group(1)

    def test_waiting(self):
        pk = self.add()
        page = self.show(pk)
        said = self.text(page)
        self.assertEqual(self.title(page), 'Import waiting')
        for words in ('USGS daily values', 'Test County', 'by Casey Lee', 'Check again'):
            self.assertIn(words, said)
        self.assertNotIn('may not be running', said)
        self.assertNotIn('http-equiv="refresh"', page.content.decode())

    def test_waiting_with_no_worker(self):
        pk = self.add(asked='2 minutes 1 second')
        self.assertIn('The import worker may not be running. Ask an Admin to start it.', self.text(self.show(pk)))
        self.assertIn('manage.py run_import_requests', self.text(self.show(pk, 'kayden')))
        self.assertNotIn('manage.py', self.text(self.show(pk)))
        self.add('wqp', status='running', asked='1 minute')  # it's busy with another one
        self.assertNotIn('may not be running', self.text(self.show(pk)))

    def test_running(self):
        pk = self.add(status='running', asked='14 minutes')
        page = self.show(pk)
        self.assertEqual(self.title(page), 'Import running')
        self.assertIn('Check again', self.text(page))
        self.assertNotIn('longer than usual', self.text(page))
        self.sql("UPDATE core_importrequest SET started_at = now() - interval '15 minutes 1 second'")
        self.assertIn('longer than usual', self.text(self.show(pk)))

    def test_finished(self):
        run = self.add_run(error='Warning: <b>3</b> value(s) rejected')
        page = self.show(self.add(status='succeeded', run=run))
        said = self.text(page)
        self.assertEqual(self.title(page), 'Import finished')
        for words in ('Added 412 New readings', 'Updated 1,208', 'Rejected 3', 'Skipped 5,880 Readings a person has '
                      'reviewed or corrected', '1 min 38 s', 'ab12', '&lt;b&gt;3&lt;/b&gt; value(s) rejected'):
            self.assertIn(words, said)
        self.assertContains(page, f'href="{RUNS}{run}/change/"')
        self.assertNotIn('Check again', said)
        self.assertNotIn('saved as provisional.', said)  # the mockup's words, which aren't always true

    def test_each_source_says_what_its_counts_mean(self):
        for code, name, words in (('wqp', 'Water Quality Portal', 'New readings'),
                                  ('dec_wells', 'NYS DEC Oil, Gas &amp; Other Regulated Wells', 'New wells'),
                                  ('dec_spills', 'NYS DEC Spill Incidents', 'New spills'),
                                  ('dec_remediation', 'NYS DEC Environmental Remediation Sites', 'New cleanup sites')):
            with self.subTest(importer=code):
                run = self.add_run(name.replace('&amp;', '&'))
                said = self.text(self.show(self.add(code, status='succeeded', run=run)))
                self.assertIn(f'Added 412 {words}', said)
                self.assertIn(name, said)
                self.assertEqual('Skipped' in said, code == 'wqp')  # the DEC importers never skip

    def test_failed(self):
        run = self.add_run(status='failed', counts=(0, 0, 0, 0), error='UsgsError: <script>no</script>')
        pk = self.add('usgs', status='failed', run=run, error='UsgsError: <script>no</script>')
        page = self.show(pk)
        self.assertEqual(self.title(page), 'Import failed')
        self.assertContains(page, 'role="alert"', count=1)
        self.assertContains(page, 'UsgsError: &lt;script&gt;no&lt;/script&gt;')
        self.assertNotContains(page, '<script>no')
        self.assertContains(page, f'href="{RUN}?importer=usgs"')
        said = self.text(page)
        self.assertIn('Nothing was changed', said)
        self.assertNotIn('Added', said)

    def test_failed_before_there_was_a_run(self):
        page = self.show(self.add(status='failed', error='The import was stopped before it finished. Nothing was changed.'))
        self.assertEqual(self.text(page).count('Nothing was changed'), 1)
        self.assertNotContains(page, RUNS + 'None')

    def test_someone_who_can_no_longer_ask_is_not_offered_it(self):
        pk = self.add(status='failed', error='no')
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.casey])
        page = self.show(pk)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'Try again')


class RunsListTests(ImportPageCase):
    def test_the_button_is_for_those_who_may(self):
        for who, shown in (('kayden', 1), ('casey', 1), ('sam', 0)):
            with self.subTest(who=who):
                self.assertContains(self.get(who, RUNS), f'href="{RUN}"', count=shown)

    def test_who_asked(self):
        self.add_run()
        self.add_run(who=None, finished='2026-11-20 12:00:00+00')
        self.assertEqual(self.col(self.get('kayden', RUNS), 'by'), ['Casey Lee', 'scheduled'])


class LabelTests(ImportPageCase):
    def test_every_field_has_a_name_and_every_description_exists(self):
        for name, response in (('form', self.get('casey')), ('with errors', self.post('casey', RUN, {}))):
            with self.subTest(page=name):
                page = Page(response.content.decode())
                self.assertEqual(len(page.fields), 2)
                self.assertEqual((page.unnamed(), page.dangling()), ([], []))
