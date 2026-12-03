"""Water Quality Portal loader and command tests (docs/session-6-water-quality-plan.md section 7; D69-D73).

The loader runs as envdb_import (SET LOCAL ROLE on the superuser connection), so these tests also prove the import
role's grants and policies are enough. A fake client stands in for WQP; real station ids are used where the site
class table (core/importers/water_classes.py) must recognise them. Fixtures sit in the made-up county 99001."""
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.gis.geos import GEOSGeometry
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.test import TestCase

from core.importers import wqp_loader
from core.importers.wqp import Result, Station, WqpError
from core.importers.wqp_loader import HISTORY_START, import_wqp
from core.models import ImportRun, Locality, Observation, ObservationQualifier, Site, WaterClass

DB = 'superuser'


def square(x0, y0, x1, y1):
    return GEOSGeometry(f'MULTIPOLYGON((({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0})))', srid=4326)


# Real ids so the class table knows them; points moved into the fake county (West -108..-107.9, East -107.9..-107.7).
DEC = Station('21NYDECA_WQX-24832', '21NYDECA_WQX', '04-UGNS-137.8', 'River/Stream', 42.25, -107.95)      # C(T)
WELL = Station('USGS-421300078160001', 'USGS-NY', 'AG 265', 'Well', 42.25, -107.80)                         # GA
SPRING_MILLS = Station('21NYDECA_WQX-48100', '21NYDECA_WQX', '04-SPMI-3.3', 'River/Stream', 42.30, -107.85)  # none
OUTSIDE = Station('CENAB-ALM3', 'CENAB', 'ALM3', 'River/Stream', 40.0, -76.0)
NO_POINT = Station('CENAB-1ALM3', 'CENAB', '1ALM3', 'River/Stream', None, None)
LAKE = Station('NALMS-F947916', 'NALMS', 'Cuba Lake', 'Reservoir', 42.40, -107.95)                         # no results

T1 = datetime(2024, 7, 10, 13, 45, tzinfo=timezone.utc)
T2 = datetime(2020, 9, 15, 15, 0, tzinfo=timezone.utc)

BASE = Result(organization='21NYDECA_WQX', activity_id='21NYDECA_WQX-1', activity_type='Sample-Routine',
              site_id=DEC.site_id, observed_at=T1, characteristic='Chloride', fraction='Total', value='74100',
              unit='ug/L', detection='', limit_value='', limit_unit='', status='Accepted', value_type='Actual',
              usgs_pcode='', measure_qualifier='')


def dec(**kw):
    return replace(BASE, **kw)


def usgs(characteristic, fraction, value, unit, pcode, activity='nwisny.01.1', **kw):
    return replace(BASE, organization='USGS-NY', activity_id=activity, site_id=WELL.site_id, observed_at=T2,
                   characteristic=characteristic, fraction=fraction, value=value, unit=unit, usgs_pcode=pcode, **kw)


FIRST_LOAD = [
    dec(),                                                                               # chloride 74.1 mg/L
    dec(characteristic='pH', fraction='', value='7.49', unit='None', activity_id='21NYDECA_WQX-2',
        activity_type='Field Msr/Obs'),
    dec(characteristic='Arsenic', value='4.1', unit='ug/L', measure_qualifier='J', value_type='Estimated'),
    dec(characteristic='Turbidity', value='', unit='', detection='Not Detected', limit_value='1', limit_unit='NTU',
        measure_qualifier='U'),
    usgs('pH', 'Total', '6.7', 'std units', '00400'),
    usgs('Nitrate', 'Dissolved', '', '', '00618', detection='Not Detected', limit_value='0.04', limit_unit='mg/l as N'),
]


class FakeClient:
    checksum = 'cd' * 32
    bytes_read = 2_700_000

    def __init__(self, stations, results, problems=(), fail=None):
        self.station_list, self.result_list, self.problems, self.fail = stations, results, list(problems), fail
        self.asked = []

    def stations(self, county_fips, since):
        self.asked.append(('stations', county_fips, since))
        return list(self.station_list)

    def results(self, county_fips, since):
        self.asked.append(('results', county_fips, since))
        if self.fail:
            raise self.fail
        return list(self.result_list), list(self.problems)


class WqpLoaderTestCase(TestCase):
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

    def as_steward(self, sql, params):
        """A Steward's edit, the way the web app makes it: app.user_id set, triggers stamp the reviewer."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', %s, true)", [str(self.steward)])
        cur.execute(sql, params)
        self.as_importer()

    def tearDown(self):
        connections[DB].cursor().execute('RESET ROLE')

    def load(self, results=FIRST_LOAD, stations=(DEC, WELL), **kw):
        return import_wqp(DB, self.county, FakeClient(stations, results, **kw))

    def obs(self, record_id):
        return Observation.objects.using(DB).select_related('parameter').get(source_record_id=record_id)

    def flags(self, obs):
        return set(ObservationQualifier.objects.using(DB).filter(observation=obs).values_list('qualifier__code', flat=True))

    def site(self, station):
        return Site.objects.using(DB).select_related('water_class').get(source_site_id=station.site_id)


class FirstLoadTests(WqpLoaderTestCase):
    def test_runs_as_the_import_role(self):
        """Guard: if this fails, the other tests would prove nothing about the import role's rights."""
        cur = connections[DB].cursor()
        cur.execute('SELECT current_user')
        self.assertEqual(cur.fetchone()[0], 'envdb_import')

    def test_sites_get_their_type_town_and_water_class(self):
        """D72, D73: the stream gets its class from the table, the well gets GA by rule."""
        self.load()
        stream, well = self.site(DEC), self.site(WELL)
        self.assertEqual((stream.site_type_id, stream.locality_id, stream.water_class.code, stream.water_class_citation),
                         ('water_quality_site', self.west.pk, 'C(T)', '6 NYCRR 821.6 Table I, item 5'))
        self.assertEqual((well.site_type_id, well.locality_id, well.water_class.code, well.water_class_citation),
                         ('groundwater_well', self.east.pk, 'GA', '6 NYCRR 701.15'))
        self.assertEqual(stream.name, '04-UGNS-137.8')

    def test_values_units_statuses_and_flags(self):
        self.load()
        expected = {
            '21NYDECA_WQX-1:chloride': (Decimal('74.1'), 'validated', set()),
            '21NYDECA_WQX-2:ph': (Decimal('7.49'), 'validated', set()),
            '21NYDECA_WQX-1:arsenic': (Decimal('4.1'), 'validated', {'e'}),
            '21NYDECA_WQX-1:turbidity': (Decimal('1'), 'validated', {'<'}),        # W-1: the limit, flagged below
            'nwisny.01.1:ph': (Decimal('6.7'), 'validated', set()),
            'nwisny.01.1:nitrate_n': (Decimal('0.04'), 'validated', {'<'}),
        }
        self.assertEqual(Observation.objects.using(DB).count(), len(expected))
        for record_id, (value, status, flags) in expected.items():
            with self.subTest(record_id=record_id):
                o = self.obs(record_id)
                self.assertEqual((o.value, o.status, self.flags(o), o.reviewed_by_id), (value, status, flags, None))
        self.assertEqual(self.obs('nwisny.01.1:ph').observed_at, T2)

    def test_run_record_has_counts_checksum_and_provenance(self):
        run, result = self.load()
        run = ImportRun.objects.using(DB).get(pk=run.pk)
        self.assertEqual((run.status, run.rows_added, run.rows_updated, run.rows_skipped, run.rows_rejected),
                         ('succeeded', 6, 0, 0, 0))
        self.assertEqual((run.file_sha256, run.file_size_bytes, run.locality_id, run.run_by_id),
                         (FakeClient.checksum, 2_700_000, self.county.pk, None))
        self.assertEqual(set(Observation.objects.using(DB).values_list('import_run_id', flat=True)), {run.pk})
        self.assertIn('Site 21NYDECA_WQX-24832 (04-UGNS-137.8): added, class C(T).', result.notes)

    def test_asks_by_county_code_since_2016(self):
        client = FakeClient([DEC], [])
        import_wqp(DB, self.county, client)
        self.assertEqual(client.asked, [('stations', '99001', HISTORY_START), ('results', '99001', HISTORY_START)])


class OneReadingPerVisitTests(WqpLoaderTestCase):
    """D69: the preferred method, else the fallback; lab before field; a true tie loads neither."""

    def ph(self):
        return {o.source_record_id: o.value for o in Observation.objects.using(DB).filter(parameter__code='ph')}

    def test_field_ph_wins_over_lab_ph_in_the_same_visit(self):
        _, result = self.load([usgs('pH', 'Total', '7.3', 'std units', '00403'),
                               usgs('pH', 'Total', '6.7', 'std units', '00400')])
        self.assertEqual(self.ph(), {'nwisny.01.1:ph': Decimal('6.7')})
        self.assertIn('Second measurement of a visit left out (D69): ph 1.', result.notes)

    def test_lab_ph_is_used_when_the_visit_has_no_field_ph(self):
        self.load([usgs('pH', 'Total', '7.3', 'std units', '00403', activity='nwisny.01.2')])
        self.assertEqual(self.ph(), {'nwisny.01.2:ph': Decimal('7.3')})

    def test_lab_turbidity_wins_over_the_field_probe_at_the_same_instant(self):
        """DEC, July 2024: two activities at one site and minute, a probe reading and a lab analysis."""
        self.load([dec(characteristic='Turbidity', value='3.93', unit='NTU', activity_id='21NYDECA_WQX-field',
                       activity_type='Field Msr/Obs'),
                   dec(characteristic='Turbidity', value='3.2', unit='NTU', activity_id='21NYDECA_WQX-lab')])
        self.assertEqual(list(Observation.objects.using(DB).values_list('source_record_id', 'value')),
                         [('21NYDECA_WQX-lab:turbidity', Decimal('3.2'))])

    def test_two_equally_preferred_results_load_neither(self):
        _, result = self.load([dec(characteristic='Turbidity', value='3.2', unit='NTU', activity_id='a'),
                               dec(characteristic='Turbidity', value='4.0', unit='NTU', activity_id='b')])
        self.assertEqual(Observation.objects.using(DB).count(), 0)
        self.assertEqual(result.rejected, 2)
        self.assertIn('1 visit(s) with two equally preferred results: 21NYDECA_WQX-24832 turbidity 2024-07-10 13:45.',
                      result.warnings)


class RejectAndReportTests(WqpLoaderTestCase):
    def test_values_outside_the_plausible_range_are_rejected(self):
        """0020: the CENAB dissolved oxygen of 30.7 mg/L (2016) is above any natural stream."""
        _, result = self.load([dec(characteristic='Dissolved oxygen (DO)', fraction='', value='30.7', unit='mg/L'),
                               dec(characteristic='pH', fraction='', value='7.5', unit='None')])
        self.assertEqual((result.added, result.rejected), (1, 1))
        self.assertIn('dissolved_oxygen: 1 value(s) rejected, outside the plausible range 0 to 25 (e.g. 30.7).',
                      result.warnings)

    def test_mapping_rejections_are_counted_per_measure(self):
        _, result = self.load([usgs('Total dissolved solids', 'Dissolved', '225', 'mg/l', '70300',
                                    detection='Systematic Contamination')])
        self.assertEqual(result.rejected, 1)
        self.assertIn("total_dissolved_solids: 1 value(s) rejected, detection condition 'Systematic Contamination'.",
                      result.warnings)

    def test_new_spellings_unknown_codes_and_left_out_measures_are_reported(self):
        _, result = self.load([dec(characteristic='Chloride', value='74.1', unit='mg/L'),           # new spelling
                               dec(characteristic='Iron', value='300', unit='ug/L', measure_qualifier='ISAC'),
                               usgs('Iron', 'Dissolved', '2510', 'ug/l', '01046'),                 # left out
                               dec(characteristic='Atrazine', value='0.01', unit='ug/L')])          # other
        warnings, notes = ' '.join(result.warnings), ' '.join(result.notes)
        self.assertIn('New spellings of measures we load, not loaded (add a rule in core/importers/wqp_mapping.py): '
                      'Chloride, Total, mg/L 1.', warnings)
        self.assertIn('Unknown WQP qualifier code(s) ISAC: values imported without them (D71).', warnings)
        self.assertIn('Measures left out: Iron (USGS 01046): filtered (dissolved) iron, a different measure 1.', notes)
        self.assertIn('Results of other measures, not loaded: 1.', notes)
        self.assertEqual(list(Observation.objects.using(DB).values_list('parameter__code', flat=True)), ['iron'])

    def test_stations_without_a_place_in_the_county_or_without_results(self):
        # One visit per station (an activity id belongs to one site; the loader refuses a repeat).
        results = [dec(site_id=s.site_id, activity_id=f'v-{s.site_id}') for s in (OUTSIDE, NO_POINT, SPRING_MILLS)]
        _, result = self.load(results, stations=(OUTSIDE, NO_POINT, SPRING_MILLS, LAKE))
        self.assertEqual(list(Site.objects.using(DB).values_list('source_site_id', flat=True)), [SPRING_MILLS.site_id])
        self.assertIsNone(self.site(SPRING_MILLS).water_class)                    # Spring Mills Creek: unclassified
        warnings, notes = ' '.join(result.warnings), ' '.join(result.notes)
        self.assertIn('1 station(s) outside every town of Test County: CENAB-ALM3.', warnings)
        self.assertIn('1 station(s) without a location: CENAB-1ALM3.', warnings)
        self.assertIn('1 site(s) without a water class (no comparison with standards until a Steward sets one): '
                      '21NYDECA_WQX-48100.', notes)
        self.assertIn('1 station(s) with nothing to load: no site created.', notes)   # the lake
        self.assertEqual(result.rejected, 2)

    def test_client_problems_are_listed(self):
        _, result = self.load([], problems=["result in 'x': unreadable date or time zone '2024-01-01' 'XST'"])
        self.assertIn("1 result(s) with an unreadable date or time zone, e.g. result in 'x': unreadable date or time "
                      "zone '2024-01-01' 'XST'.", result.warnings)


class RerunTests(WqpLoaderTestCase):
    def test_same_data_again_changes_nothing(self):
        self.load()
        _, result = self.load()
        self.assertEqual((result.added, result.updated, result.unchanged, result.skipped), (0, 0, 6, 0))
        self.assertEqual((Observation.objects.using(DB).count(), Site.objects.using(DB).count()), (6, 2))

    def test_a_revised_value_and_its_flags_are_updated(self):
        self.load([dec(characteristic='Arsenic', value='4.1', unit='ug/L', measure_qualifier='J')])
        run2, result = self.load([dec(characteristic='Arsenic', value='3.9', unit='ug/L', measure_qualifier='CON')])
        o = self.obs('21NYDECA_WQX-1:arsenic')
        self.assertEqual((o.value, self.flags(o), o.import_run_id, result.updated), (Decimal('3.9'), set(), run2.pk, 1))

    def test_rows_a_person_reviewed_are_skipped_and_reported(self):
        """D54: human review wins, even when WQP later reports a different number."""
        self.load([dec()])
        o = self.obs('21NYDECA_WQX-1:chloride')
        self.as_steward("UPDATE core_observation SET status = 'rejected', reject_reason = 'bottle broke' WHERE id = %s",
                        [o.pk])
        _, result = self.load([dec(value='80000')])
        o = self.obs('21NYDECA_WQX-1:chloride')
        self.assertEqual((o.status, o.value, o.reviewed_by_id), ('rejected', Decimal('74.1'), self.steward))
        self.assertEqual((result.skipped, result.updated), (1, 0))
        self.assertIn('kept 74.1, WQP now 80', ' '.join(result.notes))

    def test_a_corrected_value_is_kept_and_reported(self):
        """0032, as for USGS: the status and reviewer don't change, so nothing else protects a correction."""
        self.load([dec()])
        o = self.obs('21NYDECA_WQX-1:chloride')
        self.as_steward("UPDATE core_observation SET value = 7.41, correction_reason = 'Lab report shows 7.41 mg/L' "
                        "WHERE id = %s", [o.pk])
        for value in ('74100', '80000'):
            _, result = self.load([dec(value=value)])
            kept = self.obs('21NYDECA_WQX-1:chloride')
            self.assertEqual((kept.value, kept.status, self.flags(kept)), (Decimal('7.41'), o.status, self.flags(o)))
            self.assertEqual((result.skipped, result.updated), (1, 0))
            self.assertIn('kept 7.41, WQP now', ' '.join(result.notes))

    def test_a_class_set_by_a_steward_is_never_overwritten(self):
        """D73, US-16."""
        self.load([dec()])
        class_c = WaterClass.objects.using(DB).get(code='C')
        self.as_steward("UPDATE core_site SET water_class_id = %s, water_class_citation = 'Steward: field check' "
                        "WHERE source_site_id = %s", [class_c.pk, DEC.site_id])
        self.load([dec()])
        site = self.site(DEC)
        self.assertEqual((site.water_class.code, site.water_class_citation), ('C', 'Steward: field check'))

    def test_a_steward_class_set_after_the_site_was_read_is_kept(self):
        self.load([dec()])
        site = self.site(DEC)
        self.as_steward("UPDATE core_site SET water_class_id = NULL, water_class_citation = '' WHERE id = %s",
                        [site.pk])
        class_c = WaterClass.objects.using(DB).get(code='C')
        upsert_site = wqp_loader._Loader.upsert_site

        def save_after_steward(loader, stale_site, station, point):
            self.assertIsNone(stale_site.water_class_id)
            self.as_steward(
                "UPDATE core_site SET water_class_id = %s, water_class_citation = 'Steward: field check' WHERE id = %s",
                [class_c.pk, stale_site.pk],
            )
            return upsert_site(loader, stale_site, station, point)

        renamed = replace(DEC, name='Updated station name')
        with mock.patch.object(wqp_loader._Loader, 'upsert_site', save_after_steward):
            _, result = self.load([dec()], stations=(renamed,))

        site = self.site(DEC)
        self.assertEqual((site.water_class.code, site.water_class_citation), ('C', 'Steward: field check'))
        self.assertEqual(site.name, renamed.name)
        self.assertIn(f'Site {DEC.site_id}: updated name.', result.notes)
        self.assertFalse(any('without a water class' in note for note in result.notes))

    def test_a_site_left_unclassified_gets_its_class_once_known(self):
        self.load([dec()])
        self.as_steward("UPDATE core_site SET water_class_id = NULL, water_class_citation = '' WHERE source_site_id = %s",
                        [DEC.site_id])
        _, result = self.load([dec()])
        self.assertEqual(self.site(DEC).water_class.code, 'C(T)')
        self.assertIn('Site 21NYDECA_WQX-24832: updated water_class, water_class_citation.', result.notes)

    def test_results_that_disappear_from_wqp_are_kept_and_reported(self):
        self.load()
        _, result = self.load(FIRST_LOAD[:-1])
        self.assertEqual(Observation.objects.using(DB).count(), 6)
        self.assertIn("1 loaded result(s) are no longer in WQP's data; kept as they were: nwisny.01.1:nitrate_n.",
                      result.warnings)


class FailureTests(WqpLoaderTestCase):
    def test_a_download_failure_records_a_failed_run(self):
        with self.assertRaises(WqpError):
            self.load(fail=WqpError('The Water Quality Portal did not answer'))
        run = ImportRun.objects.using(DB).get()
        self.assertEqual((run.status, run.error_message), ('failed', 'WqpError: The Water Quality Portal did not answer'))

    def test_a_failure_after_writing_changes_nothing(self):
        """US-13 / D61: sites and observations were written before the failure; all of it rolls back."""
        with mock.patch.object(wqp_loader._Loader, 'report_vanished', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self.load()
        self.assertEqual((Site.objects.using(DB).count(), Observation.objects.using(DB).count()), (0, 0))
        run = ImportRun.objects.using(DB).get()
        self.assertEqual((run.status, run.error_message, run.rows_added), ('failed', 'RuntimeError: boom', 0))


class CommandTests(WqpLoaderTestCase):
    def command(self, *args, client=None, **options):
        self.client = client or FakeClient([DEC, WELL], FIRST_LOAD + [dec(characteristic='Chloride', value='x',
                                                                          activity_id='21NYDECA_WQX-9')])
        out, err = StringIO(), StringIO()
        with mock.patch('core.management.commands.import_wqp.WqpClient', return_value=self.client):
            call_command('import_wqp', *args, database=DB, stdout=out, stderr=err, **options)
        return out.getvalue(), err.getvalue()

    def test_imports_and_reports_counts_notes_and_warnings(self):
        out, err = self.command('99001')
        run = ImportRun.objects.using(DB).get()
        self.assertIn(f'Import run #{run.pk} succeeded: 6 added, 0 updated, 0 skipped (reviewed by a person), '
                      '1 rejected, 0 unchanged. WQP responses: 2.7 MB', out)
        self.assertIn('Site USGS-421300078160001 (AG 265): added, class GA.', out)
        self.assertIn("Warning: chloride: 1 value(s) rejected, not a number ('x').", err)

    def test_start_is_passed_to_both_downloads(self):
        self.command('99001', '--start', '2024-01-01')
        self.assertEqual([a[2] for a in self.client.asked], [date(2024, 1, 1)] * 2)

    def test_dry_run_saves_nothing_not_even_the_run(self):
        out, _ = self.command('99001', '--dry-run')
        self.assertIn('Dry run, rolled back: 6 added', out)
        counts = (ImportRun.objects.using(DB).count(), Site.objects.using(DB).count(), Observation.objects.using(DB).count())
        self.assertEqual(counts, (0, 0, 0))

    def test_failure_exits_with_an_error_and_records_the_run(self):
        with self.assertRaisesMessage(CommandError, 'WQP import failed: The Water Quality Portal did not answer'):
            self.command('99001', client=FakeClient([DEC], [], fail=WqpError('The Water Quality Portal did not answer')))
        self.assertEqual(ImportRun.objects.using(DB).get().status, 'failed')

    def test_bad_input_is_refused_before_anything_runs(self):
        for args, message in [(('3600',), '5-digit county FIPS'),
                              (('99002',), 'County 99002 is not loaded; run add_locality first.'),
                              (('99001', '--start', '01/02/2024'), 'not a date in YYYY-MM-DD form')]:
            with self.subTest(args=args), self.assertRaisesMessage(CommandError, message):
                self.command(*args)
        self.assertEqual(ImportRun.objects.using(DB).count(), 0)

    def test_unknown_database_alias_is_refused(self):
        with self.assertRaisesMessage(CommandError, "Unknown database alias 'nope'"):
            call_command('import_wqp', '99001', database='nope', stdout=StringIO())
