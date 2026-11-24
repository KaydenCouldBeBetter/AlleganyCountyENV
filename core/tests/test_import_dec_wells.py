"""DEC wells loader and command tests (R5, D63-D64). The loader runs as envdb_import (SET LOCAL ROLE on the
superuser connection), so these tests also prove the import role's grants on core_site and core_welldetail are
enough. A fake client stands in for data.ny.gov.

Fixtures sit in the made-up county 99001 (state 99 does not exist), far from Allegany (D48 note)."""
from dataclasses import replace
from datetime import date
from io import StringIO
from unittest import mock

from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import TestCase

from core.importers.dec_wells import WellRecord
from core.importers.dec_wells_loader import import_dec_wells
from core.importers.socrata import SocrataError
from core.models import ImportRun, Locality, Site, WellDetail

DB = 'superuser'


def square(x0, y0, x1, y1):
    return GEOSGeometry(f'MULTIPOLYGON((({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0})))', srid=4326)


def well(number, status='AC', lon=-107.95, lat=42.25, **fields):
    defaults = dict(name=f'Test {number[-6:-4]}', company='Test Oil Co', well_type='OD', status_date=None,
                    spud_date=date(1981, 6, 2), total_depth_ft=1450, county='Test')
    return WellRecord(api_well_number=number, well_status=status, lat=lat, lon=lon, **{**defaults, **fields})


ACTIVE = well('31003000010000', 'AC')                                     # West
INACTIVE = well('31003000020000', 'IN', lon=-107.8, total_depth_ft=None)  # East
PLUGGED = well('31003000030000', 'PA')


class FakeClient:
    checksum = 'cd' * 32
    bytes_read = 4321

    def __init__(self, records, problems=(), fail=False):
        self.records, self.problems, self.fail = list(records), list(problems), fail
        self.asked = None

    def county_wells(self, county_fips):
        self.asked = county_fips
        if self.fail:
            raise SocrataError('data.ny.gov did not answer')
        return self.records, self.problems


class DecWellsTestCase(TestCase):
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

    def setUp(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', '', true)")
        cur.execute('SET LOCAL ROLE envdb_import')

    def tearDown(self):
        connections[DB].cursor().execute('RESET ROLE')

    def run_import(self, records, **client_options):
        self.client = FakeClient(records, **client_options)
        return import_dec_wells(DB, self.county, self.client)

    def site(self, record):
        return Site.objects.using(DB).select_related('welldetail').get(source_site_id=record.api_well_number)


class FirstLoadTests(DecWellsTestCase):
    def test_runs_as_the_import_role(self):
        """Guard: if this fails, the other tests would prove nothing about the import role's rights."""
        cur = connections[DB].cursor()
        cur.execute('SELECT current_user')
        self.assertEqual(cur.fetchone()[0], 'envdb_import')

    def test_adds_active_and_inactive_wells_in_the_right_towns(self):
        _, result = self.run_import([ACTIVE, INACTIVE, PLUGGED])
        self.assertEqual(self.client.asked, '99001')
        sites = {s.source_site_id: (s.site_type_id, s.locality_id) for s in Site.objects.using(DB).all()}
        self.assertEqual(sites, {ACTIVE.api_well_number: ('oil_gas_well', self.west.pk),
                                 INACTIVE.api_well_number: ('oil_gas_well', self.east.pk)})
        self.assertEqual((result.added, result.updated, result.unchanged, result.rejected), (2, 0, 0, 0))
        self.assertIn('3 DEC rows read; 1 not loaded because their status is not Active or Inactive (D63).', result.notes)

    def test_stores_dec_details(self):
        self.run_import([ACTIVE, INACTIVE])
        site = self.site(ACTIVE)
        d = site.welldetail
        self.assertEqual((site.name, d.api_well_number, d.well_type, d.well_status, d.spud_date, d.total_depth_ft),
                         ('Test 01', '31-003-00001-00-00', 'OD', 'AC', date(1981, 6, 2), 1450))
        self.assertIsNone(self.site(INACTIVE).welldetail.total_depth_ft)

    def test_a_well_without_a_name_is_named_by_its_api_number(self):
        self.run_import([replace(ACTIVE, name='')])
        self.assertEqual(self.site(ACTIVE).name, 'Well 31-003-00001-00-00')

    def test_run_record_has_counts_checksum_and_provenance(self):
        run, _ = self.run_import([ACTIVE, INACTIVE, replace(PLUGGED, lat=None, lon=None, well_status='AC')])
        run.refresh_from_db(using=DB)
        self.assertEqual((run.status, run.rows_added, run.rows_rejected, run.file_sha256, run.file_size_bytes),
                         ('succeeded', 2, 1, 'cd' * 32, 4321))
        self.assertEqual((run.data_source.name, run.locality_id), ('NYS DEC Oil, Gas & Other Regulated Wells', self.county.pk))
        self.assertIn('Warning: 1 well(s) have no location', run.error_message)


class RerunTests(DecWellsTestCase):
    def test_same_data_again_changes_nothing(self):
        self.run_import([ACTIVE, INACTIVE, PLUGGED])
        _, result = self.run_import([ACTIVE, INACTIVE, PLUGGED])
        self.assertEqual((result.added, result.updated, result.unchanged), (0, 0, 2))
        self.assertEqual(Site.objects.using(DB).count(), 2)

    def test_a_loaded_well_that_dec_has_since_plugged_is_updated_not_dropped(self):
        """D64: otherwise it would stay 'Active' here for ever."""
        self.run_import([ACTIVE])
        _, result = self.run_import([replace(ACTIVE, well_status='PA', status_date=date(2026, 10, 1))])
        self.assertEqual(self.site(ACTIVE).welldetail.well_status, 'PA')
        self.assertEqual(result.updated, 1)

    def test_renamed_or_moved_well_is_updated_and_the_town_follows(self):
        self.run_import([ACTIVE])
        self.run_import([replace(ACTIVE, name='Renamed 1', lon=-107.8)])
        site = self.site(ACTIVE)
        self.assertEqual((site.name, site.locality_id, site.location.x), ('Renamed 1', self.east.pk, -107.8))

    def test_a_loaded_well_that_lost_its_location_keeps_ours_and_still_updates(self):
        self.run_import([ACTIVE])
        _, result = self.run_import([replace(ACTIVE, lat=None, lon=None, well_status='IN')])
        site = self.site(ACTIVE)
        self.assertEqual((site.location.x, site.welldetail.well_status, result.rejected), (-107.95, 'IN', 0))

    def test_a_well_missing_from_dec_is_kept_and_reported(self):
        self.run_import([ACTIVE, INACTIVE])
        _, result = self.run_import([INACTIVE])
        self.assertTrue(Site.objects.using(DB).filter(source_site_id=ACTIVE.api_well_number).exists())
        self.assertIn("1 loaded well(s) are no longer in DEC's data; kept as they were: 31-003-00001-00-00.",
                      result.warnings)

    def test_a_site_without_its_detail_row_gets_it_back(self):
        self.run_import([ACTIVE])
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        WellDetail.objects.using(DB).all().delete()
        self.setUp()
        _, result = self.run_import([ACTIVE])
        self.assertEqual((self.site(ACTIVE).welldetail.well_status, result.updated), ('AC', 1))


class BadDataTests(DecWellsTestCase):
    def test_unlocated_outside_and_other_county_wells_are_skipped_and_reported(self):
        unlocated = well('31003000040000', lat=None, lon=None)
        outside = well('31003000050000', lon=-107.0)
        neighbour = well('31003000060000', lon=-107.0, county='Steuben')
        _, result = self.run_import([ACTIVE, unlocated, outside, neighbour])
        self.assertEqual(list(Site.objects.using(DB).values_list('source_site_id', flat=True)), [ACTIVE.api_well_number])
        self.assertEqual(result.rejected, 3)
        self.assertIn("1 well(s) have no location in DEC's data; skipped: 31-003-00004-00-00.", result.warnings)
        self.assertIn('1 well(s) lie outside every town of Test County; skipped: 31-003-00005-00-00.', result.warnings)
        self.assertIn('1 well(s) filed under this county code but named and located in another county; skipped: '
                      '31-003-00006-00-00.', result.notes)

    def test_long_lists_show_five_examples(self):
        _, result = self.run_import([well(f'310030001{i:01d}0000', lat=None, lon=None) for i in range(7)])
        self.assertIn('and 2 more.', result.warnings[0])

    def test_unreadable_rows_are_counted_as_rejected(self):
        _, result = self.run_import([ACTIVE], problems=["a row with API well number '12' (expected 14 digits)"])
        self.assertEqual((result.added, result.rejected), (1, 1))
        self.assertIn("1 row(s) could not be read, e.g. a row with API well number '12'", result.warnings[0])

    def test_a_failure_changes_nothing_but_records_the_run(self):
        with self.assertRaises(SocrataError):
            self.run_import([ACTIVE], fail=True)
        self.assertEqual(Site.objects.using(DB).count(), 0)
        run = ImportRun.objects.using(DB).get()
        self.assertEqual((run.status, run.error_message), ('failed', 'SocrataError: data.ny.gov did not answer'))


class CommandTests(DecWellsTestCase):
    def command(self, *args, client=None):
        self.client = client or FakeClient([ACTIVE, INACTIVE, PLUGGED])
        out, err = StringIO(), StringIO()
        with mock.patch('core.management.commands.import_dec_wells.DecWellsClient', return_value=self.client):
            call_command('import_dec_wells', *args, database=DB, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_imports_and_reports_counts_and_notes(self):
        out, err = self.command('99001')
        run = ImportRun.objects.using(DB).get()
        self.assertIn(f'Import run #{run.pk} succeeded: 2 added, 0 updated, 0 unchanged, 0 rejected.', out)
        self.assertIn('3 DEC rows read; 1 not loaded', out)
        self.assertEqual(err, '')

    def test_warnings_go_to_stderr(self):
        _, err = self.command('99001', client=FakeClient([well('31003000040000', lat=None, lon=None)]))
        self.assertIn("Warning: 1 well(s) have no location in DEC's data", err)

    def test_dry_run_saves_nothing_not_even_the_run(self):
        out, _ = self.command('99001', '--dry-run')
        self.assertIn('Dry run, rolled back: 2 added', out)
        self.assertEqual((ImportRun.objects.using(DB).count(), Site.objects.using(DB).count()), (0, 0))

    def test_failure_exits_with_an_error_and_records_the_run(self):
        with self.assertRaisesMessage(CommandError, 'DEC wells import failed: data.ny.gov did not answer'):
            self.command('99001', client=FakeClient([], fail=True))
        self.assertEqual(ImportRun.objects.using(DB).get().status, 'failed')

    def test_bad_input_is_refused_before_anything_runs(self):
        for args, message in [(('3600',), '5-digit county FIPS'), (('99002',), 'County 99002 is not loaded')]:
            with self.subTest(args=args), self.assertRaisesMessage(CommandError, message):
                self.command(*args)
        self.assertEqual(ImportRun.objects.using(DB).count(), 0)

    def test_unknown_database_alias_is_refused(self):
        with self.assertRaisesMessage(CommandError, "Unknown database alias 'nope'"):
            call_command('import_dec_wells', '99001', database='nope', stdout=StringIO())
