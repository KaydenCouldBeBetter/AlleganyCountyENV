from django.db import migrations

# Reference rows the first importers need (session 4, step 1). More parameters, units and
# sources are added by the migration that introduces each importer, not here.

SOURCES = [
    {
        'name': 'Census TIGER/Line 2025',
        'home_url': 'https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html',
        'terms': 'Public domain (CC0 1.0). No restrictions on use.',
        'terms_url': 'https://creativecommons.org/publicdomain/zero/1.0/',
        'attribution': 'Town boundaries: U.S. Census Bureau, TIGER/Line Shapefiles (2025).',
    },
    {
        'name': 'USGS Water Data APIs',
        'home_url': 'https://api.waterdata.usgs.gov',
        'terms': 'USGS-authored data are in the public domain. Credit the U.S. Geological Survey as the source.',
        'terms_url': 'https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits',
        'attribution': 'Streamflow data: U.S. Geological Survey, National Water Information System. '
                       'Provisional data are subject to revision.',
    },
]

UNIT = {'name': 'cubic feet per second', 'symbol': 'ft³/s'}

# USGS parameter code 00060 (discharge). The importer maps 00060 to this code.
# 0 to 100,000 ft³/s: the observation_check_range trigger refuses anything outside it, which
# catches USGS "no data" sentinels (e.g. -999999) and unit mistakes. Real floods in the county
# are well below the maximum.
PARAMETER = {'code': 'streamflow', 'name': 'Streamflow (discharge)', 'plausible_min': 0, 'plausible_max': 100000}


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # These tables are under forced RLS and the connection runs as the owner, which has no
    # policy (D41). Dropping to the login role envdb_migrator matches its permissive policy.
    # SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')

    DataSource = apps.get_model('core', 'DataSource')
    Unit = apps.get_model('core', 'Unit')
    Parameter = apps.get_model('core', 'Parameter')

    for src in SOURCES:
        DataSource.objects.using(alias).get_or_create(name=src['name'], defaults=src)
    unit, _ = Unit.objects.using(alias).get_or_create(symbol=UNIT['symbol'], defaults=UNIT)
    Parameter.objects.using(alias).get_or_create(
        code=PARAMETER['code'], defaults={**PARAMETER, 'canonical_unit': unit})


def unseed(apps, schema_editor):
    # Fails (PROTECT) if observations or sites already use these rows; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'Parameter').objects.using(alias).filter(code=PARAMETER['code']).delete()
    apps.get_model('core', 'Unit').objects.using(alias).filter(symbol=UNIT['symbol']).delete()
    apps.get_model('core', 'DataSource').objects.using(alias).filter(name__in=[s['name'] for s in SOURCES]).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0009_rls_and_grants')]
    operations = [migrations.RunPython(seed, unseed)]
