"""0033 observation_history (S-06, answer 7; docs/session-11-staff-readings.md): a reading's history from the audit log,
for Admins and for Stewards of its site's town, with names and never an email."""
from django.db import connections

from .base import DB, SecurityTestCase

FIELDS = ('occurred_at', 'user_name', 'db_role', 'action', 'old_value', 'new_value', 'old_status', 'new_status',
          'old_observed_at', 'new_observed_at', 'reject_reason', 'correction_reason', 'flag_id', 'import_run_id')
REASON = 'Lab report shows 2.5 mg/L'


class HistoryCase(SecurityTestCase):
    def history(self, who, obs, role='envdb_web'):
        rows = self.q(who, f"SELECT {', '.join(FIELDS)} FROM public.observation_history(%s)", [obs], role)
        return [dict(zip(FIELDS, row)) for row in rows]

    def name(self, user, full_name):
        self.q(None, "INSERT INTO core_account (user_id, full_name, organization) VALUES (%s, %s, 'Secret organization')",
               [user, full_name], role='envdb_migrator')

    def import_run(self):
        return self.scalar(None, "INSERT INTO core_importrun (data_source_id, started_at, status, finished_at, rows_added, "
                                 "rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) VALUES "
                                 "(%s, now(), 'succeeded', now(), 0, 0, 0, 0, '', '') RETURNING id", [self.source],
                           role='envdb_migrator')

    def owner_entry(self, table, pk, new_row):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("INSERT INTO audit.audit_log (db_role, table_name, row_pk, action, new_row) "
                    "VALUES ('test', %s, %s, 'INSERT', %s)", [table, str(pk), new_row])

    def imported(self, value=21):
        self.run_id = self.import_run()
        return self.scalar(None, 'INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, '
                                 "import_run_id, source_record_id, status, reject_reason) VALUES (%s, %s, '2026-10-14 14:20Z', "
                                 "%s, %s, %s, 'r1', 'provisional', '') RETURNING id",
                           [self.alfred_site, self.param, value, self.source, self.run_id], role='envdb_import')


class WhoTests(HistoryCase):
    def test_admins_and_stewards_of_the_town_and_nobody_else(self):
        allowed = {('kayden', t, s) for t in ('alfred', 'almond') for s in 'PVR'}   # Admin
        allowed |= {('casey', t, s) for t in ('alfred', 'almond') for s in 'PVR'}   # Steward of the county
        allowed |= {('sam', 'alfred', s) for s in 'PVR'}                            # Steward of Alfred
        for who in ('public', 'jordan', 'pat', 'sam', 'casey', 'kayden'):
            for town in ('alfred', 'almond'):
                for status in 'PVR':
                    with self.subTest(who=who, town=town, status=status):
                        rows = self.history(who, self.obs[f'{town}_{status}'])
                        self.assertEqual(bool(rows), (who, town, status) in allowed)

    def test_it_follows_the_site_to_another_town(self):
        obs = self.obs['alfred_V']
        self.q('kayden', 'UPDATE core_site SET location = ST_SetSRID(ST_MakePoint(-107.85, 42.3), 4326) WHERE id = %s',
               [self.alfred_site])  # into Almond
        self.assertEqual(self.history('sam', obs), [])
        self.assertTrue(self.history('casey', obs))

    def test_it_uses_the_readings_latest_site(self):
        """The web role can't move a reading to another site (0032), but the migrator can, and the log shows it."""
        obs = self.obs['alfred_V']
        self.q(None, 'UPDATE core_observation SET site_id = %s WHERE id = %s', [self.almond_site, obs], role='envdb_migrator')
        self.assertEqual(self.history('sam', obs), [])
        self.assertTrue(self.history('casey', obs))

    def test_an_unknown_reading_has_no_history(self):
        for who in ('kayden', 'sam'):
            self.assertEqual(self.history(who, 999999999), [])
            self.assertEqual(self.history(who, None), [])

    def test_only_the_web_role_may_call_it(self):
        for role, allowed in (('envdb_web', True), ('envdb_import', False), ('envdb_readonly', False),
                              ('envdb_backup', False), ('envdb_migrator', False), ('public', False)):
            with self.subTest(role=role):
                self.assertIs(self.scalar(None, "SELECT has_function_privilege(%s, 'public.observation_history(bigint)', "
                                                "'EXECUTE')", [role]), allowed)

    def test_a_steward_still_cannot_read_the_audit_log(self):
        self.assertTrue(self.history('sam', self.obs['alfred_V']))
        self.assertEqual(self.scalar('sam', 'SELECT count(*) FROM audit.audit_log'), 0)


class WhatTests(HistoryCase):
    def test_the_whole_story_oldest_first(self):
        self.name(self.sam, 'Sam Okafor')
        obs = self.imported()
        flag = self.scalar(None, "INSERT INTO core_observationqualifier (observation_id, qualifier_id) SELECT %s, id FROM "
                                 "core_qualifier WHERE code = 'e' RETURNING qualifier_id", [obs], role='envdb_import')
        self.q(None, 'DELETE FROM core_observationqualifier WHERE observation_id = %s', [obs], role='envdb_import')
        self.q(None, "UPDATE core_observation SET observed_at = '2026-10-14 15:20Z' WHERE id = %s", [obs], role='envdb_import')
        self.q('sam', "UPDATE core_observation SET status = 'rejected', reject_reason = 'Implausible: check the sheet' "
                      'WHERE id = %s', [obs])
        self.q('kayden', "UPDATE core_observation SET status = 'validated', reject_reason = '' WHERE id = %s", [obs])
        self.q('sam', 'UPDATE core_observation SET value = 2.5, correction_reason = %s WHERE id = %s', [REASON, obs])
        rows = self.history('sam', obs)
        self.assertEqual([(r['action'], r['user_name'], r['db_role']) for r in rows], [
            ('INSERT', None, 'envdb_import'), ('FLAG_ADDED', None, 'envdb_import'), ('FLAG_REMOVED', None, 'envdb_import'),
            ('UPDATE', None, 'envdb_import'), ('UPDATE', 'Sam Okafor', 'envdb_web'),
            ('UPDATE', f'User #{self.kayden}', 'envdb_web'), ('UPDATE', 'Sam Okafor', 'envdb_web')])
        created, added, removed, moved, rejected, validated, corrected = rows
        self.assertEqual([(r['reject_reason'], r['correction_reason']) for r in rows[:4]], [(None, None)] * 4)
        self.assertEqual((created['old_value'], float(created['new_value']), created['new_status'], created['import_run_id']),
                         (None, 21.0, 'provisional', self.run_id))
        self.assertEqual((added['flag_id'], removed['flag_id'], added['new_value']), (flag, flag, None))
        self.assertEqual((moved['new_observed_at'] - moved['old_observed_at']).total_seconds(), 3600)
        self.assertEqual((rejected['old_status'], rejected['new_status'], rejected['reject_reason']),
                         ('provisional', 'rejected', 'Implausible: check the sheet'))
        self.assertEqual((validated['old_status'], validated['new_status'], validated['reject_reason']),
                         ('rejected', 'validated', None))
        self.assertEqual((float(corrected['old_value']), float(corrected['new_value']), corrected['correction_reason']),
                         (21.0, 2.5, REASON))

    def test_a_reason_shows_only_on_the_change_it_explains(self):
        obs = self.obs['alfred_P']
        self.q('sam', 'UPDATE core_observation SET value = 2.5, correction_reason = %s WHERE id = %s', [REASON, obs])
        self.q('sam', "UPDATE core_observation SET status = 'rejected', reject_reason = 'A reason to reject' WHERE id = %s", [obs])
        self.q('sam', "UPDATE core_observation SET value = 2.6, correction_reason = 'Read the sheet again' WHERE id = %s", [obs])
        self.assertEqual([(r['reject_reason'], r['correction_reason']) for r in self.history('sam', obs)[1:]],
                         [(None, REASON), ('A reason to reject', None), (None, 'Read the sheet again')])

    def test_another_readings_changes_are_not_mixed_in(self):
        mine, other = self.obs['alfred_P'], self.obs['alfred_V']
        for obs in (mine, other):
            self.q('sam', "INSERT INTO core_observationqualifier (observation_id, qualifier_id) SELECT %s, id FROM "
                          "core_qualifier WHERE code = 'e'", [obs])
        self.q('sam', 'UPDATE core_observation SET value = 2.5, correction_reason = %s WHERE id = %s', [REASON, other])
        # Entries whose own id is this reading's: a flag on another reading, and a row of another table.
        for table, row in (('core_observationqualifier', f'{{"id": {mine}, "observation_id": {other}, "qualifier_id": 1}}'),
                           ('core_unit', f'{{"id": {mine}}}')):
            self.owner_entry(table, mine, row)
        self.assertEqual([r['action'] for r in self.history('sam', mine)], ['INSERT', 'FLAG_ADDED'])

    def test_no_email_and_nothing_else_about_people(self):
        self.q(None, "UPDATE auth_user SET username = email WHERE id IN (%s, %s)", [self.sam, self.kayden], role='envdb_migrator')
        self.name(self.sam, 'Sam Okafor')
        obs = self.obs['alfred_P']
        for who in ('sam', 'kayden'):
            self.q(who, 'UPDATE core_observation SET value = %s, correction_reason = %s WHERE id = %s',
                   [2 if who == 'sam' else 3, f'{REASON} by {who}', obs])
        for reader in ('sam', 'kayden'):
            text = str(self.q(reader, 'SELECT h::text FROM public.observation_history(%s) h', [obs]))
            self.assertIn('Sam Okafor', text)
            self.assertIn(f'User #{self.kayden}', text)
            self.assertNotIn('@', text)
            self.assertNotIn('Secret organization', text)


class DefinerTests(HistoryCase):
    def test_the_definer_gained_nothing_on_readings(self):
        """series_last_reported (the Live badge) relies on this one policy to leave out rejected readings."""
        self.assertEqual(self.q(None, "SELECT policyname, qual FROM pg_policies WHERE tablename = 'core_observation' "
                                      "AND 'envdb_definer' = ANY (roles)"),
                         [('definer_last_reported', "((status)::text <> 'rejected'::text)")])

    def test_rejected_readings_still_do_not_make_a_site_look_live(self):
        site = self.scalar(None, "INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, "
                                 "water_class_citation, location) VALUES ('Quiet gage', 'stream_gage', %s, 'Q1', '', "
                                 'ST_SetSRID(ST_MakePoint(-107.95, 42.3), 4326)) RETURNING id', [self.source],
                           role='envdb_migrator')
        obs = self.scalar('sam', 'INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, '
                                 "entered_by_id, status, reject_reason) VALUES (%s, %s, now(), 5, %s, %s, 'provisional', '') "
                                 'RETURNING id', [site, self.param, self.source, self.sam])
        live = 'SELECT count(*) FROM public.series_last_reported(ARRAY[%s]::bigint[])'
        self.assertEqual(self.scalar('public', live, [site]), 1)
        self.q('sam', "UPDATE core_observation SET status = 'rejected', reject_reason = 'A reason to reject' WHERE id = %s", [obs])
        self.assertTrue(self.history('sam', obs))
        self.assertEqual(self.scalar('public', live, [site]), 0)

    def test_what_the_definer_may_read(self):
        def columns(table):
            return {r[0] for r in self.q(None, "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 "
                                               "AND NOT attisdropped AND has_column_privilege('envdb_definer', attrelid, "
                                               "attnum, 'SELECT')", [table])}

        self.assertEqual(columns('core_site'), {'id', 'locality_id'})
        self.assertEqual(columns('core_account'), {'user_id', 'full_name'})
        self.q('kayden', "UPDATE core_parameter SET plausible_max = 30 WHERE id = %s", [self.param])
        tables = {r[0] for r in self.q(None, 'SELECT DISTINCT table_name FROM audit.audit_log', role='envdb_definer')}
        self.assertEqual(tables, {'core_observation'})  # the fixtures added no flags, and core_parameter stays hidden
