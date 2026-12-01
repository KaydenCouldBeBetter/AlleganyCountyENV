"""S-02/S-03 Validate and Reject (US-15; docs/session-11-staff-readings.md), through the real staff pages as envdb_web."""
import html
import re
from unittest import mock

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import connections
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext

from core import admin_observations
from core.admin_observations import ObservationAdmin
from core.models import Observation

from .base import DB
from .test_observation_queue import URL, QueueCase

VALIDATE, REJECT = f'{URL}review/validate/', f'{URL}review/reject/'
DETAILS = 'Logger read high after the site visit'
REASON = {'reason': 'Instrument fault', 'details': DETAILS}


class ReviewCase(QueueCase):
    def choose(self, action, *ids, who='kayden', query='', **extra):
        """Pick readings in the list and run an action: the page that asks first."""
        return self.post(who, f'{URL}{query}', {'action': action, '_selected_action': ids, **extra})

    @staticmethod
    def hidden(response):
        """The confirmation page's hidden fields, as a browser would send them back."""
        data = {}
        for name, value in re.findall(r'<input type="hidden" name="(ids|seen|filters)" value="([^"]*)">',
                                      response.content.decode()):
            data.setdefault(name, []).append(html.unescape(value))
        return data

    def confirm(self, path, response, who='kayden', **extra):
        return self.post(who, path, {**self.hidden(response), 'confirmed': 'yes', **extra})

    def validate(self, *ids, who='kayden'):
        return self.confirm(VALIDATE, self.choose('validate_selected', *ids, who=who), who)

    def reject(self, *ids, who='kayden', **reason):
        return self.confirm(REJECT, self.choose('reject_selected', *ids, who=who), who, **{**REASON, **reason})

    def stored(self, obs):
        """(status, reject reason, reviewer)"""
        return self.sql('SELECT status, reject_reason, reviewed_by_id FROM core_observation WHERE id = %s', [obs])[0]

    def said(self, response):
        return ' '.join(str(m) for m in response.wsgi_request._messages._queued_messages)


class ConfirmationTests(ReviewCase):
    def test_each_action_shows_every_reading_and_changes_nothing_yet(self):
        ids = [self.obs['alfred_P'], self.obs['almond_P']]
        for action, button in (('validate_selected', 'Validate 2 readings'), ('reject_selected', 'Reject 2 readings')):
            with self.subTest(action=action):
                page = self.choose(action, *ids).content.decode()
                for text in ('Alfred gage', 'Almond gage', 'Dissolved oxygen', '5 mg/L', button):
                    self.assertIn(text, page)
                self.assertNotIn('select_across', page)
                self.assertEqual([self.stored(i)[0] for i in ids], ['provisional'] * 2)

    def test_it_says_when_imports_will_stop_updating_a_reading(self):
        """R1, for any import: a reading the importer still owns is out of its reach once reviewed (D54)."""
        note = 'will no longer be updated by imports'
        cases = {self.reading(): True, self.reading(status='validated'): True,  # validated by the import itself
                 self.reading(source=self.manual, by=self.sam): False}
        reviewed = self.reading()
        self.sql('UPDATE core_observation SET status = %s, reject_reason = %s WHERE id = %s', ['rejected', 'x', reviewed])
        cases[reviewed] = False
        for obs, warned in cases.items():
            for action in ('validate_selected', 'reject_selected'):
                page = self.choose(action, obs, query='?status=all&source=all').content.decode()
                if f'name="ids" value="{obs}"' in page:  # not already that status
                    with self.subTest(obs=obs, action=action):
                        self.assertEqual(note in page, warned)

    def test_it_says_when_you_entered_the_reading_yourself(self):
        """R2: allowed, but pointed out."""
        mine, theirs = self.reading(source=self.manual, by=self.sam), self.reading(source=self.manual, by=self.casey)
        self.assertIn('You entered this reading', self.choose('validate_selected', mine, who='sam').content.decode())
        self.assertNotIn('You entered this reading', self.choose('validate_selected', theirs, who='sam').content.decode())
        self.validate(mine, who='sam')
        self.assertEqual(self.stored(mine), ('validated', '', self.sam))

    def test_names_are_escaped(self):
        self.sql("UPDATE core_site SET name = '<script>x()</script>' WHERE id = %s", [self.alfred_site])
        page = self.choose('validate_selected', self.obs['alfred_P']).content.decode()
        self.assertNotIn('<script>x()', page)
        self.assertIn('&lt;script&gt;x()', page)

    def test_a_get_goes_back_to_the_list(self):
        for path in (VALIDATE, REJECT):
            self.assertRedirects(self.get('kayden', path), URL, fetch_redirect_response=False)
        self.assertEqual(self.get('kayden', f'{URL}review/delete/').status_code, 404)


class SaveTests(ReviewCase):
    def test_validating_stamps_the_reviewer_and_makes_it_public(self):
        ids = [self.obs['alfred_P'], self.obs['almond_P']]
        self.assertEqual(self.scalar('public', 'SELECT count(*) FROM core_observation WHERE id = ANY(%s)', [ids]), 0)
        response = self.validate(*ids)
        self.assertRedirects(response, URL, fetch_redirect_response=False)
        self.assertIn('2 readings validated. They now appear on public pages.', self.said(response))
        self.assertEqual([self.stored(i) for i in ids], [('validated', '', self.kayden)] * 2)
        self.assertEqual(self.scalar('public', 'SELECT count(*) FROM core_observation WHERE id = ANY(%s)', [ids]), 2)

    def test_rejecting_saves_the_reason_and_hides_it(self):
        obs = self.obs['alfred_V']
        page = self.choose('reject_selected', obs, query='?status=validated')
        response = self.confirm(REJECT, page, **REASON)
        self.assertIn('1 reading rejected.', self.said(response))
        self.assertEqual(self.stored(obs), ('rejected', f'Instrument fault: {DETAILS}', self.kayden))
        for who in ('public', 'jordan'):
            self.assertEqual(self.scalar(who, 'SELECT count(*) FROM core_observation WHERE id = %s', [obs]), 0)

    def test_a_rejected_reading_can_be_validated_again_and_the_log_keeps_the_reason(self):
        obs = self.obs['alfred_R']
        response = self.confirm(VALIDATE, self.choose('validate_selected', obs, query='?status=rejected'))
        self.assertIn('1 reading validated. It now appears on public pages.', self.said(response))
        self.assertEqual(self.stored(obs), ('validated', '', self.kayden))
        old = self.sql("SELECT old_row ->> 'reject_reason', user_id FROM audit.audit_log WHERE table_name = 'core_observation' "
                       "AND row_pk = %s AND action = 'UPDATE' ORDER BY id DESC LIMIT 1", [str(obs)])[0]
        self.assertEqual(old, ('bad sensor', self.kayden))

    def test_only_the_status_and_reason_change(self):
        obs = self.obs['alfred_P']
        read = 'SELECT to_jsonb(o) - ARRAY[%s] FROM core_observation o WHERE id = %%s' % (
            "'status','reject_reason','reviewed_by_id','reviewed_at'")
        before = self.sql(read, [obs])
        self.validate(obs)
        self.reject_validated(obs)
        self.assertEqual(self.sql(read, [obs]), before)

    def reject_validated(self, obs):
        return self.confirm(REJECT, self.choose('reject_selected', obs, query='?status=validated'), **REASON)

    def test_a_reason_is_a_choice_and_at_least_10_characters(self):
        obs = self.obs['alfred_P']
        for reason, message in (({'reason': ''}, 'Choose a reason for rejecting.'),
                                ({'reason': 'Made up'}, 'Choose a reason for rejecting.'),
                                ({'details': ''}, 'at least 10 characters'), ({'details': '  too short  '}, 'at least 10 characters'),
                                ({'details': 'nul \x00 in the middle'}, 'Null characters are not allowed.'),
                                ({'details': 'x' * 501}, 'at most 500 characters')):
            with self.subTest(reason=reason):
                response = self.reject(obs, **reason)
                self.assertContains(response, message)
                self.assertIn(f'name="ids" value="{obs}"', response.content.decode())  # the readings are still there
                self.assertEqual(self.stored(obs)[0], 'provisional')
        page = self.reject(obs, reason='Duplicate', details='short').content.decode()
        self.assertRegex(page, r'<option value="Duplicate" selected>')
        self.assertIn('>\nshort</textarea>', page)
        self.reject(obs, reason='Other', details='1234567890')
        self.assertEqual(self.stored(obs)[:2], ('rejected', 'Other: 1234567890'))

    def test_it_goes_back_to_the_same_filters_and_nowhere_else(self):
        page = self.choose('validate_selected', self.obs['alfred_P'], query=f'?source=all&town={self.alfred}')
        response = self.confirm(VALIDATE, page)
        self.assertRedirects(response, f'{URL}?source=all&town={self.alfred}', fetch_redirect_response=False)
        page = self.choose('validate_selected', self.obs['almond_P'])
        response = self.confirm(VALIDATE, page, filters='//evil.example/?x=1\r\nSet-Cookie: a=b')
        self.assertEqual(response['Location'], URL)


class ChangedMeanwhileTests(ReviewCase):
    """What is saved must be what the page showed."""

    def changes(self, obs):
        return {
            'value': ('UPDATE core_observation SET value = 6 WHERE id = %s', [obs]),
            'time': ("UPDATE core_observation SET observed_at = observed_at + interval '1 hour' WHERE id = %s", [obs]),
            # Without the status in the snapshot, this would publish a reading a colleague has just rejected.
            'status': ("UPDATE core_observation SET status = 'rejected', reject_reason = 'a colleague' WHERE id = %s", [obs]),
            'flag': ('INSERT INTO core_observationqualifier (observation_id, qualifier_id) '
                     "SELECT %s, id FROM core_qualifier WHERE code = '<'", [obs])}

    def test_any_change_stops_all_of_it(self):
        for what in ('value', 'time', 'status', 'flag'):
            with self.subTest(changed=what):
                changed, other = self.reading(source=self.source), self.reading(source=self.source)
                page = self.choose('validate_selected', changed, other)
                self.sql(*self.changes(changed)[what])
                before = self.stored(changed)
                response = self.confirm(VALIDATE, page)
                self.assertContains(response, f'changed while this page was open: #{changed}.')
                self.assertEqual(self.stored(other), ('provisional', '', None))
                self.assertEqual(self.stored(changed), before)

    def test_the_page_comes_back_with_the_new_value_to_check(self):
        obs, other = self.reading(source=self.source), self.reading(source=self.source)
        page = self.choose('validate_selected', obs, other)
        self.sql('UPDATE core_observation SET value = 6 WHERE id = %s', [obs])
        response = self.confirm(VALIDATE, page)
        self.assertContains(response, f'changed while this page was open: #{obs}.')
        self.assertContains(response, '6 mg/L')
        self.assertRedirects(self.confirm(VALIDATE, response), URL, fetch_redirect_response=False)
        self.assertEqual([self.stored(i)[0] for i in (obs, other)], ['validated'] * 2)

    def test_a_change_that_finishes_while_waiting_for_the_lock_counts(self):
        obs = self.reading(source=self.source)
        page = self.choose('validate_selected', obs)
        real = admin_observations.lock_readings

        def wait(readings):
            cur = connections[DB].cursor()
            cur.execute('RESET ROLE')
            cur.execute("SELECT set_config('app.user_id', '', true)")
            cur.execute('UPDATE core_observation SET value = 6 WHERE id = %s', [obs])
            cur.execute("SELECT set_config('app.user_id', %s, true)", [str(self.kayden)])
            cur.execute('SET LOCAL ROLE envdb_web')
            return real(readings)

        with mock.patch('core.admin_observations.lock_readings', wait):
            self.assertContains(self.confirm(VALIDATE, page), 'changed while this page was open')
        self.assertEqual(self.stored(obs)[0], 'provisional')

    def test_one_reviewed_by_someone_else_is_not_quietly_left_out(self):
        """The list's default filter would drop it, and the rest would be saved without a word."""
        done, other = self.obs['alfred_P'], self.obs['almond_P']
        page = self.choose('reject_selected', done, other)
        self.sql("UPDATE core_observation SET status = 'rejected', reject_reason = 'by someone else' WHERE id = %s", [done])
        response = self.confirm(REJECT, page, **REASON)
        self.assertIn(f'Already rejected: #{done}. Nothing was changed.', self.said(response))
        self.assertEqual((self.stored(other)[0], self.stored(done)[1]), ('provisional', 'by someone else'))

    def test_what_was_seen_is_required(self):
        obs = self.obs['alfred_P']
        page = self.hidden(self.choose('validate_selected', obs))
        for seen in ([], ['x'], page['seen'] + ['x']):
            with self.subTest(seen=seen):
                self.post('kayden', VALIDATE, {'ids': page['ids'], 'seen': seen, 'confirmed': 'yes'})
                self.assertEqual(self.stored(obs)[0], 'provisional')


class WhoTests(ReviewCase):
    def test_only_staff_and_only_in_their_towns(self):
        page = {name: self.hidden(self.choose('validate_selected', self.obs[name])) for name in ('alfred_P', 'almond_P')}
        for who, name, allowed in ((None, 'alfred_P', False), ('jordan', 'alfred_P', False), ('sam', 'almond_P', False),
                                   ('sam', 'alfred_P', True), ('casey', 'almond_P', True)):
            with self.subTest(who=who, reading=name):
                for path, extra in ((REJECT, REASON), (VALIDATE, {})):
                    self.post(who, path, {**page[name], 'confirmed': 'yes', **extra})
                    if allowed:
                        break
                self.assertEqual(self.stored(self.obs[name])[0], 'rejected' if allowed else 'provisional')

    def test_the_page_itself_refuses_anyone_but_staff(self):
        """The staff site turns them away first, so this asks the page directly."""
        for who in ('jordan', 'pat'):
            request = RequestFactory().post(VALIDATE, {'ids': [self.obs['alfred_P']]})
            self.sql('SELECT 1')
            request.user = get_user_model().objects.get(pk=self.users[who])
            self.act_as(who)
            with self.subTest(who=who), self.assertRaises(PermissionDenied):
                admin.site._registry[Observation].review_view(request, 'validate')

    def test_one_reading_in_another_town_stops_all_of_it(self):
        ids = [self.obs['alfred_P'], self.obs['almond_P']]
        data = self.hidden(self.choose('validate_selected', *ids))  # an Admin's page
        for extra in ({}, {'confirmed': 'yes'}):
            response = self.post('sam', VALIDATE, {**data, **extra})
            self.assertRedirects(response, URL, fetch_redirect_response=False)
            self.assertIn('not in your towns', self.said(response))
        self.assertEqual([self.stored(i)[0] for i in ids], ['provisional'] * 2)

    def test_a_town_taken_away_meanwhile_stops_it(self):
        obs = self.obs['alfred_P']
        page = self.choose('validate_selected', obs, who='sam')
        self.sql('DELETE FROM core_stewardassignment WHERE user_id = %s', [self.sam])
        self.confirm(VALIDATE, page, who='sam')
        self.assertEqual(self.stored(obs)[0], 'provisional')

    def test_the_database_has_the_last_word(self):
        """If the page's own town check were wrong, the row lock finds nothing it may change, and all of it stops."""
        ids = [self.obs['alfred_P'], self.obs['almond_P']]
        data = self.hidden(self.choose('validate_selected', *ids))
        with mock.patch('core.admin_observations.staff_readings',
                        lambda request: admin_observations.Observation.objects.all()):
            response = self.post('sam', VALIDATE, {**data, 'confirmed': 'yes'})
        self.assertIn('not in your towns', self.said(response))
        self.assertEqual([self.stored(i)[0] for i in ids], ['provisional'] * 2)


class LimitTests(ReviewCase):
    def test_up_to_200_at_a_time(self):
        self.sql("UPDATE core_observation SET status = 'validated' WHERE status = 'provisional'")
        ids = [self.reading(source=self.source) for _ in range(201)]
        response = self.choose('validate_selected', *ids[:50], select_across='1')
        self.assertIn('Choose up to 200 readings at a time (you chose 201).', self.said(response))
        self.sql("UPDATE core_observation SET status = 'validated' WHERE id = %s", [ids.pop()])
        page = self.choose('validate_selected', *ids[:50], select_across='1')
        self.assertContains(page, 'Validate 200 readings')
        client, data = self.client_for('kayden'), {**self.hidden(page), 'confirmed': 'yes'}
        with CaptureQueriesContext(connections[DB]) as queries:
            self.assertEqual(client.post(VALIDATE, data).status_code, 302)
        self.assertLess(len(queries), 60)
        self.assertEqual({self.stored(i)[0] for i in ids}, {'validated'})

    def test_bad_ids_change_nothing(self):
        good = str(self.obs['alfred_P'])
        for ids in ([], ['x'], ['9' * 5000], ['²'], ['\x00'], [good, 'x'], [good] + [str(n) for n in range(10**9, 10**9 + 200)]):
            with self.subTest(ids=len(ids)):
                response = self.post('kayden', VALIDATE, {'ids': ids, 'confirmed': 'yes'})
                self.assertRedirects(response, URL, fetch_redirect_response=False)
                self.assertEqual(self.stored(self.obs['alfred_P'])[0], 'provisional')

    def test_saving_has_the_limit_too(self):
        ids = [self.reading(source=self.source) for _ in range(201)]
        pages = [self.hidden(self.choose('validate_selected', *part)) for part in (ids[:200], ids[200:])]
        data = {name: pages[0][name] + pages[1][name] for name in ('ids', 'seen')}
        response = self.post('kayden', VALIDATE, {**data, 'confirmed': 'yes'})
        self.assertIn('Choose 1 to 200 readings. Nothing was changed.', self.said(response))
        self.assertEqual({self.stored(i)[0] for i in ids}, {'provisional'})

    def test_saving_fewer_than_shown_undoes_all_of_it(self):
        ids = [self.obs['alfred_P'], self.obs['almond_P']]
        page = self.choose('validate_selected', *ids)
        with mock.patch('core.admin_observations.save_review',
                        lambda readings, **values: readings.filter(pk=ids[0]).update(**values)):
            response = self.confirm(VALIDATE, page)
        self.assertIn('Nothing was changed.', self.said(response))
        self.assertEqual([self.stored(i)[0] for i in ids], ['provisional'] * 2)

    def test_a_refusal_is_a_message_and_undoes_all_of_it(self):
        ids = [self.obs['alfred_P'], self.obs['almond_P']]
        page = self.choose('validate_selected', *ids)
        real = ObservationAdmin.refusal_message

        def after(model_admin, request, error):
            connections[DB].cursor().execute('SELECT 1')  # only a savepoint leaves the request able to do this
            return real(model_admin, request, error)

        def refuse(readings, **values):
            readings.filter(pk=ids[0]).update(**values)
            connections[DB].cursor().execute("UPDATE core_observation SET value = 91, correction_reason = 'long enough a "
                                             "reason' WHERE id = %s", [ids[1]])

        with (mock.patch('core.admin_observations.save_review', refuse),
              mock.patch.object(ObservationAdmin, 'refusal_message', after)):
            response = self.confirm(VALIDATE, page)
        self.assertIn('plausible range', self.said(response))
        self.assertEqual([self.stored(i)[0] for i in ids], ['provisional'] * 2)
