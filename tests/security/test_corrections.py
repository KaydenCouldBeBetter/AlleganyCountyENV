"""0032 (US-14, US-17; docs/session-11-staff-readings.md): what the database says about corrections, what the web role
may change or add, and what readonly may see."""
from .base import SecurityTestCase

REASON = 'Lab report shows 2.5 mg/L'
CORRECT = 'UPDATE core_observation SET value = %s, correction_reason = %s WHERE id = %s'


class CorrectionTests(SecurityTestCase):
    def stamp(self, obs):
        return self.q('kayden', 'SELECT value, correction_reason, corrected_by_id, corrected_at IS NOT NULL, status, '
                                'reviewed_by_id FROM core_observation WHERE id = %s', [obs])[0]

    def test_a_correction_is_stamped_and_changes_neither_status_nor_review(self):
        for code in ('P', 'V', 'R'):
            obs = self.obs[f'alfred_{code}']
            with self.subTest(status=code):
                before = self.stamp(obs)
                self.assertEqual(self.q('sam', CORRECT, [2.5, f'  {REASON}\n', obs]), 1)
                after = self.stamp(obs)
                self.assertEqual((float(after[0]), *after[1:4]), (2.5, REASON, self.sam, True))
                self.assertEqual(after[4:], before[4:])

    def test_it_needs_a_new_reason_of_at_least_10_characters(self):
        obs = self.obs['alfred_V']
        for reason in ('', ' ' * 20, '\t\n' * 10, 'too short', '  too short  '):
            with self.subTest(reason=reason), self.assertDbError('23514', 'a correction needs a new reason'):
                self.q('sam', CORRECT, [2.5, reason, obs])
        with self.assertDbError('23514', 'a correction needs a new reason'):
            self.q('sam', 'UPDATE core_observation SET value = 2.5 WHERE id = %s', [obs])
        self.q('sam', CORRECT, [2.5, REASON, obs])
        with self.assertDbError('23514', 'a correction needs a new reason'):  # the last reason is still on the row
            self.q('sam', 'UPDATE core_observation SET value = 2.6 WHERE id = %s', [obs])
        with self.assertDbError('23514', 'a correction needs a new reason'):
            self.q('sam', CORRECT, [2.6, f' {REASON} ', obs])
        self.assertEqual(self.q('kayden', CORRECT, [2.6, 'Second reading of the sheet', obs]), 1)
        self.assertEqual(self.stamp(obs)[1:3], ('Second reading of the sheet', self.kayden))

    def test_the_limit_is_exactly_10_characters(self):
        with self.assertDbError('23514', 'a correction needs a new reason'):
            self.q('sam', CORRECT, [2.5, '123456789', self.obs['alfred_P']])
        self.assertEqual(self.q('sam', CORRECT, [2.5, '1234567890', self.obs['alfred_P']]), 1)

    def test_the_stamp_cannot_be_changed_without_a_correction(self):
        obs = self.obs['alfred_P']
        self.q('sam', CORRECT, [2.5, REASON, obs])
        before = self.stamp(obs)
        for reason in ('', 'Another reason altogether'):  # the same value: not a correction
            self.q('kayden', CORRECT, [2.5, reason, obs])
            self.assertEqual(self.stamp(obs), before)
        self.q('kayden', "UPDATE core_observation SET status = 'validated', correction_reason = '' WHERE id = %s", [obs])
        self.assertEqual(self.stamp(obs)[:4], before[:4])
        # Even a role that may write the columns: the trigger keeps them.
        self.q(None, "UPDATE core_observation SET correction_reason = '', corrected_by_id = NULL, corrected_at = NULL "
                     "WHERE id = %s", [obs], role='envdb_migrator')
        self.assertEqual(self.stamp(obs)[:4], before[:4])

    def test_a_new_reading_starts_uncorrected(self):
        obs = self.scalar('sam', 'INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, '
                                 'entered_by_id, status, reject_reason, correction_reason, corrected_by_id, corrected_at) '
                                 "VALUES (%s, %s, now(), 5, %s, %s, 'provisional', '', %s, %s, now()) RETURNING id",
                          [self.alfred_site, self.param, self.source, self.sam, REASON, self.kayden])
        self.assertEqual(self.stamp(obs)[1:4], ('', None, False))

    def test_only_those_who_may_change_the_reading(self):
        for who, obs in (('public', 'alfred_V'), ('jordan', 'alfred_V'), ('jordan', 'alfred_P'), ('pat', 'alfred_V'),
                         ('sam', 'almond_V'), ('sam', 'almond_P'), ('sam', 'almond_R')):
            with self.subTest(who=who, obs=obs):
                self.assertEqual(self.q(who, CORRECT, [2.5, REASON, self.obs[obs]]), 0)
        for who in ('casey', 'kayden'):
            self.assertEqual(self.q(who, CORRECT, [2.5 if who == 'casey' else 2.6, f'{REASON} ({who})', self.obs['almond_V']]), 1)

    def test_the_value_must_still_be_plausible(self):
        with self.assertDbError('23514', 'plausible range'):
            self.q('sam', CORRECT, [91, REASON, self.obs['alfred_P']])

    def test_the_audit_log_has_both_values_the_reason_and_who(self):
        obs = self.obs['alfred_V']
        self.q('sam', CORRECT, [2.5, REASON, obs])
        row = self.q('kayden', "SELECT user_id, (old_row->>'value')::numeric, (new_row->>'value')::numeric, "
                               "new_row->>'correction_reason' FROM audit.audit_log WHERE table_name = 'core_observation' "
                               "AND row_pk = %s AND action = 'UPDATE' ORDER BY id DESC LIMIT 1", [str(obs)])[0]
        self.assertEqual((row[0], float(row[1]), float(row[2]), row[3]), (self.sam, 5.0, 2.5, REASON))


class WebColumnTests(SecurityTestCase):
    MAY_CHANGE = {'value', 'status', 'reject_reason', 'correction_reason'}

    def columns(self):
        return {r[0] for r in self.q(None, "SELECT attname FROM pg_attribute WHERE attrelid = 'core_observation'::regclass "
                                           'AND attnum > 0 AND NOT attisdropped')}

    def test_the_web_role_may_update_exactly_four_columns(self):
        may = {c for c in self.columns()
               if self.scalar(None, "SELECT has_column_privilege('envdb_web', 'core_observation', %s, 'UPDATE')", [c])}
        self.assertEqual(may, self.MAY_CHANGE)

    def test_every_other_column_is_refused_even_for_an_admin(self):
        for column in sorted(self.columns() - self.MAY_CHANGE):
            with self.subTest(column=column), self.assertDbError('42501', 'permission denied'):
                self.q('kayden', f'UPDATE core_observation SET {column} = {column} WHERE id = %s', [self.obs['alfred_P']])

    def test_readonly_does_not_see_corrections(self):
        hidden = {c for c in self.columns()
                  if not self.scalar(None, "SELECT has_column_privilege('envdb_readonly', 'core_observation', %s, 'SELECT')", [c])}
        self.assertEqual(hidden, {'correction_reason', 'corrected_by_id', 'corrected_at'})
        self.assertEqual(self.scalar(None, 'SELECT count(value) FROM core_observation', role='envdb_readonly'), 2)
        with self.assertDbError('42501', 'permission denied'):
            self.q(None, 'SELECT correction_reason FROM core_observation', role='envdb_readonly')


class WebInsertTests(SecurityTestCase):
    def insert(self, who, **changes):
        row = {'site_id': self.alfred_site, 'parameter_id': self.param, 'value': 5, 'data_source_id': self.source,
               'entered_by_id': self.users[who], 'status': 'provisional', 'reject_reason': '', 'import_run_id': None,
               'source_record_id': None, **changes}
        return self.q(who, f"INSERT INTO core_observation (observed_at, {', '.join(row)}) "
                           f"VALUES (now(), {', '.join(['%s'] * len(row))})", list(row.values()))

    def test_staff_add_a_provisional_reading_as_themselves(self):
        for who in ('sam', 'casey', 'kayden'):
            with self.subTest(who=who):
                self.assertEqual(self.insert(who), 1)

    def test_anything_else_is_refused_even_for_an_admin(self):
        run = self.scalar('kayden', "INSERT INTO core_importrun (data_source_id, started_at, status, finished_at, rows_added, "
                                    "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) VALUES "
                                    "(%s, now(), 'succeeded', now(), 0, 0, 0, 0, '', '') RETURNING id", [self.source],
                          role='envdb_migrator')
        for who in ('sam', 'kayden'):
            for changes in ({'status': 'validated'}, {'status': 'rejected', 'reject_reason': 'a reason to reject'},
                            {'entered_by_id': self.casey}, {'import_run_id': run},
                            {'import_run_id': run, 'entered_by_id': None}, {'source_record_id': 'x1'}):
                with self.subTest(who=who, changes=changes), self.assertDbError('42501', 'row-level security'):
                    self.insert(who, **changes)


class ImportTests(SecurityTestCase):
    """The loaders skip corrected readings; this is the database refusing them anyway."""

    def setUp(self):
        super().setUp()
        run = self.scalar('kayden', "INSERT INTO core_importrun (data_source_id, started_at, status, finished_at, rows_added, "
                                    "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) VALUES "
                                    "(%s, now(), 'succeeded', now(), 0, 0, 0, 0, '', '') RETURNING id", [self.source],
                          role='envdb_migrator')
        self.imported = {status: self.scalar(
            None, 'INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, import_run_id, '
                  "source_record_id, status, reject_reason) VALUES (%s, %s, now(), 5, %s, %s, %s, %s, '') RETURNING id",
            [self.alfred_site, self.param, self.source, run, f'r-{status}', status], role='envdb_import')
            for status in ('provisional', 'validated')}

    def flag(self, obs, code):
        return self.scalar(None, 'INSERT INTO core_observationqualifier (observation_id, qualifier_id) '
                                 'SELECT %s, id FROM core_qualifier WHERE code = %s RETURNING id', [obs, code],
                           role='envdb_import')

    def test_a_corrected_reading_and_its_flags_are_out_of_reach(self):
        for status, obs in self.imported.items():
            with self.subTest(status=status):
                flag = self.flag(obs, 'e')
                self.q('sam', CORRECT, [2.5, REASON, obs])
                for change in ('value = 5', "status = 'validated'", "status = 'provisional'"):
                    self.assertEqual(self.q(None, f'UPDATE core_observation SET {change} WHERE id = %s', [obs],
                                            role='envdb_import'), 0)
                with self.assertDbError('42501', 'row-level security'):
                    self.flag(obs, 'R')
                self.assertEqual(self.q(None, 'DELETE FROM core_observationqualifier WHERE id = %s', [flag],
                                        role='envdb_import'), 0)

    def test_an_import_still_changes_its_own_readings_without_a_reason_or_a_stamp(self):
        for status, obs in self.imported.items():
            with self.subTest(status=status):
                flag = self.flag(obs, 'e')
                self.assertEqual(self.q(None, 'UPDATE core_observation SET value = 6, correction_reason = %s, '
                                              'corrected_at = now() WHERE id = %s', [REASON, obs], role='envdb_import'), 1)
                self.assertEqual(self.q('kayden', 'SELECT value, correction_reason, corrected_at FROM core_observation '
                                                  'WHERE id = %s', [obs])[0][1:], ('', None))
                self.assertEqual(self.q(None, 'DELETE FROM core_observationqualifier WHERE id = %s', [flag],
                                        role='envdb_import'), 1)
