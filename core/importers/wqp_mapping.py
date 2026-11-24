"""Water Quality Portal results -> our parameters, values and flags (R3; decisions D69-D72).

No database access: interpret() turns one core.importers.wqp.Result into a Reading to load, or a Skip saying why not.
The loader (core/importers/wqp_loader.py) adds what needs the database: plausible ranges, sites and writes.
Mapping researched on the Allegany download of Nov 24, 2026: docs/session-6-water-quality-plan.md section 2.

A rule matches on (characteristic, fraction, unit as written, USGS parameter code). A fraction of None matches any,
including none. For a non-detect the value is empty, so the unit is the detection limit's. USGS rows always carry a
parameter code; other organizations never do (''), so one rule never matches both.
"""
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

UG_TO_MG = Decimal('0.001')
SIX_PLACES = Decimal('0.000001')   # Observation.value has 6 decimal places


@dataclass(frozen=True)
class Rule:
    characteristic: str
    fraction: str | None      # None: any
    unit: str                 # as WQP writes it ('ug/L', 'mg/l as N', 'None' for pH)
    pcode: str                # USGS parameter code; '' for other organizations
    parameter: str | None     # our Parameter.code; None = a known measure we leave out (reported with its reason)
    factor: Decimal = Decimal(1)
    priority: int = 1         # D69: within one visit the lowest wins; a higher one is used only when it is missing
    reason: str = ''          # why a left-out measure is left out


R = Rule
RULES = [
    # pH. DEC, CMC and CENAB write the unit 'None'. USGS: field pH, else lab pH.
    R('pH', None, 'None', '', 'ph'),
    R('pH', None, 'std units', '00400', 'ph'),
    R('pH', None, 'std units', '00403', 'ph', priority=2),
    # Dissolved oxygen. USGS calls it 'Oxygen': electrode or luminescence sensor, else gas chromatograph.
    R('Dissolved oxygen (DO)', None, 'mg/L', '', 'dissolved_oxygen'),
    R('Oxygen', 'Dissolved', 'mg/l', '00300', 'dissolved_oxygen'),
    R('Oxygen', 'Dissolved', 'mg/l', '62971', 'dissolved_oxygen', priority=2),
    R('Dissolved oxygen saturation', None, '%', '', None, reason='percent saturation, not a concentration'),
    R('Oxygen', 'Dissolved', '% saturatn', '00301', None, reason='percent saturation, not a concentration'),
    # Water temperature: 'Temperature' at DEC, 'Temperature, water' elsewhere.
    R('Temperature', None, 'deg C', '', 'water_temperature'),
    R('Temperature, water', None, 'deg C', '', 'water_temperature'),
    R('Temperature, water', None, 'deg C', '00010', 'water_temperature'),
    R('Temperature, air', None, 'deg C', '00020', None, reason='air temperature'),
    # Specific conductance (at 25 °C by definition). USGS: field, else lab.
    R('Specific conductance', None, 'uS/cm', '', 'specific_conductance'),
    R('Specific conductance', None, 'uS/cm @25C', '00095', 'specific_conductance'),
    R('Specific conductance', None, 'uS/cm @25C', '90095', 'specific_conductance', priority=2),
    # Chloride: DEC total in ug/L, USGS dissolved in mg/L.
    R('Chloride', 'Total', 'ug/L', '', 'chloride', UG_TO_MG),
    R('Chloride', 'Dissolved', 'mg/l', '00940', 'chloride'),
    # Nitrate as N. DEC's basis (as N) was read from WQX 3.0 (umbrella plan section 6).
    R('Nitrate', 'Total', 'ug/L', '', 'nitrate_n', UG_TO_MG),
    R('Nitrate', 'Dissolved', 'mg/l as N', '00618', 'nitrate_n'),
    R('Nitrate', 'Dissolved', 'mg/l asNO3', '71851', None, reason='the same sample as 00618, expressed as NO3'),
    R('Nitrate', 'Total', 'mg/L', '', None, reason='basis (as N or as NO3) not given'),
    # Nitrate + nitrite as N.
    R('Nitrate + Nitrite', 'Total', 'ug/L', '', 'nitrate_nitrite_n', UG_TO_MG),
    R('Inorganic nitrogen (nitrate and nitrite)', 'Dissolved', 'mg/l as N', '00631', 'nitrate_nitrite_n'),
    # Total dissolved solids. USGS: measured (residue on evaporation), else calculated.
    R('Total dissolved solids', None, 'mg/L', '', 'total_dissolved_solids'),
    R('Total dissolved solids', 'Dissolved', 'mg/l', '70300', 'total_dissolved_solids'),
    R('Total dissolved solids', 'Dissolved', 'mg/l', '70301', 'total_dissolved_solids', priority=2),
    R('Total dissolved solids', 'Dissolved', 'tons/ac ft', '70303', None, reason='a load, not a concentration'),
    # Iron: total (unfiltered). USGS 'Recoverable' is unfiltered; its dissolved iron is a different measure.
    R('Iron', 'Total', 'ug/L', '', 'iron'),
    R('Iron', 'Recoverable', 'ug/l', '01045', 'iron'),
    R('Iron', 'Dissolved', 'ug/l', '01046', None, reason='filtered (dissolved) iron, a different measure'),
    # Turbidity: DEC's lab value wins over its field probe at the same visit (tie-break on activity type, D69).
    R('Turbidity', 'Total', 'NTU', '', 'turbidity'),
    # Alkalinity as CaCO3 (DEC's basis from WQX 3.0).
    R('Alkalinity', 'Total', 'ug/L', '', 'alkalinity', UG_TO_MG),
    R('Alkalinity', 'Total', 'mg/l CaCO3', '90410', 'alkalinity'),
    R('Alkalinity', 'Dissolved', 'mg/l CaCO3', '29801', None, reason='filtered, from the same visit as 90410'),
    R('Alkalinity, carbonate', 'Total', 'mg/L', '', None, reason='carbonate alkalinity, a different measure'),
    # Total phosphorus as P (DEC's basis from WQX 3.0).
    R('Phosphorus', 'Total', 'mg/L', '', 'phosphorus'),
    # Arsenic, total.
    R('Arsenic', 'Total', 'ug/L', '', 'arsenic'),
    R('Arsenic', 'Total', 'ug/l', '01002', 'arsenic'),
]
del R

# Every characteristic a rule names. One of these in a spelling no rule matches is a new unit or fraction for a
# measure we load: reported as unmapped, never guessed (a silent drop could hide a change at the source).
CORE_CHARACTERISTICS = frozenset(r.characteristic for r in RULES)
_BY_KEY = {}
for _rule in RULES:
    _BY_KEY.setdefault((_rule.characteristic, _rule.unit, _rule.pcode), []).append(_rule)

STATUSES = {'Accepted': 'validated', 'Final': 'validated', 'Validated': 'validated', 'Preliminary': 'provisional'}

# WQX MeasureQualifierCode -> our qualifier code (None: understood, no flag). Others are loaded without a flag and
# reported, as D57 (D71).
MEASURE_QUALIFIERS = {
    'J': 'e',      # estimated
    'J+': 'e',     # estimated, may be biased high
    'J-': 'e',     # estimated, may be biased low
    'CON': None,   # value confirmed
    'U': None,     # not detected: the detection condition says so and sets '<'
}

# WQP MonitoringLocationTypeName -> our SiteType code (D72). Everything else is a water-quality site.
SITE_TYPES = {'Well': 'groundwater_well'}


def site_type(station_type):
    return SITE_TYPES.get(station_type, 'water_quality_site')


@dataclass(frozen=True)
class Reading:
    parameter: str
    value: Decimal                  # in the parameter's canonical unit, 6 decimal places
    flags: frozenset                # our qualifier codes, e.g. {'<'} for a non-detect, {'e'} for an estimate
    status: str                     # 'validated' or 'provisional'
    priority: int                   # D69: lower wins within a visit
    lab: bool                       # a sample analysed in a lab (wins a tie over a field measurement)
    record_id: str                  # '<activity id>:<parameter>', unique per visit and parameter (D69)
    unknown_codes: frozenset = field(default_factory=frozenset)   # WQX qualifier codes we do not map (D71)


@dataclass(frozen=True)
class Skip:
    kind: str                       # 'other', 'qc', 'unmapped', 'left_out' or 'rejected'
    reason: str
    parameter: str | None = None    # set for 'rejected': which of our measures lost a value


def match(result):
    """The rule for this result, or None."""
    unit = result.unit if result.value else (result.limit_unit or result.unit)
    for rule in _BY_KEY.get((result.characteristic, unit, result.usgs_pcode), ()):
        if rule.fraction is None or rule.fraction == result.fraction:
            return rule
    return None


def interpret(result):
    """One WQP result -> Reading, or Skip with the reason (D69-D71)."""
    if result.activity_type.startswith('Quality Control'):
        return Skip('qc', result.activity_type)
    if result.characteristic not in CORE_CHARACTERISTICS:
        return Skip('other', result.characteristic)
    rule = match(result)
    if rule is None:
        unit = result.unit or result.limit_unit or 'no unit'
        return Skip('unmapped', f'{result.characteristic}, {result.fraction or "no fraction"}, {unit}'
                                + (f', USGS {result.usgs_pcode}' if result.usgs_pcode else ''))
    if rule.parameter is None:
        return Skip('left_out', f'{result.characteristic}'
                                + (f' (USGS {rule.pcode})' if rule.pcode else '') + f': {rule.reason}')

    def rejected(reason):
        return Skip('rejected', reason, rule.parameter)

    if result.observed_at is None:
        return rejected('unreadable date or time zone')
    status = STATUSES.get(result.status)
    if status is None:
        return rejected(f'status {result.status!r}')

    flags = set()
    if not result.detection:
        raw = result.value
    elif result.detection == 'Not Detected':
        if not result.limit_value:
            return rejected('not detected, without a detection limit')
        raw = result.limit_value
        flags.add('<')                                          # W-1, D70: "below this limit"
    else:
        return rejected(f'detection condition {result.detection!r}')   # e.g. Systematic Contamination

    try:
        value = (Decimal(raw) * rule.factor).quantize(SIX_PLACES)
    except (InvalidOperation, TypeError, ValueError):
        return rejected(f'not a number ({raw!r})')
    if not value.is_finite():
        return rejected(f'not a number ({raw!r})')

    unknown = set()
    for code in filter(None, (c.strip() for c in result.measure_qualifier.replace(',', ';').split(';'))):
        if code not in MEASURE_QUALIFIERS:
            unknown.add(code)
        elif MEASURE_QUALIFIERS[code]:
            flags.add(MEASURE_QUALIFIERS[code])
    if result.value_type == 'Estimated':
        flags.add('e')

    return Reading(parameter=rule.parameter, value=value, flags=frozenset(flags), status=status,
                   priority=rule.priority, lab=result.activity_type.startswith('Sample'),
                   record_id=f'{result.activity_id}:{rule.parameter}', unknown_codes=frozenset(unknown))
