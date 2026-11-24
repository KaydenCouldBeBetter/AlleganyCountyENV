from datetime import date

from django.db import migrations

# Water classes and numeric standards (R4; docs/session-6-water-quality-plan.md section 3; D74, D75, D77).
# Every value was typed from the regulation text (6 NYCRR, read Nov 24, 2026), never from memory.
# Admins keep these rows up to date in the admin (US-20); a class added later needs its standards added too.

# Classes in Allegany's waters (DEC Water Quality Classifications layer, Nov 2026) plus GA for groundwater.
# (T)/(TS) are the trout and trout-spawning designations of 701.25.
CLASSES = [
    ('AA(T)', 'Class AA fresh surface water, trout waters: drinking water source (disinfection only), '
              'recreation and fishing', '6 NYCRR 701.5; 701.25(a)'),
    ('A', 'Class A fresh surface water: drinking water source, primary and secondary contact recreation, '
          'fishing', '6 NYCRR 701.6'),
    ('A(T)', 'Class A fresh surface water, trout waters', '6 NYCRR 701.6; 701.25(a)'),
    ('B', 'Class B fresh surface water: primary and secondary contact recreation, fishing', '6 NYCRR 701.7'),
    ('B(T)', 'Class B fresh surface water, trout waters', '6 NYCRR 701.7; 701.25(a)'),
    ('C', 'Class C fresh surface water: fishing; fish, shellfish and wildlife propagation and survival',
     '6 NYCRR 701.8'),
    ('C(T)', 'Class C fresh surface water, trout waters', '6 NYCRR 701.8; 701.25(a)'),
    ('C(TS)', 'Class C fresh surface water, trout spawning waters', '6 NYCRR 701.8; 701.25(b)'),
    ('D', 'Class D fresh surface water: fishing; natural conditions do not support fish propagation',
     '6 NYCRR 701.9'),
    ('GA', 'Class GA fresh groundwater: source of potable water supply', '6 NYCRR 701.15'),
]

# Groups as the regulation writes them, expanded to our class codes.
FRESH = ('AA(T)', 'A', 'A(T)', 'B', 'B(T)', 'C', 'C(T)', 'C(TS)')   # 703.3 "AA, A, B, C"
DRINKING = ('AA(T)', 'A', 'A(T)')                                   # 703.5 "A, A-S, AA, AA-S"
NON_TROUT = ('A', 'B', 'C')
TROUT = ('AA(T)', 'A(T)', 'B(T)', 'C(T)')

VALUE = ('value', 'single_sample')        # each reading ("at any time", or a plain maximum)
DAILY = ('daily_mean', 'daily_average')   # "minimum daily average"

# In force since at least the 2008 amendments to Parts 700-706 (effective June 12, 2008). Later amendments
# (2019, 2020, 2021, 2023, 2025) concern saline waters and bacteria only, so these values have not changed since.
EFFECTIVE_FROM = date(2008, 6, 12)

# (parameter code, classes, comparator, limit in the parameter's canonical unit, statistic, citation)
STANDARDS = [
    # 703.3 pH: AA, A, B, C, GA "not less than 6.5 nor more than 8.5"; D "not less than 6.0 nor more than 9.5".
    ('ph', FRESH + ('GA',), 'min', '6.5', VALUE, '6 NYCRR 703.3 (pH)'),
    ('ph', FRESH + ('GA',), 'max', '8.5', VALUE, '6 NYCRR 703.3 (pH)'),
    ('ph', ('D',), 'min', '6.0', VALUE, '6 NYCRR 703.3 (pH)'),
    ('ph', ('D',), 'max', '9.5', VALUE, '6 NYCRR 703.3 (pH)'),
    # 703.3 dissolved oxygen, AA, A, B, C. Non-trout: minimum daily average 5.0, at no time less than 4.0.
    ('dissolved_oxygen', NON_TROUT, 'min', '5.0', DAILY, '6 NYCRR 703.3 (dissolved oxygen, nontrout waters)'),
    ('dissolved_oxygen', NON_TROUT, 'min', '4.0', VALUE, '6 NYCRR 703.3 (dissolved oxygen, nontrout waters)'),
    # Trout (T): minimum daily average 6.0, at no time less than 5.0.
    ('dissolved_oxygen', TROUT, 'min', '6.0', DAILY, '6 NYCRR 703.3 (dissolved oxygen, trout waters)'),
    ('dissolved_oxygen', TROUT, 'min', '5.0', VALUE, '6 NYCRR 703.3 (dissolved oxygen, trout waters)'),
    # Trout spawning (TS): not less than 7.0. 701.25(b): the trout-water standards apply too; of those, only the
    # daily average 6.0 is a separate check (at no time < 5.0 is already implied by never < 7.0).
    ('dissolved_oxygen', ('C(TS)',), 'min', '7.0', VALUE, '6 NYCRR 703.3 (dissolved oxygen, trout spawning waters)'),
    ('dissolved_oxygen', ('C(TS)',), 'min', '6.0', DAILY, '6 NYCRR 703.3 (dissolved oxygen, trout waters); 701.25(b)'),
    # D: not less than 3.0 at any time. GA has no dissolved oxygen standard.
    ('dissolved_oxygen', ('D',), 'min', '3.0', VALUE, '6 NYCRR 703.3 (dissolved oxygen)'),
    # 703.3 dissolved solids: AA, A, B, C, GA "in no case shall it exceed 500 mg/L".
    ('total_dissolved_solids', FRESH + ('GA',), 'max', '500', VALUE, '6 NYCRR 703.3 (dissolved solids)'),
    # 703.3 turbidity: GA "shall not exceed 5 nephelometric units". Surface waters: narrative only (703.2, D77).
    ('turbidity', ('GA',), 'max', '5', VALUE, '6 NYCRR 703.3 (turbidity)'),
    # 703.5 Table 1, standards in ug/L, here in the canonical units seeded by 0020.
    ('chloride', DRINKING + ('GA',), 'max', '250', VALUE, '6 NYCRR 703.5 Table 1 (chloride, 250,000 ug/L, H(WS))'),
    ('nitrate_n', DRINKING + ('GA',), 'max', '10', VALUE,
     '6 NYCRR 703.5 Table 1 (nitrate as N, 10,000 ug/L, H(WS))'),
    ('nitrate_nitrite_n', DRINKING + ('GA',), 'max', '10', VALUE,
     '6 NYCRR 703.5 Table 1 (nitrate and nitrite as N, 10,000 ug/L, H(WS))'),
    # Iron 300 ug/L. GA's "Iron and Manganese" 500 ug/L sum is not compared: manganese is not loaded (D75).
    ('iron', DRINKING + ('GA',), 'max', '300', VALUE, '6 NYCRR 703.5 Table 1 (iron, E(WS))'),
    # Arsenic: where several types apply to a class, the most stringent applies (703.5(b)).
    # A, AA: 50 H(WS) beats 150 A(C) and 340 A(A). B, C: 150 A(C) beats 340 A(A). D: 340 A(A). GA: 25 H(WS).
    # The A(C) and A(A) values are for the dissolved form; total arsenic is compared with them (D75, conservative).
    ('arsenic', DRINKING, 'max', '50', VALUE, '6 NYCRR 703.5 Table 1 (arsenic, H(WS))'),
    ('arsenic', ('B', 'B(T)', 'C', 'C(T)', 'C(TS)'), 'max', '150', VALUE,
     '6 NYCRR 703.5 Table 1 (arsenic, A(C), dissolved form)'),
    ('arsenic', ('D',), 'max', '340', VALUE, '6 NYCRR 703.5 Table 1 (arsenic, A(A), dissolved form)'),
    ('arsenic', ('GA',), 'max', '25', VALUE, '6 NYCRR 703.5 Table 1 (arsenic, H(WS))'),
]


def rows():
    """Yield one dict per standard row (73): the spec above expanded to single classes."""
    for parameter, classes, comparator, limit, (statistic, averaging), citation in STANDARDS:
        for water_class in classes:
            yield {'parameter': parameter, 'water_class': water_class, 'comparator': comparator, 'limit_value': limit,
                   'compare_statistic': statistic, 'averaging_period': averaging, 'citation': citation}


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to envdb_migrator,
    # whose permissive policy applies. SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    WaterClass = apps.get_model('core', 'WaterClass')
    Parameter = apps.get_model('core', 'Parameter')
    Standard = apps.get_model('core', 'Standard')

    classes = {code: WaterClass.objects.using(alias).get_or_create(
                   code=code, defaults={'description': description, 'citation': citation})[0]
               for code, description, citation in CLASSES}
    parameters = Parameter.objects.using(alias).in_bulk(field_name='code')
    for row in rows():
        # The exclusion constraint's key, so a re-run finds the row instead of colliding with it.
        Standard.objects.using(alias).get_or_create(
            parameter=parameters[row['parameter']], water_class=classes[row['water_class']],
            comparator=row['comparator'], averaging_period=row['averaging_period'], effective_from=EFFECTIVE_FROM,
            defaults={'limit_value': row['limit_value'], 'compare_statistic': row['compare_statistic'],
                      'citation': row['citation']})


def unseed(apps, schema_editor):
    # Removes exactly the seeded standards, then the classes. Fails (PROTECT) while a site still uses one of these
    # classes; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    Standard = apps.get_model('core', 'Standard')
    for row in rows():
        Standard.objects.using(alias).filter(
            parameter__code=row['parameter'], water_class__code=row['water_class'], comparator=row['comparator'],
            averaging_period=row['averaging_period'], effective_from=EFFECTIVE_FROM).delete()
    apps.get_model('core', 'WaterClass').objects.using(alias).filter(code__in=[c[0] for c in CLASSES]).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0021_site_source_id_length')]
    operations = [migrations.RunPython(seed, unseed)]
