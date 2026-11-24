from datetime import date
from decimal import Decimal

from django.db import connections
from django.test import TestCase

from core.models import DataSource, Parameter, Qualifier, Standard, Unit, WaterClass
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

    def test_usgs_attribution_covers_what_the_source_now_gives(self):
        """0024: checked against USGS's Copyrights and Credits page and Provisional Data Statement, Nov 24, 2026."""
        src = DataSource.objects.using('migrator').get(name='USGS Water Data APIs')
        self.assertTrue(src.attribution.startswith('Credit: U.S. Geological Survey.'))
        for words in ('Streamflow, groundwater levels and stream stage', 'Water Data APIs', 'subject to revision'):
            self.assertIn(words, src.attribution)
        self.assertNotIn('National Water Information System', src.attribution)
        self.assertIn('https://waterdata.usgs.gov/provisional-data-statement/', src.terms)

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


# What applies to each class, as a reader of 6 NYCRR 703.3 and 703.5 Table 1 would list it (migration 0022).
# Key: (parameter, comparator, compared statistic) -> limit in the parameter's canonical unit.
PH = {('ph', 'min', 'value'): '6.5', ('ph', 'max', 'value'): '8.5'}
TDS = {('total_dissolved_solids', 'max', 'value'): '500'}
DO_NON_TROUT = {('dissolved_oxygen', 'min', 'daily_mean'): '5.0', ('dissolved_oxygen', 'min', 'value'): '4.0'}
DO_TROUT = {('dissolved_oxygen', 'min', 'daily_mean'): '6.0', ('dissolved_oxygen', 'min', 'value'): '5.0'}
DRINKING = {('chloride', 'max', 'value'): '250', ('nitrate_n', 'max', 'value'): '10',
            ('nitrate_nitrite_n', 'max', 'value'): '10', ('iron', 'max', 'value'): '300',
            ('arsenic', 'max', 'value'): '50'}
AS_AQUATIC = {('arsenic', 'max', 'value'): '150'}
EXPECTED = {
    'AA(T)': {**PH, **TDS, **DO_TROUT, **DRINKING},
    'A': {**PH, **TDS, **DO_NON_TROUT, **DRINKING},
    'A(T)': {**PH, **TDS, **DO_TROUT, **DRINKING},
    'B': {**PH, **TDS, **DO_NON_TROUT, **AS_AQUATIC},
    'B(T)': {**PH, **TDS, **DO_TROUT, **AS_AQUATIC},
    'C': {**PH, **TDS, **DO_NON_TROUT, **AS_AQUATIC},
    'C(T)': {**PH, **TDS, **DO_TROUT, **AS_AQUATIC},
    'C(TS)': {**PH, **TDS, **AS_AQUATIC,
              ('dissolved_oxygen', 'min', 'value'): '7.0', ('dissolved_oxygen', 'min', 'daily_mean'): '6.0'},
    'D': {('ph', 'min', 'value'): '6.0', ('ph', 'max', 'value'): '9.5', ('dissolved_oxygen', 'min', 'value'): '3.0',
          ('arsenic', 'max', 'value'): '340'},
    'GA': {**PH, **TDS, ('turbidity', 'max', 'value'): '5', ('chloride', 'max', 'value'): '250',
           ('nitrate_n', 'max', 'value'): '10', ('nitrate_nitrite_n', 'max', 'value'): '10',
           ('iron', 'max', 'value'): '300', ('arsenic', 'max', 'value'): '25'},
}


class SeedWaterClassesAndStandardsTests(TestCase):
    """Migration 0022 (R4; D74, D75, D77)."""
    databases = {'migrator'}

    @classmethod
    def setUpTestData(cls):
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')

    def seeded(self):
        return Standard.objects.using('migrator').filter(water_class__code__in=EXPECTED).select_related(
            'parameter', 'water_class')

    def test_classes_have_descriptions_and_part_701_citations(self):
        rows = {c.code: c for c in WaterClass.objects.using('migrator').filter(code__in=EXPECTED)}
        self.assertEqual(sorted(rows), sorted(EXPECTED))
        for code, c in rows.items():
            self.assertTrue(c.description, code)
            self.assertTrue(c.citation.startswith('6 NYCRR 701.'), code)
        self.assertIn('701.25(b)', rows['C(TS)'].citation)
        self.assertEqual(rows['GA'].citation, '6 NYCRR 701.15')

    def test_each_class_gets_exactly_the_standards_of_the_regulation(self):
        found = {}
        for s in self.seeded():
            key = (s.parameter.code, s.comparator, s.compare_statistic)
            self.assertNotIn(key, found.setdefault(s.water_class.code, {}), f'{s.water_class.code} {key} twice')
            found[s.water_class.code][key] = s.limit_value
        expected = {code: {k: Decimal(v) for k, v in limits.items()} for code, limits in EXPECTED.items()}
        self.assertEqual(found, expected)
        self.assertEqual(sum(len(v) for v in expected.values()), 73)

    def test_no_standard_for_measures_without_a_numeric_one(self):
        """D77: temperature, conductance, alkalinity and phosphorus have no NY numeric standard; surface turbidity
        is narrative."""
        codes = {s.parameter.code for s in self.seeded()}
        self.assertFalse(codes & {'water_temperature', 'specific_conductance', 'alkalinity', 'phosphorus'})
        self.assertEqual({s.water_class.code for s in self.seeded() if s.parameter.code == 'turbidity'}, {'GA'})

    def test_rows_are_class_specific_cited_current_and_compared_the_right_way(self):
        for s in self.seeded():
            label = f'{s.water_class.code} {s.parameter.code} {s.comparator}'
            self.assertTrue(s.citation.startswith(('6 NYCRR 703.3', '6 NYCRR 703.5 Table 1')), label)
            self.assertEqual((s.effective_from, s.effective_to), (date(2008, 6, 12), None), label)
            self.assertEqual(s.averaging_period, {'value': 'single_sample', 'daily_mean': 'daily_average'}[
                s.compare_statistic], label)

    def test_every_limit_lies_inside_its_parameters_plausible_range(self):
        for s in self.seeded():
            self.assertTrue(s.parameter.plausible_min <= s.limit_value <= s.parameter.plausible_max,
                            f'{s.water_class.code} {s.parameter.code} {s.limit_value}')

    def test_arsenic_citations_say_which_type_and_form(self):
        cites = {s.water_class.code: s.citation for s in self.seeded() if s.parameter.code == 'arsenic'}
        self.assertIn('H(WS)', cites['A'])
        self.assertIn('A(C), dissolved form', cites['C'])
        self.assertIn('A(A), dissolved form', cites['D'])


class SeedStandardsVisibleTests(SecurityTestCase):
    """Public pages show the standard and its citation; the importer reads classes to classify sites (D73)."""

    def test_public_and_importer_read_classes_and_standards(self):
        for who, role in (('public', 'envdb_web'), (None, 'envdb_import'), (None, 'envdb_readonly')):
            self.assertEqual(self.scalar(who, "SELECT count(*) FROM core_waterclass WHERE code IN ('C', 'C(T)', 'GA')",
                                         role=role), 3, role)
            self.assertEqual(self.scalar(who, "SELECT count(*) FROM core_standard s JOIN core_waterclass w "
                                              "ON w.id = s.water_class_id WHERE w.code = 'C(TS)'", role=role), 6, role)

    def test_importer_cannot_change_standards(self):
        with self.assertDbError('42501', 'permission denied'):
            self.q(None, "UPDATE core_standard SET limit_value = 1", role='envdb_import')
