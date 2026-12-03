"""DEC spills loader and command tests (R11, D67, D68). The loader runs as envdb_import (SET LOCAL ROLE on the
superuser connection), so these tests also prove the import role's grants on core_site and core_spilldetail are
enough. A fake client stands in for data.ny.gov.

Fixtures sit in the made-up county 99001 (state 99 does not exist), far from Allegany (D48 note); for the tests it
gets its own SWIS table: '9901' West, '9902' East, '9900' the county itself."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import TestCase

from core.importers.dec_spills import SpillRecord
from core.importers.dec_spills_loader import import_dec_spills, spill_name
from core.importers.socrata import SocrataError
from core.models import ImportRun, Locality, Site, SpillDetail

DB = 'superuser'
TEST_SWIS = {'99001': {'9901': '9900101000', '9902': '9900102000'}}


def square(x0, y0, x1, y1):
    return GEOSGeometry(f'MULTIPOLYGON((({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0})))', srid=4326)


GASOLINE = SpillRecord('0111273', '9901', date(2002, 2, 27), date(2009, 6, 3),
                       ('BTEX', 'gasoline', 'MTBE (methyl-tert-butyl ether)'), None)            # West
WASTE_OIL = SpillRecord('9975675', '9902', date(2000, 2, 4), None, ('waste oil/used oil',), Decimal('50'))  # East, open
COUNTY_ONLY = SpillRecord('0210544', '9900', date(2003, 1, 20), date(2003, 1, 22), ('diesel',), Decimal('20'))


class FakeClient:
    checksum = '12' * 32
    bytes_read = 3456

    def __init__(self, records, problems=(), fail=False):
        self.records, self.problems, self.fail = list(records), list(problems), fail

    def county_spills(self, county_fips):
        if self.fail:
            raise SocrataError('data.ny.gov did not answer')
        return self.records, self.problems


class DecSpillsTestCase(TestCase):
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
        # Started here, not as a class decorator: a decorator would only wrap this class's own test methods.
        patcher = mock.patch.dict('core.importers.swis.TOWNS_BY_SWIS', TEST_SWIS)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.as_importer()

    def as_importer(self):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', '', true)")
        cur.execute('SET LOCAL ROLE envdb_import')

    def tearDown(self):
        connections[DB].cursor().execute('RESET ROLE')

    def run_import(self, records, **client_options):
        return import_dec_spills(DB, self.county, FakeClient(records, **client_options))

    def site(self, record):
        return Site.objects.using(DB).select_related('spilldetail').get(source_site_id=record.spill_number)


class FirstLoadTests(DecSpillsTestCase):
    def test_runs_as_the_import_role(self):
        """Guard: if this fails, the other tests would prove nothing about the import role's rights."""
        cur = connections[DB].cursor()
        cur.execute('SELECT current_user')
        self.assertEqual(cur.fetchone()[0], 'envdb_import')

    def test_each_spill_is_placed_in_the_town_its_swis_code_names_as_town_only(self):
        """D67: one stand-in point per town, inside it."""
        _, result = self.run_import([GASOLINE, WASTE_OIL])
        sites = {s.source_site_id: (s.site_type_id, s.locality_id, s.location_precision) for s in Site.objects.using(DB).all()}
        self.assertEqual(sites, {'0111273': ('spill', self.west.pk, 'town'), '9975675': ('spill', self.east.pk, 'town')})
        self.assertTrue(self.west.boundary.covers(self.site(GASOLINE).location))
        self.assertEqual((result.added, result.rejected), (2, 0))

    def test_the_stand_in_point_is_inside_a_town_whose_centre_is_not(self):
        """A U-shaped town (open to the north) has its centroid in the notch, which is another town. The stand-in
        must be point_on_surface, or the trigger would file the spill under the town in the notch."""
        connections[DB].cursor().execute('RESET ROLE')
        county = Locality.objects.using(DB).create(name='Hook County', level='county', fips='99003',
                                                   boundary=square(-106.0, 42.0, -105.7, 42.3))
        hook = Locality.objects.using(DB).create(
            name='Hook', level='town', fips='9900301000', parent=county, boundary=GEOSGeometry(
                'MULTIPOLYGON(((-106 42,-105.7 42,-105.7 42.3,-105.8 42.3,-105.8 42.1,-105.9 42.1,-105.9 42.3,'
                '-106 42.3,-106 42)))', srid=4326))
        Locality.objects.using(DB).create(name='Notch', level='town', fips='9900302000', parent=county,
                                          boundary=square(-105.9, 42.1, -105.8, 42.3))
        self.assertFalse(hook.boundary.covers(hook.boundary.centroid))   # guard: the shape does what it says
        self.as_importer()
        with mock.patch.dict('core.importers.swis.TOWNS_BY_SWIS', {'99003': {'9931': '9900301000'}}):
            import_dec_spills(DB, county, FakeClient([replace(GASOLINE, swis_code='9931')]))
        self.assertEqual(self.site(GASOLINE).locality_id, hook.pk)

    def test_stores_dates_materials_and_gallons(self):
        self.run_import([GASOLINE, WASTE_OIL])
        g, w = self.site(GASOLINE).spilldetail, self.site(WASTE_OIL).spilldetail
        self.assertEqual((g.spill_number, g.spill_date, g.closed_date, g.material_spilled, g.quantity_gallons),
                         ('0111273', date(2002, 2, 27), date(2009, 6, 3), 'BTEX, gasoline, MTBE (methyl-tert-butyl ether)', None))
        self.assertEqual((w.closed_date, w.quantity_gallons), (None, Decimal('50.00')))

    def test_named_from_what_and_when_never_from_decs_facility_name(self):
        """D68."""
        self.assertEqual(spill_name(GASOLINE), 'Spill of BTEX and 2 other materials, 2002-02-27')
        self.assertEqual(spill_name(WASTE_OIL), 'Spill of waste oil/used oil, 2000-02-04')
        self.assertEqual(spill_name(replace(WASTE_OIL, materials=('a', 'b'), spill_date=None)), 'Spill of a and 1 other material')
        self.assertEqual(spill_name(replace(WASTE_OIL, materials=())), 'Spill 9975675')

    def test_county_level_spills_name_no_town_and_are_skipped(self):
        _, result = self.run_import([GASOLINE, COUNTY_ONLY])
        self.assertFalse(Site.objects.using(DB).filter(source_site_id='0210544').exists())
        self.assertIn("1 spill(s) carry only the county's SWIS code and name no town; skipped (D67).", result.notes)
        self.assertEqual((result.rejected, result.warnings), (0, []))

    def test_a_code_that_is_no_town_here_is_a_warning(self):
        _, result = self.run_import([replace(GASOLINE, swis_code='9907')])
        self.assertEqual(Site.objects.using(DB).count(), 0)
        self.assertIn('1 spill(s) have a SWIS code that is not a town of Test County; skipped: 0111273.', result.warnings)
        self.assertEqual(result.rejected, 1)

    def test_run_record_has_counts_checksum_and_provenance(self):
        run, _ = self.run_import([GASOLINE], problems=['spill 0999999: its rows disagree on swis_code (9901, 9902)'])
        run.refresh_from_db(using=DB)
        self.assertEqual((run.status, run.rows_added, run.rows_rejected, run.file_sha256, run.file_size_bytes),
                         ('succeeded', 1, 1, '12' * 32, 3456))
        self.assertEqual(run.data_source.name, 'NYS DEC Spill Incidents')


class RerunTests(DecSpillsTestCase):
    def test_same_data_again_changes_nothing(self):
        self.run_import([GASOLINE, WASTE_OIL])
        _, result = self.run_import([GASOLINE, WASTE_OIL])
        self.assertEqual((result.added, result.updated, result.unchanged), (0, 0, 2))

    def test_a_closed_spill_is_updated(self):
        self.run_import([WASTE_OIL])
        with mock.patch.object(SpillDetail, 'save', autospec=True, side_effect=SpillDetail.save) as save:
            _, result = self.run_import([replace(WASTE_OIL, close_date=date(2000, 3, 8))])
        save.assert_called_once()
        self.assertEqual(save.call_args.kwargs, {'using': DB, 'update_fields': ['closed_date']})
        self.assertEqual((self.site(WASTE_OIL).spilldetail.closed_date, result.updated), (date(2000, 3, 8), 1))

    def test_a_spill_dec_moves_to_another_town_follows(self):
        self.run_import([GASOLINE])
        self.run_import([replace(GASOLINE, swis_code='9902')])
        site = self.site(GASOLINE)
        self.assertEqual((site.locality_id, site.location_precision), (self.east.pk, 'town'))

    def test_a_spill_missing_from_dec_is_kept_and_reported(self):
        self.run_import([GASOLINE, WASTE_OIL])
        _, result = self.run_import([WASTE_OIL])
        self.assertTrue(Site.objects.using(DB).filter(source_site_id='0111273').exists())
        self.assertIn("1 loaded spill(s) are no longer in DEC's data; kept as they were: 0111273.", result.warnings)

    def test_a_site_without_its_detail_row_gets_it_back(self):
        self.run_import([GASOLINE])
        connections[DB].cursor().execute('RESET ROLE')
        SpillDetail.objects.using(DB).all().delete()
        self.as_importer()
        _, result = self.run_import([GASOLINE])
        self.assertEqual((self.site(GASOLINE).spilldetail.spill_number, result.updated), ('0111273', 1))

    def test_a_failure_changes_nothing_but_records_the_run(self):
        with self.assertRaises(SocrataError):
            self.run_import([GASOLINE], fail=True)
        self.assertEqual(Site.objects.using(DB).count(), 0)
        self.assertEqual(ImportRun.objects.using(DB).get().status, 'failed')


class CommandTests(DecSpillsTestCase):
    def command(self, *args, client=None):
        out, err = StringIO(), StringIO()
        with mock.patch('core.management.commands.import_dec_spills.DecSpillsClient',
                        return_value=client or FakeClient([GASOLINE, WASTE_OIL, COUNTY_ONLY])):
            call_command('import_dec_spills', *args, database=DB, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_imports_and_reports(self):
        out, err = self.command('99001')
        run = ImportRun.objects.using(DB).get()
        self.assertIn(f'Import run #{run.pk} succeeded: 2 added, 0 updated, 0 unchanged, 0 rejected.', out)
        self.assertIn("1 spill(s) carry only the county's SWIS code", out)
        self.assertEqual(err, '')

    def test_dry_run_saves_nothing_not_even_the_run(self):
        out, err = self.command('99001', '--dry-run')
        lines = out.splitlines()
        self.assertEqual(lines[0], 'Importing DEC spills for Test County (99001) (dry run: nothing will be saved)')
        self.assertEqual(
            lines[-1], 'Dry run, rolled back: 2 added, 0 updated, 0 unchanged, 0 rejected. '
            f'data.ny.gov responses: 3 KB, SHA-256 {FakeClient.checksum}',
        )
        self.assertEqual(err, '')
        self.assertEqual((ImportRun.objects.using(DB).count(), Site.objects.using(DB).count()), (0, 0))

    def test_failure_exits_with_an_error_and_records_the_run(self):
        with self.assertRaises(CommandError) as caught:
            self.command('99001', client=FakeClient([], fail=True))
        self.assertEqual(str(caught.exception), 'DEC spills import failed: data.ny.gov did not answer\n'
                                                'Nothing was changed; the run is recorded as failed.')
        self.assertIsInstance(caught.exception.__cause__, SocrataError)
        self.assertEqual(ImportRun.objects.using(DB).get().status, 'failed')

    def test_dry_run_failure_leaves_no_run(self):
        with self.assertRaisesMessage(CommandError, 'Nothing was saved (dry run).'):
            self.command('99001', '--dry-run', client=FakeClient([], fail=True))
        self.assertFalse(ImportRun.objects.using(DB).exists())

    def test_warnings_go_to_stderr(self):
        records = [GASOLINE]
        _, err = self.command('99001', client=FakeClient(records, problems=['synthetic problem']))
        self.assertEqual(err, 'Warning: 1 spill(s) could not be read: synthetic problem.\n')

    def test_bad_input_is_refused_before_anything_runs(self):
        for args, message in [(('3600',), '5-digit county FIPS'), (('99002',), 'County 99002 is not loaded')]:
            with self.subTest(args=args), self.assertRaisesMessage(CommandError, message):
                self.command(*args)
        self.assertEqual(ImportRun.objects.using(DB).count(), 0)
