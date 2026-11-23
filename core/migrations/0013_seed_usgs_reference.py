from django.db import migrations

# Reference rows for the USGS daily-values importer (docs/session-5-usgs-importer-plan.md, section 4).
# envdb_import can only read reference tables, so everything it maps to must exist first.

UNIT = {'name': 'feet', 'symbol': 'ft'}

# Plausible ranges are judgment calls (checked by the observation_check_range trigger):
# - groundwater_depth: depth to water below land surface. Negative means water stands above the surface
#   (Ag-262 near Belmont reached -1.75 ft). County wells read 2.7 to 7.3 ft since 2016.
# - gage_height: stream stage against a local datum, so no standard applies. Root Creek at Bolivar read
#   0.05 to 1.63 ft (daily means) since 2016.
PARAMETERS = [
    {'code': 'groundwater_depth', 'name': 'Depth to water below land surface', 'plausible_min': -100, 'plausible_max': 1000},
    {'code': 'gage_height', 'name': 'Gage height (stream stage)', 'plausible_min': -10, 'plausible_max': 50},
]

# Short NWIS-style codes (the column holds 10 characters). The importer maps the API's words to these:
# approval_status Provisional/Approved -> P/A; qualifier ESTIMATED -> e, ICE -> Ice, REVISED -> R,
# GREATERTHAN -> >, LESSTHAN -> <, EQUIP -> Eqp.
QUALIFIERS = [
    ('P', 'Provisional: not yet approved by USGS and subject to revision'),
    ('A', 'Approved by USGS for publication'),
    ('e', 'Estimated value'),
    ('Ice', 'Affected by ice'),
    ('R', 'Revised by USGS after earlier publication'),
    ('>', 'Actual value is greater than the value shown'),
    ('<', 'Actual value is less than the value shown'),
    ('Eqp', 'Affected by equipment malfunction'),
]


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to envdb_migrator,
    # whose permissive policy applies. SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')

    Unit = apps.get_model('core', 'Unit')
    Parameter = apps.get_model('core', 'Parameter')
    Qualifier = apps.get_model('core', 'Qualifier')

    unit, _ = Unit.objects.using(alias).get_or_create(symbol=UNIT['symbol'], defaults=UNIT)
    for p in PARAMETERS:
        Parameter.objects.using(alias).get_or_create(code=p['code'], defaults={**p, 'canonical_unit': unit})
    for code, meaning in QUALIFIERS:
        Qualifier.objects.using(alias).get_or_create(code=code, defaults={'meaning': meaning})


def unseed(apps, schema_editor):
    # Fails (PROTECT) once observations use these rows; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'Qualifier').objects.using(alias).filter(code__in=[c for c, _ in QUALIFIERS]).delete()
    apps.get_model('core', 'Parameter').objects.using(alias).filter(code__in=[p['code'] for p in PARAMETERS]).delete()
    apps.get_model('core', 'Unit').objects.using(alias).filter(symbol=UNIT['symbol']).delete()


class Migration(migrations.Migration):
    # Numbered after the analysis work merged from the Mac (0011_analysis, 0012_audit_user_index).
    dependencies = [('core', '0012_audit_user_index')]
    operations = [migrations.RunPython(seed, unseed)]
