from django.db import connections

from .base import DB, SecurityTestCase

INSERT_OBS = ("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, status, reject_reason) "
              "VALUES (%s,%s,now(),%s,%s,%s,%s,%s) RETURNING id")


class ObservationWriteTests(SecurityTestCase):
    def insert(self, who, site, value=5, status='provisional', reason='', role='envdb_web'):
        uid = self.users[who]
        return self.scalar(who, INSERT_OBS, [site, self.param, value, self.source, uid, status, reason], role)

    def test_steward_inserts_in_own_town_only(self):
        self.assertTrue(self.insert('sam', self.alfred_site))
        with self.assertDbError('42501', 'row-level security'):
            self.insert('sam', self.almond_site)

    def test_county_steward_inserts_in_any_town(self):
        self.assertTrue(self.insert('casey', self.alfred_site))
        self.assertTrue(self.insert('casey', self.almond_site))

    def test_admin_inserts_anywhere(self):
        self.assertTrue(self.insert('kayden', self.almond_site))

    def test_analyst_public_and_inactive_admin_cannot_insert(self):
        for who in ('jordan', 'public', 'pat'):
            with self.subTest(user=who), self.assertDbError('42501'):
                self.insert(who, self.alfred_site)

    def test_steward_updates_in_own_town_only(self):
        correct = "UPDATE core_observation SET value = 6, correction_reason = 'Field sheet shows 6' WHERE id = %s"
        self.assertEqual(self.q('sam', correct, [self.obs['alfred_P']]), 1)
        # Almond provisional is visible to Sam but not writable: the row is filtered out of the UPDATE.
        self.assertEqual(self.q('sam', correct, [self.obs['almond_P']]), 0)

    def test_steward_cannot_move_observation_to_other_town(self):
        """The web role may not change a reading's site at all (0032), and the policy would still refuse this move."""
        move = "UPDATE core_observation SET site_id = %s WHERE id = %s"
        with self.assertDbError('42501', 'permission denied'):
            self.q('sam', move, [self.almond_site, self.obs['alfred_P']])
        connections[DB].cursor().execute('RESET ROLE')
        connections[DB].cursor().execute('GRANT UPDATE (site_id) ON core_observation TO envdb_web')  # rolled back with the test
        with self.assertDbError('42501', 'row-level security'):
            self.q('sam', move, [self.almond_site, self.obs['alfred_P']])

    def test_analyst_cannot_update_validate_or_reject(self):
        for sql in ("UPDATE core_observation SET value = 6 WHERE id = %s",
                    "UPDATE core_observation SET status = 'validated' WHERE id = %s",
                    "UPDATE core_observation SET status = 'rejected', reject_reason = 'x' WHERE id = %s"):
            self.assertEqual(self.q('jordan', sql, [self.obs['alfred_P']]), 0, sql)
        self.assertEqual(self.scalar('kayden', 'SELECT status FROM core_observation WHERE id = %s', [self.obs['alfred_P']]), 'provisional')

    def test_steward_validates_and_rejects_in_own_town(self):
        self.assertEqual(self.q('sam', "UPDATE core_observation SET status = 'validated' WHERE id = %s", [self.obs['alfred_P']]), 1)
        self.assertEqual(self.q('sam', "UPDATE core_observation SET status = 'rejected', reject_reason = 'spike' WHERE id = %s",
                                [self.obs['alfred_V']]), 1)

    def test_rejected_row_without_reason_refused_by_check(self):
        with self.assertDbError('23514', 'observation_reject_needs_reason'):
            self.q('sam', "UPDATE core_observation SET status = 'rejected' WHERE id = %s", [self.obs['alfred_P']])

    def test_review_is_stamped_with_acting_user(self):
        self.q('sam', "UPDATE core_observation SET status = 'validated' WHERE id = %s", [self.obs['alfred_P']])
        row = self.q('kayden', 'SELECT reviewed_by_id, reviewed_at IS NOT NULL FROM core_observation WHERE id = %s', [self.obs['alfred_P']])[0]
        self.assertEqual(row, (self.sam, True))

    def test_review_stamp_cannot_be_forged(self):
        """The web role may not write it (0032), and the trigger would still replace it."""
        forge = "UPDATE core_observation SET status = 'validated', reviewed_by_id = %s WHERE id = %s"
        with self.assertDbError('42501', 'permission denied'):
            self.q('sam', forge, [self.kayden, self.obs['alfred_P']])
        connections[DB].cursor().execute('RESET ROLE')
        connections[DB].cursor().execute('GRANT UPDATE (reviewed_by_id) ON core_observation TO envdb_web')  # rolled back with the test
        self.q('sam', forge, [self.kayden, self.obs['alfred_P']])
        self.assertEqual(self.scalar('kayden', 'SELECT reviewed_by_id FROM core_observation WHERE id = %s', [self.obs['alfred_P']]), self.sam)

    def test_value_outside_plausible_range_refused(self):
        with self.assertDbError('23514', 'plausible range'):
            self.insert('sam', self.alfred_site, value=500)
        with self.assertDbError('23514', 'plausible range'):
            self.insert('sam', self.alfred_site, value=-1)

    def test_nobody_deletes_observations_through_the_web(self):
        for who in ('kayden', 'sam', 'casey', 'jordan', 'public'):
            with self.subTest(user=who), self.assertDbError('42501', 'permission denied'):
                self.q(who, 'DELETE FROM core_observation WHERE id = %s', [self.obs['alfred_P']])

    def test_validated_observation_undeletable_by_any_role(self):
        """D30. The trigger fires for any role that can reach the row (migrator via its policy, a superuser
        via BYPASSRLS); owner and import are stopped earlier because no policy lets them delete."""
        connections[DB].cursor().execute('RESET ROLE')
        with self.subTest(role='superuser'), self.assertDbError('23001', 'validated observation'):
            connections[DB].cursor().execute('DELETE FROM core_observation WHERE id = %s', [self.obs['alfred_V']])
        with self.subTest(role='envdb_migrator'), self.assertDbError('23001', 'validated observation'):
            self.q('kayden', 'DELETE FROM core_observation WHERE id = %s', [self.obs['alfred_V']], role='envdb_migrator')
        connections[DB].cursor().execute('RESET ROLE')
        connections[DB].cursor().execute('GRANT DELETE ON core_observation TO envdb_import')  # rolled back with the test
        for role in ('envdb_owner', 'envdb_import'):
            with self.subTest(role=role):
                self.assertEqual(self.q('kayden', 'DELETE FROM core_observation WHERE id = %s', [self.obs['alfred_V']], role=role), 0)
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_observation WHERE id = %s', [self.obs['alfred_V']]), 1)

    def test_trigger_guards_only_validated_rows(self):
        """Non-validated rows stay deletable by the migrator (cleanup of a failed load)."""
        n = self.q('kayden', 'DELETE FROM core_observation WHERE id = %s', [self.obs['alfred_P']], role='envdb_migrator')
        self.assertEqual(n, 1)


class ImportRoleTests(SecurityTestCase):
    def run_obs(self):
        return self.scalar(
            'kayden', "INSERT INTO core_importrun (data_source_id, started_at, status, finished_at, rows_added, rows_updated, rows_rejected, rows_skipped, file_sha256, error_message) VALUES (%s, now(), 'succeeded', now(), 0,0,0,0,'','') RETURNING id",
            [self.source], role='envdb_migrator')

    def import_obs(self, status='provisional', record='r1'):
        """Insert an observation the way the importer does (as envdb_import, with a run). Returns its id."""
        run = self.run_obs()
        cur = self.act_as(None, 'envdb_import')
        cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, import_run_id, source_record_id, status, reject_reason) "
                    "VALUES (%s,%s,now(),5,%s,%s,%s,%s,'') RETURNING id", [self.alfred_site, self.param, self.source, run, record, status])
        return cur.fetchone()[0]

    def flag(self, obs_id, role='envdb_import'):
        """Attach the seeded 'e' (estimated) qualifier to an observation. Returns the flag row id."""
        return self.scalar(None, "INSERT INTO core_observationqualifier (observation_id, qualifier_id) "
                                 "SELECT %s, id FROM core_qualifier WHERE code = 'e' RETURNING id", [obs_id], role=role)

    def test_import_inserts_provisional_observations(self):
        self.assertTrue(self.import_obs('provisional'))

    def test_import_inserts_validated_rows(self):
        """D55: a USGS-approved value arrives validated, with no person recorded as reviewer."""
        obs = self.import_obs('validated')
        self.assertEqual(self.q(None, 'SELECT status, reviewed_by_id FROM core_observation WHERE id = %s', [obs],
                                role='envdb_import'), [('validated', None)])

    def test_import_cannot_insert_rejected_rows(self):
        with self.assertDbError('42501', 'row-level security'):
            self.import_obs('rejected')

    def test_import_cannot_insert_without_its_run(self):
        """Provenance: an import always records its run, even when entered_by would satisfy the CHECK."""
        with self.assertDbError('42501', 'row-level security'):
            self.q(None, "INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, status, reject_reason) "
                         "VALUES (%s,%s,now(),5,%s,%s,'validated','')", [self.alfred_site, self.param, self.source, self.kayden], role='envdb_import')

    def test_import_cannot_touch_validated_rows(self):
        """The fixture row was entered and validated by a person (no import run)."""
        self.assertEqual(self.q(None, "UPDATE core_observation SET value = 9 WHERE id = %s", [self.obs['alfred_V']], role='envdb_import'), 0)

    def test_import_updates_rows_it_validated(self):
        """USGS approves a provisional value (P -> A), then revises the approved value."""
        obs = self.import_obs('provisional')
        self.assertEqual(self.q(None, "UPDATE core_observation SET status = 'validated', value = 6 WHERE id = %s", [obs], role='envdb_import'), 1)
        self.assertEqual(self.q(None, "UPDATE core_observation SET value = 7 WHERE id = %s", [obs], role='envdb_import'), 1)
        self.assertEqual(self.q(None, 'SELECT status, value, reviewed_by_id FROM core_observation WHERE id = %s', [obs],
                                role='envdb_import'), [('validated', 7, None)])

    def test_import_cannot_touch_steward_reviewed_rows(self):
        """D54: once a person validates or rejects an imported row, re-runs cannot change it."""
        for status, reason in [('validated', ''), ('rejected', 'stuck sensor')]:
            with self.subTest(status=status):
                obs = self.import_obs('provisional', record=f'r-{status}')
                self.assertEqual(self.q('sam', 'UPDATE core_observation SET status = %s, reject_reason = %s WHERE id = %s',
                                        [status, reason, obs]), 1)
                self.assertEqual(self.q(None, "UPDATE core_observation SET value = 9 WHERE id = %s", [obs], role='envdb_import'), 0)
                self.assertEqual(self.scalar('kayden', 'SELECT value FROM core_observation WHERE id = %s', [obs]), 5)

    def test_import_cannot_reject(self):
        obs = self.import_obs('provisional')
        with self.assertDbError('42501', 'row-level security'):
            self.q(None, "UPDATE core_observation SET status = 'rejected', reject_reason = 'x' WHERE id = %s", [obs], role='envdb_import')

    def test_import_deletes_flags_on_rows_it_may_write(self):
        """D56: when USGS drops a flag (e.g. 'estimated' after approval) the importer removes ours."""
        for status in ('provisional', 'validated'):
            with self.subTest(status=status):
                flag = self.flag(self.import_obs(status, record=f'f-{status}'))
                self.assertEqual(self.q(None, 'DELETE FROM core_observationqualifier WHERE id = %s', [flag], role='envdb_import'), 1)

    def test_import_cannot_flag_or_unflag_reviewed_rows(self):
        flag = self.flag(self.obs['alfred_V'], role='envdb_migrator')
        self.assertEqual(self.q(None, 'DELETE FROM core_observationqualifier WHERE id = %s', [flag], role='envdb_import'), 0)
        with self.assertDbError('42501', 'row-level security'):
            self.flag(self.obs['alfred_V'])

    def test_import_has_no_access_to_users_or_audit(self):
        with self.assertDbError('42501', 'permission denied'):
            self.q(None, 'SELECT count(*) FROM audit.audit_log', role='envdb_import')
        with self.assertDbError('42501', 'permission denied'):
            self.q(None, 'SELECT count(*) FROM core_savedcomparison', role='envdb_import')


class SiteTests(SecurityTestCase):
    def new_site(self, who, lon, lat, sid):
        return self.scalar(who, "INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                                "VALUES ('new','stream_gage',%s,%s,'',ST_SetSRID(ST_MakePoint(%s,%s),4326)) RETURNING locality_id",
                           [self.source, sid, lon, lat])

    def test_trigger_sets_locality_from_geometry(self):
        self.assertEqual(self.scalar('kayden', 'SELECT locality_id FROM core_site WHERE id = %s', [self.alfred_site]), self.alfred)
        self.assertEqual(self.scalar('kayden', 'SELECT locality_id FROM core_site WHERE id = %s', [self.almond_site]), self.almond)

    def test_steward_creates_site_in_own_town(self):
        self.assertEqual(self.new_site('sam', -107.95, 42.3, 'N1'), self.alfred)

    def test_steward_refused_in_other_town_after_trigger_sets_locality(self):
        with self.assertDbError('42501', 'row-level security'):
            self.new_site('sam', -107.85, 42.3, 'N2')

    def test_site_outside_every_town_is_refused_with_clear_message(self):
        with self.assertDbError('23514', 'outside every town'):
            self.new_site('kayden', -76.0, 40.0, 'N3')

    def test_client_cannot_choose_locality(self):
        """A caller-supplied locality_id is overwritten, so a Steward cannot smuggle a site into their town."""
        with self.assertDbError('42501', 'row-level security'):
            self.q('sam', "INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location, locality_id) "
                          "VALUES ('x','stream_gage',%s,'N4','',ST_SetSRID(ST_MakePoint(-107.85,42.3),4326),%s)", [self.source, self.alfred])

    def test_moving_a_site_recomputes_locality(self):
        self.q('kayden', "UPDATE core_site SET location = ST_SetSRID(ST_MakePoint(-107.75,42.3),4326) WHERE id = %s", [self.alfred_site])
        self.assertEqual(self.scalar('kayden', 'SELECT locality_id FROM core_site WHERE id = %s', [self.alfred_site]), self.wellsville)

    def test_steward_cannot_edit_site_in_other_town(self):
        self.assertEqual(self.q('sam', "UPDATE core_site SET name = 'hijack' WHERE id = %s", [self.almond_site]), 0)

    def test_analyst_and_public_cannot_write_sites(self):
        for who in ('jordan', 'public'):
            self.assertEqual(self.q(who, "UPDATE core_site SET name = 'x'"), 0, who)
            with self.assertDbError('42501'):
                self.new_site(who, -107.95, 42.3, 'N5')

    def import_site(self, sid):
        return self.scalar(None, "INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                                 "VALUES ('new','water_quality_site',%s,%s,'',ST_SetSRID(ST_MakePoint(-107.95,42.3),4326)) "
                                 "RETURNING source_site_id", [self.source, sid], role='envdb_import')

    def test_import_saves_the_longest_water_quality_portal_station_id(self):
        """0021 (D72): the longest Allegany station id in the Water Quality Portal is 71 characters."""
        longest = 'CHESAPEAKEMONITORINGCOOP-CMC.CSI.Canacadea Creek at Alfred Station Fire'
        self.assertEqual(len(longest), 71)
        self.assertEqual(self.import_site(longest), longest)

    def test_site_id_longer_than_120_characters_is_refused_not_cut(self):
        self.assertEqual(len(self.import_site('x' * 120)), 120)
        with self.assertDbError('22001', 'character varying(120)'):
            self.import_site('y' * 121)


class ReferenceTableTests(SecurityTestCase):
    def test_only_admin_writes_reference_tables(self):
        stmts = [
            "INSERT INTO core_unit (name, symbol) VALUES ('x','x')",
            "INSERT INTO core_qualifier (code, meaning) VALUES ('zz','test')",
            "INSERT INTO core_waterclass (code, description, citation) VALUES ('ZZ','test','')",
            "INSERT INTO core_datasource (name, attribution, home_url, terms, terms_url) VALUES ('s2','a','','','')",
        ]
        for sql in stmts:
            self.assertEqual(self.q('kayden', sql), 1, sql)
            for who in ('sam', 'casey', 'jordan', 'public', 'pat'):
                with self.subTest(sql=sql, user=who), self.assertDbError('42501'):
                    self.q(who, sql.replace("'x'", "'y'").replace("'zz'", "'zy'").replace("'ZZ'", "'ZY'").replace("'s2'", "'s3'"))

    def test_steward_cannot_edit_standards_or_parameters(self):
        self.assertEqual(self.q('sam', "UPDATE core_parameter SET plausible_max = 1000 WHERE id = %s", [self.param]), 0)
        self.assertEqual(self.q('kayden', "UPDATE core_parameter SET plausible_max = 30 WHERE id = %s", [self.param]), 1)

    def test_localities_writable_only_by_admin(self):
        self.assertEqual(self.q('casey', "UPDATE core_locality SET name = 'x'"), 0)
        self.assertEqual(self.q('kayden', "UPDATE core_locality SET land_area_km2 = 1 WHERE id = %s", [self.alfred]), 1)


class StandardOverlapTests(SecurityTestCase):
    INS = ("INSERT INTO core_standard (parameter_id, comparator, limit_value, compare_statistic, averaging_period, citation, effective_from, effective_to) "
           "VALUES (%s,'min',5,'value','single_sample','t',%s,%s)")

    def test_overlapping_effective_dates_refused(self):
        self.q('kayden', self.INS, [self.param, '2016-01-01', None])
        with self.assertDbError('23P01', 'standard_no_overlap'):
            self.q('kayden', self.INS, [self.param, '2020-01-01', None])

    def test_non_overlapping_accepted(self):
        self.q('kayden', self.INS, [self.param, '2016-01-01', '2019-12-31'])
        self.assertEqual(self.q('kayden', self.INS, [self.param, '2020-01-01', None]), 1)
