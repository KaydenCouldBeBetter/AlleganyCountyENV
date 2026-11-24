"""WQP results -> our parameters (core/importers/wqp_mapping.py; D69-D72) and the site class table
(core/importers/water_classes.py; D73). No network; only the last test class uses the database."""
import re
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal

from django.db import connections
from django.test import SimpleTestCase, TestCase

from core.importers.water_classes import GROUNDWATER, SURFACE, water_class_for
from core.importers.wqp import Result, WqpClient
from core.importers.wqp_mapping import CORE_CHARACTERISTICS, RULES, Reading, Skip, interpret, site_type
from core.models import WaterClass
from core.tests.test_wqp_client import RESULTS, client, csv_response

# The 13 parameters seeded by migration 0020 (W-3).
OUR_PARAMETERS = {'ph', 'dissolved_oxygen', 'water_temperature', 'specific_conductance', 'chloride', 'nitrate_n',
                  'nitrate_nitrite_n', 'total_dissolved_solids', 'iron', 'turbidity', 'alkalinity', 'phosphorus',
                  'arsenic'}
SEEDED_CLASSES = {'AA(T)', 'A', 'A(T)', 'B', 'B(T)', 'C', 'C(T)', 'C(TS)', 'D', 'GA'}   # migration 0022

BASE = Result(organization='21NYDECA_WQX', activity_id='21NYDECA_WQX-1', activity_type='Sample-Routine',
              site_id='21NYDECA_WQX-24832', observed_at=datetime(2024, 7, 10, 13, 45, tzinfo=timezone.utc),
              characteristic='Chloride', fraction='Total', value='74100', unit='ug/L', detection='', limit_value='',
              limit_unit='', status='Accepted', value_type='Actual', usgs_pcode='', measure_qualifier='')


def result(**kw):
    return replace(BASE, **kw)


def usgs(characteristic, fraction, value, unit, pcode, **kw):
    return result(organization='USGS-NY', activity_id='nwisny.01.01603683', site_id='USGS-421300078160001',
                  characteristic=characteristic, fraction=fraction, value=value, unit=unit, usgs_pcode=pcode, **kw)


class RuleTableTests(SimpleTestCase):
    def test_every_rule_loads_one_of_our_parameters_or_says_why_not(self):
        for rule in RULES:
            with self.subTest(rule=rule):
                if rule.parameter:
                    self.assertIn(rule.parameter, OUR_PARAMETERS)
                    self.assertFalse(rule.reason)
                else:
                    self.assertTrue(rule.reason)
        self.assertEqual({r.parameter for r in RULES if r.parameter}, OUR_PARAMETERS)

    def test_no_two_rules_claim_the_same_spelling(self):
        keys = [(r.characteristic, r.fraction, r.unit, r.pcode) for r in RULES]
        self.assertEqual(len(keys), len(set(keys)))


class MappedMeasureTests(SimpleTestCase):
    def assertReads(self, res, parameter, value, priority=1):
        out = interpret(res)
        self.assertIsInstance(out, Reading, out)
        self.assertEqual((out.parameter, out.value, out.priority), (parameter, Decimal(value), priority))

    def test_dec_spellings_with_unit_conversion(self):
        cases = [  # (characteristic, fraction, value, unit) -> (parameter, value in canonical unit)
            (('pH', '', '7.49', 'None'), ('ph', '7.49')),
            (('Dissolved oxygen (DO)', '', '9.1', 'mg/L'), ('dissolved_oxygen', '9.1')),
            (('Temperature', '', '18.2', 'deg C'), ('water_temperature', '18.2')),
            (('Specific conductance', '', '748', 'uS/cm'), ('specific_conductance', '748')),
            (('Chloride', 'Total', '74100', 'ug/L'), ('chloride', '74.1')),
            (('Nitrate', 'Total', '13', 'ug/L'), ('nitrate_n', '0.013')),
            (('Nitrate + Nitrite', 'Total', '2690', 'ug/L'), ('nitrate_nitrite_n', '2.69')),
            (('Total dissolved solids', 'Dissolved', '147', 'mg/L'), ('total_dissolved_solids', '147')),
            (('Iron', 'Total', '3540', 'ug/L'), ('iron', '3540')),
            (('Turbidity', 'Total', '178', 'NTU'), ('turbidity', '178')),
            (('Alkalinity', 'Total', '207000', 'ug/L'), ('alkalinity', '207')),
            (('Phosphorus', 'Total', '0.348', 'mg/L'), ('phosphorus', '0.348')),
            (('Arsenic', 'Total', '4.1', 'ug/L'), ('arsenic', '4.1')),
        ]
        for (char, frac, value, unit), (parameter, expected) in cases:
            with self.subTest(char=char):
                self.assertReads(result(characteristic=char, fraction=frac, value=value, unit=unit), parameter, expected)

    def test_other_organizations_write_temperature_water(self):
        self.assertReads(result(organization='CHESAPEAKEMONITORINGCOOP', characteristic='Temperature, water',
                                fraction='', value='-0.3', unit='deg C'), 'water_temperature', '-0.3')

    def test_usgs_spellings_by_parameter_code(self):
        cases = [
            (('pH', 'Total', '6.7', 'std units', '00400'), ('ph', '6.7', 1)),
            (('pH', 'Total', '7.3', 'std units', '00403'), ('ph', '7.3', 2)),
            (('Oxygen', 'Dissolved', '3.6', 'mg/l', '00300'), ('dissolved_oxygen', '3.6', 1)),
            (('Oxygen', 'Dissolved', '0.3', 'mg/l', '62971'), ('dissolved_oxygen', '0.3', 2)),
            (('Temperature, water', '', '12.1', 'deg C', '00010'), ('water_temperature', '12.1', 1)),
            (('Specific conductance', 'Total', '620', 'uS/cm @25C', '00095'), ('specific_conductance', '620', 1)),
            (('Specific conductance', 'Total', '624', 'uS/cm @25C', '90095'), ('specific_conductance', '624', 2)),
            (('Chloride', 'Dissolved', '119', 'mg/l', '00940'), ('chloride', '119', 1)),
            (('Nitrate', 'Dissolved', '1.71', 'mg/l as N', '00618'), ('nitrate_n', '1.71', 1)),
            (('Inorganic nitrogen (nitrate and nitrite)', 'Dissolved', '1.95', 'mg/l as N', '00631'),
             ('nitrate_nitrite_n', '1.95', 1)),
            (('Total dissolved solids', 'Dissolved', '336', 'mg/l', '70300'), ('total_dissolved_solids', '336', 1)),
            (('Total dissolved solids', 'Dissolved', '322', 'mg/l', '70301'), ('total_dissolved_solids', '322', 2)),
            (('Iron', 'Recoverable', '2510', 'ug/l', '01045'), ('iron', '2510', 1)),
            (('Alkalinity', 'Total', '242', 'mg/l CaCO3', '90410'), ('alkalinity', '242', 1)),
            (('Arsenic', 'Total', '2.8', 'ug/l', '01002'), ('arsenic', '2.8', 1)),
        ]
        for (char, frac, value, unit, pcode), (parameter, expected, priority) in cases:
            with self.subTest(pcode=pcode):
                self.assertReads(usgs(char, frac, value, unit, pcode), parameter, expected, priority)

    def test_record_id_is_the_visit_and_our_parameter(self):
        self.assertEqual(interpret(usgs('pH', 'Total', '6.7', 'std units', '00400')).record_id, 'nwisny.01.01603683:ph')

    def test_lab_samples_are_marked_so_they_win_a_tie_over_field_readings(self):
        """D69: DEC turbidity was measured by probe and in the lab at the same visit."""
        lab = interpret(result(characteristic='Turbidity', value='3.2', unit='NTU'))
        field = interpret(result(characteristic='Turbidity', value='3.93', unit='NTU', activity_type='Field Msr/Obs'))
        self.assertEqual((lab.lab, field.lab, lab.priority, field.priority), (True, False, 1, 1))


class LeftOutAndUnknownTests(SimpleTestCase):
    def assertSkips(self, res, kind, reason_part=''):
        out = interpret(res)
        self.assertIsInstance(out, Skip, out)
        self.assertEqual(out.kind, kind)
        self.assertIn(reason_part, out.reason)
        return out

    def test_known_measures_we_leave_out_say_why(self):
        self.assertSkips(usgs('Nitrate', 'Dissolved', '7.57', 'mg/l asNO3', '71851'), 'left_out', 'expressed as NO3')
        self.assertSkips(usgs('Iron', 'Dissolved', '2510', 'ug/l', '01046'), 'left_out', 'different measure')
        self.assertSkips(result(organization='CENAB', characteristic='Nitrate', value='1.02', unit='mg/L'),
                         'left_out', 'basis')
        self.assertSkips(result(characteristic='Dissolved oxygen saturation', fraction='', value='98', unit='%'),
                         'left_out', 'percent saturation')

    def test_a_new_spelling_of_a_measure_we_load_is_reported_not_guessed(self):
        out = self.assertSkips(result(characteristic='Chloride', value='74.1', unit='mg/L'), 'unmapped')
        self.assertEqual(out.reason, 'Chloride, Total, mg/L')

    def test_measures_outside_the_13_are_counted_only(self):
        self.assertSkips(result(characteristic='Atrazine', value='0.01', unit='ug/L'), 'other', 'Atrazine')
        self.assertSkips(result(characteristic='Nitrite', value='10', unit='ug/L'), 'other')

    def test_quality_control_samples_are_skipped(self):
        self.assertSkips(result(activity_type='Quality Control Sample-Field Blank'), 'qc')


class ValueTests(SimpleTestCase):
    def test_a_non_detect_is_its_limit_flagged_below(self):
        """W-1, D70: DEC writes no result unit on a non-detect; the limit's unit decides the rule and conversion."""
        out = interpret(result(value='', unit='', detection='Not Detected', limit_value='2000', limit_unit='ug/L',
                               measure_qualifier='U'))
        self.assertEqual((out.parameter, out.value, out.flags, out.unknown_codes),
                         ('chloride', Decimal('2'), {'<'}, frozenset()))

    def test_non_detects_without_a_limit_or_with_other_conditions_are_rejected(self):
        cases = {
            ('Not Detected', ''): 'not detected, without a detection limit',
            ('Systematic Contamination', ''): "detection condition 'Systematic Contamination'",
            ('Detected Not Quantified', '1'): "detection condition 'Detected Not Quantified'",
        }
        for (condition, limit), reason in cases.items():
            with self.subTest(condition=condition):
                out = interpret(result(value='', detection=condition, limit_value=limit, limit_unit='ug/L'))
                self.assertEqual((out.kind, out.reason, out.parameter), ('rejected', reason, 'chloride'))

    def test_statuses(self):
        for status, ours in (('Accepted', 'validated'), ('Final', 'validated'), ('Preliminary', 'provisional')):
            self.assertEqual(interpret(result(status=status)).status, ours, status)
        out = interpret(result(status='Rejected'))
        self.assertEqual((out.kind, out.reason), ('rejected', "status 'Rejected'"))

    def test_estimates_become_e_and_unknown_codes_are_kept_for_the_warning(self):
        """D71: J, J+ and value type Estimated -> e; CON adds nothing; ISAC is reported."""
        flags = lambda **kw: (interpret(result(**kw)).flags, interpret(result(**kw)).unknown_codes)
        self.assertEqual(flags(measure_qualifier='J'), ({'e'}, frozenset()))
        self.assertEqual(flags(measure_qualifier='J+', value_type='Estimated'), ({'e'}, frozenset()))
        self.assertEqual(flags(value_type='Estimated'), ({'e'}, frozenset()))
        self.assertEqual(flags(measure_qualifier='CON'), (frozenset(), frozenset()))
        self.assertEqual(flags(measure_qualifier='ISAC'), (frozenset(), {'ISAC'}))
        self.assertEqual(flags(measure_qualifier='CON; J'), ({'e'}, frozenset()))

    def test_unreadable_values_and_times_are_rejected(self):
        self.assertEqual(interpret(result(value='n/a')).reason, "not a number ('n/a')")
        self.assertEqual(interpret(result(value='NaN')).reason, "not a number ('NaN')")
        self.assertEqual(interpret(result(observed_at=None)).reason, 'unreadable date or time zone')

    def test_values_keep_six_decimal_places(self):
        self.assertEqual(interpret(result(characteristic='Nitrate', value='0.4', unit='ug/L')).value,
                         Decimal('0.000400'))


class SavedResponseTests(SimpleTestCase):
    def test_the_saved_allegany_excerpt(self):
        """The client's real fixture, end to end: DEC field pH, a DEC turbidity non-detect, one USGS visit."""
        c, _ = client(csv_response(RESULTS, 'total-result-count'))
        results, _ = c.results('36003', date(2016, 1, 1))
        got = [(o.parameter, o.value, sorted(o.flags), o.priority) if isinstance(o, Reading) else (o.kind,)
               for o in map(interpret, results)]
        self.assertEqual(got, [
            ('ph', Decimal('7.49'), [], 1),
            ('turbidity', Decimal('1'), ['<'], 1),
            ('ph', Decimal('6.7'), [], 1),
            ('ph', Decimal('7.3'), [], 2),
            ('nitrate_n', Decimal('1.71'), [], 1),
            ('left_out',),
        ])


class SiteTypeTests(SimpleTestCase):
    def test_wells_are_groundwater_wells_everything_else_water_quality(self):
        """D72 (Kayden, Nov 24)."""
        self.assertEqual(site_type('Well'), 'groundwater_well')
        for other in ('River/Stream', 'Reservoir', 'Spring', ''):
            self.assertEqual(site_type(other), 'water_quality_site', other)


class WaterClassTableTests(SimpleTestCase):
    CITATION = re.compile(r'^6 NYCRR (801\.4|802\.4|811\.6|821\.6) Table I, item \d+(\.\d+)?$')

    def test_every_listed_site_has_a_seeded_class_and_a_table_item(self):
        self.assertEqual(len(SURFACE), 37)
        for site, (code, citation) in SURFACE.items():
            with self.subTest(site=site):
                self.assertIn(code, SEEDED_CLASSES - {'GA'})
                self.assertRegex(citation, self.CITATION)

    def test_decisions_of_nov_24(self):
        self.assertEqual(SURFACE['21NYDECA_WQX-24832'], ('C(T)', '6 NYCRR 821.6 Table I, item 5'))   # Wellsville
        self.assertNotIn('21NYDECA_WQX-48100', SURFACE)                                            # Spring Mills Creek
        self.assertIsNone(water_class_for('21NYDECA_WQX-48100', 'water_quality_site'))

    def test_wells_are_ga_by_rule(self):
        self.assertEqual(water_class_for('USGS-421300078160001', 'groundwater_well'), ('GA', '6 NYCRR 701.15'))
        self.assertEqual(GROUNDWATER, ('GA', '6 NYCRR 701.15'))
        self.assertEqual(water_class_for('21NYDECA_WQX-24799', 'water_quality_site'),
                         ('C(TS)', '6 NYCRR 821.6 Table I, item 393'))

    def test_citations_fit_the_site_column(self):
        """Site.water_class_citation holds 200 characters."""
        self.assertLessEqual(max(len(c) for _, c in SURFACE.values()), 200)


class WaterClassTableAgainstSeedTests(TestCase):
    databases = {'migrator'}

    def test_every_class_in_the_table_exists(self):
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')
        codes = set(WaterClass.objects.using('migrator').values_list('code', flat=True))
        self.assertLessEqual({code for code, _ in SURFACE.values()} | {GROUNDWATER[0]}, codes)
        self.assertEqual(SEEDED_CLASSES - codes, set())
