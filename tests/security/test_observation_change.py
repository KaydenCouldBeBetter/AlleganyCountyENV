"""S-05 Correct a reading and S-06 its history (US-17; docs/session-11-staff-readings.md), through the real staff pages
as envdb_web."""
import html
import re
from decimal import Decimal
from unittest import mock

from django.db import connections
from django.test.utils import CaptureQueriesContext

from core import admin_observations
from core.admin_observations import ObservationAdmin

from .base import DB
from .test_observation_queue import URL, QueueCase

REASON = 'Lab report shows 2.5 mg/L'


class ChangeCase(QueueCase):
    def path(self, obs, page='change'):
        return f'{URL}{obs}/{page}/'

    def page(self, obs, who='sam', page='change'):
        response = self.get(who, self.path(obs, page))
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.content.decode())

    def form(self, obs, who='sam', **changes):
        page = self.page(obs, who)
        data = {name: value for name in ('value', 'opened')
                for value in re.findall(rf'<input[^>]*name="{name}"[^>]*>', page)
                for value in re.findall(r'value="([^"]*)"', value)}
        return {**data, 'reason': '', **changes}

    def correct(self, obs, value='2.5', reason=REASON, who='sam', **changes):
        return self.post(who, self.path(obs), {**self.form(obs, who), 'value': value, 'reason': reason, **changes})

    def stored(self, obs):
        """(value, reason, corrected by, status, reviewed by)"""
        return self.sql('SELECT value, correction_reason, corrected_by_id, status, reviewed_by_id FROM core_observation '
                        'WHERE id = %s', [obs])[0]

    def assertRefused(self, response, obs, message, value=Decimal('5')):
        self.assertEqual(response.status_code, 200)
        self.assertIn(message, html.unescape(response.content.decode()))
        self.assertEqual(self.stored(obs)[0], value)


class CorrectTests(ChangeCase):
    def test_a_correction_changes_the_value_and_not_the_status(self):
        for name, status in (('alfred_P', 'provisional'), ('alfred_V', 'validated'), ('alfred_R', 'rejected')):
            obs = self.obs[name]
            with self.subTest(status=status):
                before = self.stored(obs)[4]
                self.assertRedirects(self.correct(obs), URL, fetch_redirect_response=False)
                self.assertEqual(self.stored(obs), (Decimal('2.5'), REASON, self.sam, status, before))
        # Answer 6: a corrected validated reading is public at once.
        self.assertEqual(self.scalar('public', 'SELECT value FROM core_observation WHERE id = %s', [self.obs['alfred_V']]),
                         Decimal('2.5'))

    def test_the_reason_box_is_empty_and_the_last_correction_is_shown(self):
        obs = self.obs['alfred_P']
        self.sql("INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, 'Sam Okafor', '')", [self.sam])
        self.correct(obs)
        page = self.page(obs, 'kayden')
        self.assertRegex(page, r'<textarea name="reason"[^>]*>\s*</textarea>')
        self.assertIn(f'“{REASON}”', page)
        self.assertIn('Sam Okafor', page)

    def test_it_needs_a_new_reason(self):
        obs = self.obs['alfred_V']
        for reason in ('', '   ', 'too short', '  too short  '):
            with self.subTest(reason=reason):
                # The form's words, not the database's ("a correction needs a new reason of at least 10 characters").
                self.assertRefused(self.correct(obs, reason=reason), obs, 'Give a reason for the correction')
        self.assertRefused(self.correct(obs, reason='nul \x00 in the middle'), obs, 'Null characters are not allowed.')
        self.assertRefused(self.correct(obs, reason='x' * 501), obs, 'at most 500 characters')
        self.correct(obs)
        response = self.correct(obs, value='2.6', reason=f'  {REASON} ')
        self.assertRefused(response, obs, 'the same as for the last correction', Decimal('2.5'))
        self.assertContains(response, 'value="2.6"')  # what was typed is still there
        self.correct(obs, value='2.6', reason='Read the sheet again')
        self.assertEqual(self.stored(obs)[:2], (Decimal('2.6'), 'Read the sheet again'))

    def test_the_plausible_range_and_bad_numbers(self):
        obs = self.obs['alfred_P']
        for value in ('25.000001', '-1', '2750'):
            self.assertRefused(self.correct(obs, value=value), obs, 'is outside the plausible range for dissolved oxygen')
        for value in ('', 'x', 'NaN', '1e999', '2.1234567', '\x00', '9' * 5000):
            with self.subTest(value=value[:8]):
                self.assertRefused(self.correct(obs, value=value), obs, '')

    def test_saving_without_a_change_writes_nothing(self):
        obs = self.obs['alfred_V']
        count = "SELECT count(*) FROM audit.audit_log WHERE table_name = 'core_observation' AND action = 'UPDATE'"
        before = (self.stored(obs), self.one(count))
        for value in ('5', '5.0', '5.000000'):
            data, client = {**self.form(obs), 'value': value}, self.client_for('sam')
            with CaptureQueriesContext(connections[DB]) as queries:
                self.assertEqual(client.post(self.path(obs), data).status_code, 302)
            self.assertEqual([q['sql'] for q in queries if q['sql'].startswith('UPDATE "core_observation"')], [])
        self.assertRefused(self.correct(obs, value='5.00'), obs, 'The value hasn’t changed')
        self.assertEqual((self.stored(obs), self.one(count)), before)

    def test_fields_the_form_does_not_have_are_ignored(self):
        obs = self.obs['alfred_P']
        read = ('SELECT to_jsonb(o) - ARRAY[\'value\',\'correction_reason\',\'corrected_by_id\',\'corrected_at\'] '
                'FROM core_observation o WHERE id = %s')
        before = self.sql(read, [obs])
        self.correct(obs, status='validated', site=self.almond_site, observed_at='2020-01-01', entered_by=self.kayden,
                     corrected_by=self.kayden, reject_reason='x', parameter='1', flags='<')
        self.assertEqual(self.sql(read, [obs]), before)
        self.assertEqual(self.stored(obs)[:3], (Decimal('2.5'), REASON, self.sam))

    def test_only_two_columns_are_written(self):
        """Someone reviews it while this save is running: the save must not put the old status back."""
        obs, real = self.obs['alfred_P'], ObservationAdmin.save_model

        def save_model(model_admin, request, reading, form, change):
            connections[DB].cursor().execute("UPDATE core_observation SET status = 'rejected', reject_reason = "
                                             "'a colleague' WHERE id = %s", [obs])
            return real(model_admin, request, reading, form, change)

        with mock.patch.object(ObservationAdmin, 'save_model', save_model):
            self.assertEqual(self.correct(obs).status_code, 302)
        self.assertEqual(self.stored(obs)[::3], (Decimal('2.5'), 'rejected'))

    def test_it_says_what_a_correction_does(self):
        imported, hand = self.reading(status='validated'), self.reading(source=self.manual, by=self.sam)
        page = self.page(imported)
        self.assertIn('will no longer be updated by imports from USGS Water Data APIs', page)
        self.assertIn('appears on public pages at once', page)
        page = self.page(hand)
        self.assertNotIn('will no longer be updated by imports', page)
        self.assertNotIn('appears on public pages at once', page)
        self.correct(imported)
        self.assertNotIn('will no longer be updated by imports', self.page(imported))  # already so


class ChangedMeanwhileTests(ChangeCase):
    def test_a_form_opened_before_another_change_is_refused(self):
        changes = {'value': 'value = 6', 'status': "status = 'validated'", 'time': "observed_at = observed_at + interval '1 hour'"}
        for what, change in changes.items():
            obs = self.reading(source=self.source)
            data = self.form(obs)
            self.sql(f'UPDATE core_observation SET {change} WHERE id = %s', [obs])
            with self.subTest(changed=what):
                response = self.post('sam', self.path(obs), {**data, 'value': '2.5', 'reason': REASON})
                self.assertRefused(response, obs, 'Someone else changed this reading, or an import did',
                                   Decimal('6' if what == 'value' else '5'))

    def test_a_flag_changed_meanwhile_counts(self):
        obs = self.reading(source=self.source)
        data = self.form(obs)
        self.sql("INSERT INTO core_observationqualifier (observation_id, qualifier_id) SELECT %s, id FROM core_qualifier "
                 "WHERE code = '<'", [obs])
        self.assertRefused(self.post('sam', self.path(obs), {**data, 'value': '2.5', 'reason': REASON}), obs,
                           'Someone else changed this reading')

    def test_what_was_opened_is_required(self):
        obs = self.obs['alfred_P']
        for opened in ('', 'x', '\x00'):
            with self.subTest(opened=opened):
                self.assertRefused(self.correct(obs, opened=opened), obs, '')

    def test_the_check_uses_what_is_there_after_the_lock(self):
        obs, real = self.reading(source=self.source), admin_observations.lock_readings
        data = self.form(obs)

        def wait(readings):
            cur = connections[DB].cursor()
            cur.execute('RESET ROLE')
            cur.execute("SELECT set_config('app.user_id', '', true)")
            cur.execute('UPDATE core_observation SET value = 6 WHERE id = %s', [obs])
            cur.execute("SELECT set_config('app.user_id', %s, true)", [str(self.sam)])
            cur.execute('SET LOCAL ROLE envdb_web')
            return real(readings)

        with mock.patch('core.admin_observations.lock_readings', wait):
            response = self.post('sam', self.path(obs), {**data, 'value': '2.5', 'reason': REASON})
        self.assertRefused(response, obs, 'Someone else changed this reading', Decimal('6'))


class WhereTests(ChangeCase):
    def test_another_town_is_view_only_and_says_why(self):
        for name in ('almond_P', 'almond_V'):
            obs = self.obs[name]
            page = self.page(obs)
            self.assertIn('at a site in the Town of Almond, which isn’t one of your assigned towns (Alfred)', page)
            for field in ('name="value"', 'name="reason"', 'name="_save"', 'review/validate/', 'review/reject/', '/history/'):
                self.assertNotIn(field, page)
            response = self.post('sam', self.path(obs), {'value': '2.5', 'reason': REASON, 'opened': 'x'})
            self.assertEqual((response.status_code, self.stored(obs)[0]), (403, Decimal('5')))
        # Row-level security hides another town's rejected readings altogether.
        self.assertEqual(self.get('sam', self.path(self.obs['almond_R'])).status_code, 302)

    def test_a_steward_without_towns(self):
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.sam])
        self.assertIn('which isn’t one of your assigned towns (none)', self.page(self.obs['alfred_P']))

    def test_the_county_steward_and_admins_correct_anywhere(self):
        for who, value in (('casey', '2.5'), ('kayden', '2.6')):
            self.assertEqual(self.correct(self.obs['almond_V'], value, f'{REASON} {who}', who).status_code, 302)
            self.assertEqual(self.stored(self.obs['almond_V'])[0], Decimal(value))

    def test_the_database_has_the_last_word(self):
        """If the page's own town check were wrong, the update finds no row, and the form says so."""
        obs = self.obs['almond_V']
        with (mock.patch('core.admin_observations.may_change', lambda request, reading: True),
              mock.patch('core.admin_observations.lock_readings', lambda readings: [obs])):
            response = self.correct(obs)
        self.assertRefused(response, obs, 'Your role or your assigned towns don’t allow this change. Nothing was saved.')
        self.assertContains(response, 'value="2.5"')

    def test_unknown_readings(self):
        for pk in ('999999999', 'x', '9' * 400):
            for page in ('change', 'history'):
                with self.subTest(pk=pk[:9], page=page):
                    self.assertEqual(self.get('kayden', self.path(pk, page)).status_code, 302)

    def test_validate_and_reject_lead_to_the_confirmation_pages(self):
        expected = {'alfred_P': {'validate', 'reject'}, 'alfred_V': {'reject'}, 'alfred_R': {'validate'}}
        for name, actions in expected.items():
            obs = self.obs[name]
            page = self.page(obs)
            with self.subTest(reading=name):
                self.assertEqual(set(re.findall(r'action="/staff/core/observation/review/(\w+)/"', page)), actions)
                for action in actions:
                    response = self.post('sam', f'{URL}review/{action}/', {'ids': obs})
                    self.assertContains(response, f'name="ids" value="{obs}"')
        self.assertEqual(self.stored(self.obs['alfred_P'])[3], 'provisional')


class HistoryTests(ChangeCase):
    def entries(self, obs, who='sam'):
        """[[cell text, ...]] for each row, with struck-through text as ~x~ and bold as *x*."""
        body = re.search(r'<tbody>(.*?)</tbody>', self.page(obs, who, 'history'), re.S).group(1)
        rows = []
        for row in re.findall(r'<tr>(.*?)</tr>', body, re.S):
            cells = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.S)
            rows.append([re.sub(r'<[^>]+>', '', re.sub(r'</?s>', '~', re.sub(r'</?strong>', '*', c))).strip() for c in cells])
        return rows

    def test_the_whole_story_oldest_first(self):
        self.sql("INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, 'Sam Okafor', '')", [self.sam])
        obs = self.reading(value=21)
        self.sql("INSERT INTO core_observationqualifier (observation_id, qualifier_id) SELECT %s, id FROM core_qualifier "
                 "WHERE code = 'e'", [obs])
        self.sql('DELETE FROM core_observationqualifier WHERE observation_id = %s', [obs])
        self.q('sam', "UPDATE core_observation SET status = 'rejected', reject_reason = 'Other: check the sheet' WHERE id = %s", [obs])
        self.q('kayden', "UPDATE core_observation SET status = 'validated', reject_reason = '' WHERE id = %s", [obs])
        self.correct(obs)
        self.sql("UPDATE core_observation SET observed_at = '2026-10-14 15:20+00' WHERE id = %s", [obs])
        entries = self.entries(obs)
        # In these tests everything happens in one transaction, so every entry has the same time.
        when = self.one("SELECT to_char(occurred_at AT TIME ZONE 'America/New_York', 'YYYY-MM-DD HH24:MI') "
                        "FROM audit.audit_log WHERE table_name = 'core_observation' AND row_pk = %s LIMIT 1", [str(obs)])
        self.assertEqual({row[0] for row in entries}, {when})
        self.assertEqual([row[1:] for row in entries], [
            ['System', 'Created', 'Value and status', '', '*21 mg/L · Provisional*', f'Import #{self.run_id}'],
            ['System', 'Flag added', 'Flag', '', '*e: Estimated value*', ''],
            ['System', 'Flag removed', 'Flag', '~e: Estimated value~', '', ''],
            ['Sam Okafor', 'Rejected', 'Status', '~Provisional~', '*Rejected*', 'Other: check the sheet'],
            [f'User #{self.kayden}', 'Validated again', 'Status', '~Rejected~', '*Validated*', ''],
            ['Sam Okafor', 'Corrected', 'Value', '~21 mg/L~', '*2.5 mg/L*', REASON],
            ['System', 'Updated', 'Time observed (ET)', '~2026-10-14 10:20~', '*2026-10-14 11:20*', '']])

    def test_an_import_is_named_as_one(self):
        obs = self.one("SELECT id FROM core_observation WHERE id = %s", [self.reading()])
        self.q(None, "UPDATE core_observation SET value = 6, status = 'validated' WHERE id = %s", [obs], role='envdb_import')
        rows = [row[1:5] for row in self.entries(obs)[1:]]
        self.assertEqual(rows, [['Import', 'Updated', 'Value', '~5 mg/L~'], ['Import', 'Validated', 'Status', '~Provisional~']])

    def test_who_may_see_it(self):
        for who, name, status in ((None, 'alfred_V', 302), ('jordan', 'alfred_V', 403), ('sam', 'alfred_V', 200),
                                  ('sam', 'almond_V', 403), ('sam', 'almond_P', 403), ('casey', 'almond_R', 200),
                                  ('kayden', 'almond_R', 200)):
            with self.subTest(who=who, reading=name):
                self.assertEqual(self.get(who, self.path(self.obs[name], 'history')).status_code, status)

    def test_the_database_decides_what_it_shows(self):
        with mock.patch('core.admin_observations.may_change', lambda request, reading: True):
            page = self.page(self.obs['almond_V'], 'sam', 'history')
        self.assertIn('No changes to show.', page)
        self.assertNotIn('<tbody>', page)

    def test_no_emails_and_everything_is_escaped(self):
        self.sql('UPDATE auth_user SET username = email')
        self.sql("INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, '<b>Sam</b>', '')", [self.sam])
        obs = self.obs['alfred_V']
        self.correct(obs, reason='<script>x()</script>')
        raw = self.get('kayden', self.path(obs, 'history')).content.decode().split('id="content"', 1)[1]
        for text in ('<script>x()', '<b>Sam', 'sam@example.org'):
            self.assertNotIn(text, raw)
        for text in ('&lt;script&gt;x()', '&lt;b&gt;Sam'):
            self.assertIn(text, raw)
