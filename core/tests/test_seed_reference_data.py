from django.db import connections
from django.test import TestCase

from core.models import DataSource, Parameter, Qualifier, Unit
from tests.security.base import SecurityTestCase


class SeedRowsTests(TestCase):
    databases = {'migrator'}

    @classmethod
    def setUpTestData(cls):
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')

    def test_sources_carry_terms_and_attribution(self):
        for name in ('Census TIGER/Line 2025', 'USGS Water Data APIs'):
            src = DataSource.objects.using('migrator').get(name=name)
            self.assertTrue(src.attribution, name)
            self.assertTrue(src.terms, name)
            self.assertTrue(src.terms_url.startswith('https://'), name)

    def test_streamflow_parameter_uses_cubic_feet_per_second(self):
        p = Parameter.objects.using('migrator').select_related('canonical_unit').get(code='streamflow')
        self.assertEqual(p.canonical_unit.symbol, 'ft³/s')
        self.assertEqual((p.plausible_min, p.plausible_max), (0, 100000))

    def test_units_are_not_duplicated(self):
        self.assertEqual(Unit.objects.using('migrator').filter(symbol='ft³/s').count(), 1)
        self.assertEqual(Unit.objects.using('migrator').filter(symbol='ft').count(), 1)

    def test_usgs_parameters_use_feet_with_their_ranges(self):
        expected = {'groundwater_depth': (-100, 1000), 'gage_height': (-10, 50)}
        for code, rng in expected.items():
            p = Parameter.objects.using('migrator').select_related('canonical_unit').get(code=code)
            self.assertEqual(p.canonical_unit.symbol, 'ft', code)
            self.assertEqual((p.plausible_min, p.plausible_max), rng, code)

    def test_usgs_qualifiers_have_meanings(self):
        codes = ['P', 'A', 'e', 'Ice', 'R', '>', '<', 'Eqp']
        rows = dict(Qualifier.objects.using('migrator').filter(code__in=codes).values_list('code', 'meaning'))
        self.assertEqual(sorted(rows), sorted(codes))
        for code, meaning in rows.items():
            self.assertTrue(meaning, code)


class SeedVisibleToPublicTests(SecurityTestCase):
    """Attribution is shown on public pages, so the Public role must be able to read it."""

    def test_public_reads_seeded_sources_and_parameter(self):
        names = {r[0] for r in self.q('public', "SELECT name FROM core_datasource")}
        self.assertLessEqual({'Census TIGER/Line 2025', 'USGS Water Data APIs'}, names)
        self.assertEqual(self.scalar('public', "SELECT count(*) FROM core_parameter WHERE code = 'streamflow'"), 1)


class SeedUsableByImporterTests(SecurityTestCase):
    """The USGS importer only reads reference data (it cannot create it), and the range trigger must fit real values."""

    def test_import_role_reads_usgs_parameters_and_qualifiers(self):
        self.assertEqual(self.scalar(None, "SELECT count(*) FROM core_parameter WHERE code IN "
                                           "('streamflow', 'groundwater_depth', 'gage_height')", role='envdb_import'), 3)
        self.assertEqual(self.scalar(None, "SELECT count(*) FROM core_qualifier WHERE code IN ('P', 'A', 'e')",
                                     role='envdb_import'), 3)

    def insert_depth(self, value):
        # Not named obs: SecurityTestCase already uses self.obs for its fixture observations.
        param = self.scalar(None, "SELECT id FROM core_parameter WHERE code = 'groundwater_depth'")
        return self.q('kayden', "INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                                "entered_by_id, status, reject_reason) VALUES (%s,%s,now(),%s,%s,%s,'provisional','')",
                      [self.alfred_site, param, value, self.source, self.kayden], role='envdb_migrator')

    def test_groundwater_depth_above_land_surface_is_plausible(self):
        self.assertEqual(self.insert_depth(-1.75), 1)  # Ag-262 near Belmont, real minimum since 2016

    def test_groundwater_depth_outside_range_is_refused(self):
        with self.assertDbError('23514', 'plausible range'):
            self.insert_depth(-101)
