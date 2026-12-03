"""DEC remediation sites loader and command tests (R10, D66). The loader runs as envdb_import (SET LOCAL ROLE on the
superuser connection), so these tests also prove the import role's grants on core_site and core_remediationdetail
are enough. A fake client stands in for data.ny.gov.

Fixtures sit in the made-up county 99001 (state 99 does not exist), far from Allegany (D48 note)."""
from dataclasses import replace
from io import StringIO
from unittest import mock

from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import TestCase

from core.importers.dec_remediation import RemediationRecord
from core.importers.dec_remediation_loader import import_dec_remediation
from core.importers.socrata import SocrataError
from core.models import ImportRun, Locality, RemediationDetail, Site

DB = 'superuser'


def square(x0, y0, x1, y1):
    return GEOSGeometry(f'MULTIPOLYGON((({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0})))', srid=4326)


REFINERY = RemediationRecord('902003', 'Test Refinery', 'HW', '04', 42.25, -107.95, 'Test')       # West
FOUNDRY = RemediationRecord('C902019', 'Test Foundry', 'BCP', 'C', 42.25, -107.8, 'Test')         # East


class FakeClient:
    checksum = 'ef' * 32
    bytes_read = 2345

    def __init__(self, records, problems=(), fail=False):
        self.records, self.problems, self.fail = list(records), list(problems), fail
        self.box = None

    def sites_in_box(self, west, south, east, north):
        self.box = (west, south, east, north)
        if self.fail:
            raise SocrataError('data.ny.gov did not answer')
        return self.records, self.problems


class DecRemediationTestCase(TestCase):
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
        return import_dec_remediation(DB, self.county, self.client)

    def site(self, record):
        return Site.objects.using(DB).select_related('remediationdetail').get(source_site_id=record.program_number)


class FirstLoadTests(DecRemediationTestCase):
    def test_runs_as_the_import_role(self):
        """Guard: if this fails, the other tests would prove nothing about the import role's rights."""
        cur = connections[DB].cursor()
        cur.execute('SELECT current_user')
        self.assertEqual(cur.fetchone()[0], 'envdb_import')

    def test_asks_for_the_county_extent(self):
        """D20: by geometry."""
        self.run_import([])
        self.assertEqual(self.client.box, (-108.0, 42.0, -107.7, 42.5))

    def test_adds_every_site_whatever_its_class_in_the_right_town(self):
        """D66: a completed cleanup (class C) is loaded like an open one."""
        _, result = self.run_import([REFINERY, FOUNDRY])
        sites = {s.source_site_id: (s.site_type_id, s.locality_id, s.name) for s in Site.objects.using(DB).all()}
        self.assertEqual(sites, {'902003': ('remediation_site', self.west.pk, 'Test Refinery'),
                                 'C902019': ('remediation_site', self.east.pk, 'Test Foundry')})
        self.assertEqual((result.added, result.rejected), (2, 0))
        self.assertIn('Site 902003 (Test Refinery): added.', result.notes)

    def test_stores_decs_codes(self):
        self.run_import([REFINERY])
        d = self.site(REFINERY).remediationdetail
        self.assertEqual((d.dec_site_number, d.program, d.classification, d.status), ('902003', 'HW', '04', ''))

    def test_a_site_without_a_name_is_named_by_its_code(self):
        self.run_import([replace(REFINERY, name='')])
        self.assertEqual(self.site(REFINERY).name, 'Cleanup site 902003')

    def test_run_record_has_counts_checksum_and_provenance(self):
        run, _ = self.run_import([REFINERY], problems=['site 902099: its rows disagree on siteclass (02, C)'])
        run.refresh_from_db(using=DB)
        self.assertEqual((run.status, run.rows_added, run.rows_rejected, run.file_sha256, run.file_size_bytes),
                         ('succeeded', 1, 1, 'ef' * 32, 2345))
        self.assertEqual((run.data_source.name, run.locality_id), ('NYS DEC Environmental Remediation Sites', self.county.pk))
        self.assertIn('Warning: 1 site(s) could not be read: site 902099: its rows disagree on siteclass', run.error_message)


class RerunTests(DecRemediationTestCase):
    def test_same_data_again_changes_nothing(self):
        self.run_import([REFINERY, FOUNDRY])
        _, result = self.run_import([REFINERY, FOUNDRY])
        self.assertEqual((result.added, result.updated, result.unchanged), (0, 0, 2))

    def test_a_reclassified_site_is_updated(self):
        self.run_import([REFINERY])
        _, result = self.run_import([replace(REFINERY, site_class='05')])
        self.assertEqual(self.site(REFINERY).remediationdetail.classification, '05')
        self.assertIn('Site 902003: updated classification.', result.notes)

    def test_renamed_or_moved_site_is_updated_and_the_town_follows(self):
        self.run_import([REFINERY])
        self.run_import([replace(REFINERY, name='Renamed', lon=-107.8)])
        site = self.site(REFINERY)
        self.assertEqual((site.name, site.locality_id), ('Renamed', self.east.pk))

    def test_a_loaded_site_that_lost_its_location_keeps_ours(self):
        self.run_import([REFINERY])
        _, result = self.run_import([replace(REFINERY, lat=None, lon=None, site_class='C')])
        site = self.site(REFINERY)
        self.assertEqual((site.location.x, site.remediationdetail.classification, result.rejected), (-107.95, 'C', 0))

    def test_a_site_missing_from_dec_is_kept_and_reported(self):
        self.run_import([REFINERY, FOUNDRY])
        _, result = self.run_import([FOUNDRY])
        self.assertTrue(Site.objects.using(DB).filter(source_site_id='902003').exists())
        self.assertIn("1 loaded site(s) are no longer in DEC's data; kept as they were: 902003.", result.warnings)

    def test_a_site_without_its_detail_row_gets_it_back(self):
        self.run_import([REFINERY])
        connections[DB].cursor().execute('RESET ROLE')
        RemediationDetail.objects.using(DB).all().delete()
        self.setUp()
        _, result = self.run_import([REFINERY])
        self.assertEqual((self.site(REFINERY).remediationdetail.classification, result.updated), ('04', 1))


class BadDataTests(DecRemediationTestCase):
    def test_neighbouring_county_sites_in_the_box_are_skipped_quietly(self):
        neighbour = RemediationRecord('851001', 'Over the line', 'HW', 'N', 42.25, -107.6, 'Steuben')
        _, result = self.run_import([REFINERY, neighbour])
        self.assertEqual(list(Site.objects.using(DB).values_list('source_site_id', flat=True)), ['902003'])
        self.assertEqual((result.rejected, result.warnings), (0, []))
        self.assertIn('1 site(s) in the box but in another county; skipped.', result.notes)

    def test_a_site_filed_here_but_outside_every_town_is_a_warning(self):
        stray = replace(REFINERY, program_number='902099', lon=-107.6)
        _, result = self.run_import([stray])
        self.assertEqual(Site.objects.using(DB).count(), 0)
        self.assertIn('1 site(s) filed under Test County lie outside every town; skipped: 902099.', result.warnings)
        self.assertEqual(result.rejected, 1)

    def test_a_new_site_without_a_location_is_skipped_and_reported(self):
        _, result = self.run_import([replace(REFINERY, lat=None, lon=None)])
        self.assertEqual(Site.objects.using(DB).count(), 0)
        self.assertIn("1 site(s) have no location in DEC's data; skipped: 902003.", result.warnings)

    def test_a_failure_changes_nothing_but_records_the_run(self):
        with self.assertRaises(SocrataError):
            self.run_import([REFINERY], fail=True)
        self.assertEqual(Site.objects.using(DB).count(), 0)
        run = ImportRun.objects.using(DB).get()
        self.assertEqual((run.status, run.error_message), ('failed', 'SocrataError: data.ny.gov did not answer'))


class CommandTests(DecRemediationTestCase):
    def command(self, *args, client=None):
        self.client = client or FakeClient([REFINERY, FOUNDRY])
        out, err = StringIO(), StringIO()
        with mock.patch('core.management.commands.import_dec_remediation.DecRemediationClient',
                        return_value=self.client):
            call_command('import_dec_remediation', *args, database=DB, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_imports_and_reports(self):
        out, err = self.command('99001')
        run = ImportRun.objects.using(DB).get()
        self.assertIn(f'Import run #{run.pk} succeeded: 2 added, 0 updated, 0 unchanged, 0 rejected.', out)
        self.assertIn('Site C902019 (Test Foundry): added.', out)
        self.assertEqual(err, '')

    def test_dry_run_saves_nothing_not_even_the_run(self):
        out, err = self.command('99001', '--dry-run')
        lines = out.splitlines()
        self.assertEqual(lines[0], 'Importing DEC cleanup sites for Test County (99001) (dry run: nothing will be saved)')
        self.assertEqual(
            lines[-1], 'Dry run, rolled back: 2 added, 0 updated, 0 unchanged, 0 rejected. '
            f'data.ny.gov responses: 2 KB, SHA-256 {FakeClient.checksum}',
        )
        self.assertEqual(err, '')
        self.assertEqual((ImportRun.objects.using(DB).count(), Site.objects.using(DB).count()), (0, 0))

    def test_failure_exits_with_an_error_and_records_the_run(self):
        with self.assertRaises(CommandError) as caught:
            self.command('99001', client=FakeClient([], fail=True))
        self.assertEqual(str(caught.exception), 'DEC cleanup sites import failed: data.ny.gov did not answer\n'
                                                'Nothing was changed; the run is recorded as failed.')
        self.assertIsInstance(caught.exception.__cause__, SocrataError)
        self.assertEqual(ImportRun.objects.using(DB).get().status, 'failed')

    def test_dry_run_failure_leaves_no_run(self):
        with self.assertRaisesMessage(CommandError, 'Nothing was saved (dry run).'):
            self.command('99001', '--dry-run', client=FakeClient([], fail=True))
        self.assertFalse(ImportRun.objects.using(DB).exists())

    def test_warnings_go_to_stderr(self):
        records = [REFINERY]
        _, err = self.command('99001', client=FakeClient(records, problems=['synthetic problem']))
        self.assertEqual(err, 'Warning: 1 site(s) could not be read: synthetic problem.\n')

    def test_bad_input_is_refused_before_anything_runs(self):
        for args, message in [(('3600',), '5-digit county FIPS'), (('99002',), 'County 99002 is not loaded')]:
            with self.subTest(args=args), self.assertRaisesMessage(CommandError, message):
                self.command(*args)
        self.assertEqual(ImportRun.objects.using(DB).count(), 0)
