"""USGS loader tests. The loader runs as envdb_import (SET LOCAL ROLE on the superuser connection), so these
tests also prove the import role's grants and policies are enough. A fake client stands in for USGS.

Fixtures sit in the made-up county 99001 (state 99 does not exist), far from Allegany (D48 note)."""
from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import TestCase, override_settings

from core.importers.usgs import DailyValue, Series, UsgsError
from core.importers.usgs_loader import HISTORY_START, import_usgs
from core.models import ImportRun, Locality, Observation, ObservationQualifier, Site

DB = 'superuser'
TODAY = date(2026, 11, 23)


def square(x0, y0, x1, y1):
    return GEOSGeometry(f'MULTIPOLYGON((({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0})))', srid=4326)


GAUGE = Series('ts-gauge', 'USGS-01', 'TEST CREEK AT WEST', 'ST', '00060', 'ft^3/s', date(2026, 11, 22), -107.95, 42.25)
WELL = Series('ts-well', 'USGS-02', 'Local number, Xx-1, at East', 'GW', '72019', 'ft', date(2026, 11, 21), -107.8, 42.25)


def dv(series, day, value, status='Approved', quals=(), unit=None):
    return DailyValue(series.site_id, series.parameter_code, day, value, unit or series.unit, status, tuple(quals))


class FakeClient:
    checksum = 'ab' * 32
    bytes_read = 1234

    def __init__(self, series, values, fail_on=None):
        self.series, self.values, self.fail_on = series, values, fail_on
        self.discovered, self.calls = None, []

    def discover_series(self, state, county, parameter_codes, active_since):
        self.discovered = (state, county, set(parameter_codes), active_since)
        return [s for s in self.series if s.parameter_code in parameter_codes]

    def daily_values(self, series, start, end):
        self.calls.append((series.site_id, start, end))
        if series.site_id == self.fail_on:
            raise UsgsError('USGS did not answer')
        return [v for v in self.values if v.site_id == series.site_id and start <= v.day <= end]


class UsgsLoaderTestCase(TestCase):
    databases = {DB}

    @classmethod
    def setUpTestData(cls):
        connections[DB].cursor().execute('RESET ROLE')
        cls.county = Locality.objects.using(DB).create(name='Test County', level='county', fips='99001',
                                                       boundary=square(-108.0, 42.0, -107.7, 42.5))
        cls.west = Locality.objects.using(DB).create(name='West', level='town', fips='9900101000', parent=cls.county,
                                                     boundary=square(-108.0, 42.0, -107.9, 42.5))
        cls.east = Locality.objects.using(DB).create(name='East', level='town', fips='9900102000', parent=cls.county,
                                                     boundary=square(-107.9, 42.0, -107.7, 42.5))
        steward = get_user_model()(username='sam', email='sam@example.org', password='!')
        steward.save(using=DB)
        cls.steward = steward.pk

    def setUp(self):
        self.as_importer()

    def as_importer(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', '', true)")
        cur.execute('SET LOCAL ROLE envdb_import')

    def tearDown(self):
        connections[DB].cursor().execute('RESET ROLE')

    def run_import(self, client, **options):
        return import_usgs(DB, self.county, client, today=TODAY, **options)

    def review(self, obs, status, reason=''):
        """A Steward validates or rejects, the way the web app does: app.user_id set, the trigger stamps reviewed_by."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', %s, true)", [str(self.steward)])
        cur.execute('UPDATE core_observation SET status = %s, reject_reason = %s WHERE id = %s', [status, reason, obs.pk])
        self.as_importer()

    def correct(self, obs, value, reason='Field sheet shows the decimal point moved'):
        """A Steward corrects the value, the way the web app does."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', %s, true)", [str(self.steward)])
        cur.execute('UPDATE core_observation SET value = %s, correction_reason = %s WHERE id = %s', [value, reason, obs.pk])
        self.as_importer()

    def obs(self, series, day):
        return Observation.objects.using(DB).get(source_record_id=f'{series.site_id}:{series.parameter_code}:00003:{day}')

    def flags(self, obs):
        return set(ObservationQualifier.objects.using(DB).filter(observation=obs).values_list('qualifier__code', flat=True))


class FirstLoadTests(UsgsLoaderTestCase):
    VALUES = [
        dv(GAUGE, date(2016, 1, 4), '642', quals=['ICE']),
        dv(GAUGE, date(2025, 7, 1), '300'),
        dv(GAUGE, date(2026, 11, 17), '51.8', 'Provisional'),
        dv(WELL, date(2026, 11, 20), '-1.75'),
    ]

    def test_runs_as_the_import_role(self):
        """Guard: if this fails, the other tests would prove nothing about the import role's rights."""
        cur = connections[DB].cursor()
        cur.execute('SELECT current_user')
        self.assertEqual(cur.fetchone()[0], 'envdb_import')

    def test_adds_sites_in_the_right_towns(self):
        self.run_import(FakeClient([GAUGE, WELL], self.VALUES))
        sites = {s.source_site_id: s for s in Site.objects.using(DB).all()}
        self.assertEqual((sites['USGS-01'].site_type_id, sites['USGS-01'].locality_id), ('stream_gage', self.west.pk))
        self.assertEqual((sites['USGS-02'].site_type_id, sites['USGS-02'].locality_id), ('groundwater_well', self.east.pk))
        self.assertEqual(sites['USGS-01'].name, 'TEST CREEK AT WEST')

    def test_maps_status_value_and_flags(self):
        self.run_import(FakeClient([GAUGE, WELL], self.VALUES))
        expected = {
            (GAUGE, date(2016, 1, 4)): ('validated', Decimal('642'), {'A', 'Ice'}),
            (GAUGE, date(2026, 11, 17)): ('provisional', Decimal('51.8'), {'P'}),
            (WELL, date(2026, 11, 20)): ('validated', Decimal('-1.75'), {'A'}),
        }
        for (series, day), (status, value, flags) in expected.items():
            with self.subTest(day=day):
                o = self.obs(series, day)
                self.assertEqual((o.status, o.value, self.flags(o), o.reviewed_by_id), (status, value, flags, None))

    def test_observed_at_is_local_midnight_across_daylight_saving(self):
        self.run_import(FakeClient([GAUGE, WELL], self.VALUES))
        self.assertEqual(self.obs(GAUGE, date(2025, 7, 1)).observed_at, datetime(2025, 7, 1, 4, tzinfo=dt_timezone.utc))
        self.assertEqual(self.obs(GAUGE, date(2026, 11, 17)).observed_at, datetime(2026, 11, 17, 5, tzinfo=dt_timezone.utc))

    def test_run_record_has_counts_checksum_and_provenance(self):
        run, result = self.run_import(FakeClient([GAUGE, WELL], self.VALUES))
        run = ImportRun.objects.using(DB).get(pk=run.pk)
        self.assertEqual((run.status, run.rows_added, run.rows_updated, run.rows_skipped, run.rows_rejected),
                         ('succeeded', 4, 0, 0, 0))
        self.assertEqual((run.file_sha256, run.file_size_bytes, run.locality_id, run.run_by_id, run.error_message),
                         (FakeClient.checksum, 1234, self.county.pk, None, ''))
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(set(Observation.objects.using(DB).values_list('import_run_id', flat=True)), {run.pk})

    def test_discovers_by_fips_and_loads_everything_since_2016(self):
        client = FakeClient([GAUGE, WELL], self.VALUES)
        self.run_import(client)
        self.assertEqual(client.discovered, ('99', '001', {'00060', '72019', '00065'}, HISTORY_START))
        self.assertEqual(client.calls, [('USGS-01', HISTORY_START, TODAY), ('USGS-02', HISTORY_START, TODAY)])


class RerunTests(UsgsLoaderTestCase):
    def test_same_data_again_changes_nothing(self):
        values = FirstLoadTests.VALUES
        self.run_import(FakeClient([GAUGE, WELL], values))
        _, result = self.run_import(FakeClient([GAUGE, WELL], values), start=HISTORY_START)
        self.assertEqual((result.added, result.updated, result.unchanged, result.skipped), (0, 0, 4, 0))
        self.assertEqual(Observation.objects.using(DB).count(), 4)
        self.assertEqual(Site.objects.using(DB).count(), 2)

    def test_usgs_approval_validates_and_swaps_flags(self):
        day = date(2026, 11, 17)
        self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '51.8', 'Provisional', ['ESTIMATED'])]))
        run2, result = self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '52.0')]))
        o = self.obs(GAUGE, day)
        self.assertEqual((o.status, o.value, self.flags(o), o.import_run_id), ('validated', Decimal('52'), {'A'}, run2.pk))
        self.assertEqual(result.updated, 1)

    def test_revised_value_on_an_importer_validated_row_is_updated(self):
        day = date(2025, 1, 3)
        self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '463', quals=['ESTIMATED'])]))
        _, result = self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '470', quals=['REVISED'])]), start=day)
        o = self.obs(GAUGE, day)
        self.assertEqual((o.value, self.flags(o), result.updated), (Decimal('470'), {'A', 'R'}, 1))

    def test_a_flag_only_update_keeps_the_original_observations_import_run(self):
        day = date(2026, 11, 17)
        original, _ = self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '51.8', quals=['ESTIMATED'])]))
        _, result = self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '51.8', quals=['REVISED'])]))
        obs = self.obs(GAUGE, day)
        self.assertEqual(self.flags(obs), {'A', 'R'})
        self.assertEqual(obs.import_run_id, original.pk)
        self.assertEqual((result.updated, result.unchanged), (1, 0))

    def test_rows_a_person_reviewed_are_skipped_and_reported(self):
        """D54: human review wins, even when USGS later reports a different number."""
        for status, reason in [('validated', ''), ('rejected', 'stuck sensor')]:
            with self.subTest(status=status):
                day = date(2026, 11, 17) if status == 'validated' else date(2026, 11, 18)
                self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '51.8', 'Provisional')]), start=day, end=day)
                self.review(self.obs(GAUGE, day), status, reason)
                _, result = self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '60')]), start=day, end=day)
                o = self.obs(GAUGE, day)
                self.assertEqual((o.status, o.value, o.reviewed_by_id), (status, Decimal('51.8'), self.steward))
                self.assertEqual((result.skipped, result.updated), (1, 0))
                self.assertIn('kept 51.8, USGS now 60', ' '.join(result.notes))

    def test_a_corrected_value_and_its_flags_are_kept_and_reported(self):
        """0032: a correction doesn't change the status, so before this the next import put the old value back."""
        for day, approval, status, flag in ((date(2026, 11, 17), 'Provisional', 'provisional', 'P'),
                                            (date(2026, 11, 18), 'Approved', 'validated', 'A')):
            with self.subTest(status=status):
                value = dv(GAUGE, day, '281', approval)
                self.run_import(FakeClient([GAUGE], [value]), start=day, end=day)
                self.correct(self.obs(GAUGE, day), '28.1')
                for again in (value, dv(GAUGE, day, '290', quals=['ESTIMATED'])):
                    _, result = self.run_import(FakeClient([GAUGE], [again]), start=day, end=day)
                    o = self.obs(GAUGE, day)
                    self.assertEqual((o.value, o.status, self.flags(o)), (Decimal('28.1'), status, {flag}))
                    self.assertEqual((o.corrected_by_id, o.reviewed_by_id), (self.steward, None))
                    self.assertEqual((result.skipped, result.updated), (1, 0))
                    self.assertIn('kept 28.1, USGS now', ' '.join(result.notes))

    def test_renamed_site_is_updated(self):
        self.run_import(FakeClient([GAUGE], []))
        renamed = Series(**{**GAUGE.__dict__, 'site_name': 'TEST CREEK NEAR WEST'})
        _, result = self.run_import(FakeClient([renamed], []))
        self.assertEqual(Site.objects.using(DB).get(source_site_id='USGS-01').name, 'TEST CREEK NEAR WEST')
        self.assertIn('Site USGS-01: updated name.', result.notes)


class WindowTests(UsgsLoaderTestCase):
    def test_routine_run_reaches_back_to_the_oldest_provisional_value(self):
        self.run_import(FakeClient([GAUGE, WELL], [
            dv(GAUGE, date(2026, 9, 1), '40', 'Provisional'), dv(GAUGE, date(2026, 11, 1), '45', 'Provisional'),
            dv(WELL, date(2026, 11, 1), '3.1')]))
        client = FakeClient([GAUGE, WELL], [])
        self.run_import(client)
        self.assertEqual(client.calls, [('USGS-01', date(2026, 9, 1), TODAY),     # oldest 'P'
                                        ('USGS-02', date(2026, 10, 24), TODAY)])  # nothing provisional: 30 days

    def test_values_a_person_reviewed_or_corrected_do_not_hold_the_window_open(self):
        """They keep their 'P' flag, which the importer may no longer remove, so counting them would make every
        later routine run fetch from that day on, for good."""
        days = [date(2026, 8, 1), date(2026, 8, 2), date(2026, 8, 3), date(2026, 9, 1)]
        self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '40', 'Provisional') for day in days]))
        self.review(self.obs(GAUGE, days[0]), 'validated')
        self.review(self.obs(GAUGE, days[1]), 'rejected', 'stuck sensor')
        self.correct(self.obs(GAUGE, days[2]), '4')
        client = FakeClient([GAUGE], [])
        self.run_import(client)
        self.assertEqual(client.calls, [('USGS-01', days[3], TODAY)])

    def test_explicit_start_and_end_win(self):
        client = FakeClient([GAUGE], [])
        self.run_import(client, start=date(2020, 1, 1), end=date(2020, 12, 31))
        self.assertEqual(client.calls, [('USGS-01', date(2020, 1, 1), date(2020, 12, 31))])
        self.assertEqual(client.discovered[3], date(2020, 1, 1))

    def test_site_filter_limits_the_run_and_reports_unknown_ids(self):
        client = FakeClient([GAUGE, WELL], [dv(WELL, date(2026, 11, 20), '3.0')])
        _, result = self.run_import(client, sites=['USGS-02', 'USGS-99'])
        self.assertEqual([c[0] for c in client.calls], ['USGS-02'])
        self.assertEqual(list(Site.objects.using(DB).values_list('source_site_id', flat=True)), ['USGS-02'])
        self.assertIn('USGS-99: no live daily series found in county 99001.', result.warnings)


class BadDataTests(UsgsLoaderTestCase):
    def test_unusable_values_are_rejected_and_the_rest_load(self):
        day = date(2026, 11, 1)
        values = [
            dv(GAUGE, day, '45.5'),
            dv(GAUGE, day, '46'),                                   # duplicate day
            dv(GAUGE, date(2026, 11, 2), 'abc'),
            dv(GAUGE, date(2026, 11, 3), None),
            dv(GAUGE, date(2026, 11, 4), '-5'),                     # below 0 ft³/s
            dv(GAUGE, date(2026, 11, 5), '12', unit='m^3/s'),
            dv(GAUGE, date(2026, 11, 6), '12', status='Pending'),
            dv(GAUGE, date(2026, 11, 7), 'NaN'),
        ]
        run, result = self.run_import(FakeClient([GAUGE], values))
        self.assertEqual((result.added, result.rejected), (1, 7))
        self.assertEqual(self.obs(GAUGE, day).value, Decimal('45.5'))
        message = ImportRun.objects.using(DB).get(pk=run.pk).error_message
        for fragment in ('duplicate day', 'not a number', 'outside the plausible range 0 to 100000: 2026-11-04',
                         "unit 'm^3/s'", "unknown approval status 'Pending'"):
            self.assertIn(fragment, message)
        self.assertTrue(all(line.startswith('Warning: ') for line in message.splitlines()))

    def test_unknown_qualifier_is_dropped_with_a_warning(self):
        """D57: the value still loads; the run succeeds and names the word."""
        day = date(2026, 11, 1)
        run, result = self.run_import(FakeClient([GAUGE], [dv(GAUGE, day, '45', quals=['ESTIMATED', 'BACKWATER'])]))
        self.assertEqual(self.flags(self.obs(GAUGE, day)), {'A', 'e'})
        run = ImportRun.objects.using(DB).get(pk=run.pk)
        self.assertEqual(run.status, 'succeeded')
        self.assertIn('Unknown USGS qualifier(s) BACKWATER', run.error_message)

    def test_sites_outside_every_town_or_of_unknown_type_are_skipped(self):
        """D60: reported, not fatal; the trigger never sees them."""
        outside = Series(**{**GAUGE.__dict__, 'site_id': 'USGS-03', 'lon': -107.0})
        spring = Series(**{**GAUGE.__dict__, 'site_id': 'USGS-04', 'site_type_code': 'SP'})
        _, result = self.run_import(FakeClient([outside, spring, WELL], [dv(WELL, date(2026, 11, 20), '3.0')]))
        self.assertEqual(list(Site.objects.using(DB).values_list('source_site_id', flat=True)), ['USGS-02'])
        warnings = ' '.join(result.warnings)
        self.assertIn('USGS-03 00060: location (42.25000, -107.00000) is outside every town of Test County', warnings)
        self.assertIn("USGS-04 00060: USGS site type 'SP' is not mapped", warnings)

    def test_a_failure_part_way_changes_nothing_but_records_the_run(self):
        """US-13 / D61: the gauge was written before the well failed; all of it rolls back."""
        client = FakeClient([GAUGE, WELL], [dv(GAUGE, date(2026, 11, 1), '45')], fail_on='USGS-02')
        with self.assertRaises(UsgsError):
            self.run_import(client)
        self.assertEqual((Site.objects.using(DB).count(), Observation.objects.using(DB).count()), (0, 0))
        run = ImportRun.objects.using(DB).get()
        self.assertEqual((run.status, run.error_message, run.rows_added), ('failed', 'UsgsError: USGS did not answer', 0))
        self.assertIsNotNone(run.finished_at)


class CommandTests(UsgsLoaderTestCase):
    """manage.py import_usgs. Values are from 2025 so the default window ('until today') never depends on the clock."""
    VALUES = [dv(GAUGE, date(2025, 1, 3), '463', quals=['ESTIMATED']), dv(GAUGE, date(2025, 1, 4), 'abc')]

    def command(self, *args, client=None, **options):
        self.client = client or FakeClient([GAUGE], self.VALUES)
        out, err = StringIO(), StringIO()
        with mock.patch('core.management.commands.import_usgs.UsgsClient', return_value=self.client) as factory:
            call_command('import_usgs', *args, database=DB, stdout=out, stderr=err, **options)
        self.factory = factory
        return out.getvalue(), err.getvalue()

    def test_imports_and_reports_counts_notes_and_warnings(self):
        out, err = self.command('99001')
        run = ImportRun.objects.using(DB).get()
        self.assertIn(f'Import run #{run.pk} succeeded: 1 added, 0 updated, 0 skipped (reviewed by a person), '
                      '1 rejected, 0 unchanged.', out)
        self.assertIn('Site USGS-01 (TEST CREEK AT WEST): added.', out)
        self.assertIn('Warning: USGS-01 00060: 1 value(s) rejected, not a number', err)
        self.assertEqual(Observation.objects.using(DB).count(), 1)

    @override_settings(USGS_API_KEY='test-key')
    def test_uses_the_configured_api_key(self):
        self.command('99001')
        self.factory.assert_called_once_with('test-key')

    def test_passes_window_and_sites_through(self):
        self.command('99001', '--start', '2025-01-01', '--end', '2025-01-31', '--site', 'USGS-01')
        self.assertEqual(self.client.calls, [('USGS-01', date(2025, 1, 1), date(2025, 1, 31))])

    def test_dry_run_saves_nothing_not_even_the_run(self):
        out, _ = self.command('99001', '--dry-run')
        self.assertIn('Dry run, rolled back: 1 added', out)
        counts = (ImportRun.objects.using(DB).count(), Site.objects.using(DB).count(), Observation.objects.using(DB).count())
        self.assertEqual(counts, (0, 0, 0))

    def test_failure_exits_with_an_error_and_records_the_run(self):
        with self.assertRaisesMessage(CommandError, 'USGS import failed: USGS did not answer'):
            self.command('99001', client=FakeClient([GAUGE], self.VALUES, fail_on='USGS-01'))
        self.assertEqual(ImportRun.objects.using(DB).get().status, 'failed')
        self.assertEqual(Observation.objects.using(DB).count(), 0)

    def test_bad_input_is_refused_before_anything_runs(self):
        cases = [
            (('3600',), {}, '5-digit county FIPS'),
            (('99002',), {}, 'County 99002 is not loaded; run add_locality first.'),
            (('99001', '--start', '2025-02-01', '--end', '2025-01-01'), {}, '--end is before --start'),
            (('99001', '--start', '01/02/2025'), {}, 'not a date in YYYY-MM-DD form'),
        ]
        for args, options, message in cases:
            with self.subTest(args=args), self.assertRaisesMessage(CommandError, message):
                self.command(*args, **options)
        self.assertEqual(ImportRun.objects.using(DB).count(), 0)

    def test_unknown_database_alias_is_refused(self):
        with self.assertRaisesMessage(CommandError, "Unknown database alias 'nope'"):
            call_command('import_usgs', '99001', database='nope', stdout=StringIO())
