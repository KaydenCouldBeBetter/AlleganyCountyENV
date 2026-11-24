from django.db import migrations

# Reference rows for the Water Quality Portal importer (R3; docs/session-6-importers-plan.md section 6, W-1, W-3).
# envdb_import can only read reference tables, so everything it maps to must exist first.

# Citation from the WQP User Guide ("Cite the Water Quality Portal"), read Nov 24, 2026. WQP states no licence;
# USGS-authored data are public domain, and USGS notes data may be provisional and subject to revision.
SOURCE = {
    'name': 'Water Quality Portal',
    'home_url': 'https://www.waterqualitydata.us',
    'terms': 'No licence is stated; cite the portal as below. Data come from many providers (here NYS DEC, USGS, '
             'the Chesapeake Monitoring Cooperative and the U.S. Army Corps of Engineers); USGS-authored data are '
             'public domain and may be provisional.',
    'terms_url': 'https://www.waterqualitydata.us/portal_userguide/',
    'attribution': 'Water-quality data: Water Quality Portal, National Water Quality Monitoring Council, USGS and '
                   'EPA, https://doi.org/10.5066/P9QRKUVJ. Data from NYS DEC, USGS and other providers.',
}

# The basis is part of the unit, so it travels with every value (DEC's basis was read from WQX 3.0, plan section 6).
UNITS = [
    ('milligrams per litre', 'mg/L'),
    ('milligrams per litre as nitrogen', 'mg/L as N'),
    ('milligrams per litre as phosphorus', 'mg/L as P'),
    ('milligrams per litre as calcium carbonate', 'mg/L as CaCO3'),
    ('micrograms per litre', 'µg/L'),
    ('degrees Celsius', '°C'),
    ('microsiemens per centimetre at 25 °C', 'µS/cm'),
    ('nephelometric turbidity units', 'NTU'),
    ('standard pH units', 'pH units'),
]

# Plausible ranges are physical limits, not fitted to the data (checked by the observation_check_range trigger).
# Allegany since 2016, after unit conversion, is in the comments. Values outside are rejected and reported.
PARAMETERS = [
    # code, name, unit symbol, min, max
    ('ph', 'pH', 'pH units', 0, 14),                                          # 6.05 to 9.02
    # 25 mg/L is above any natural stream; one Army Corps reading of 30.7 (CENAB-1ALM3, 2016) is rejected.
    ('dissolved_oxygen', 'Dissolved oxygen', 'mg/L', 0, 25),                  # 5.14 to 30.7
    ('water_temperature', 'Water temperature', '°C', -5, 45),                 # -0.3 to 28.6
    ('specific_conductance', 'Specific conductance', 'µS/cm', 0, 20000),      # 37.4 to 1,266
    ('chloride', 'Chloride', 'mg/L', 0, 20000),                               # 1.41 to 119
    ('nitrate_n', 'Nitrate', 'mg/L as N', 0, 100),                            # 0.013 to 2.45
    ('nitrate_nitrite_n', 'Nitrate + nitrite', 'mg/L as N', 0, 100),          # 0.013 to 2.69
    ('total_dissolved_solids', 'Total dissolved solids', 'mg/L', 0, 50000),   # 20 to 470
    ('iron', 'Iron', 'µg/L', 0, 200000),                                      # 10 to 3,540
    ('turbidity', 'Turbidity', 'NTU', 0, 4000),                               # 1 to 178
    ('alkalinity', 'Alkalinity', 'mg/L as CaCO3', 0, 2000),                   # 28.5 to 249
    ('phosphorus', 'Total phosphorus', 'mg/L as P', 0, 100),                  # 0.006 to 0.348
    ('arsenic', 'Arsenic', 'µg/L', 0, 10000),                                 # 0.2 to 4.1
]


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to envdb_migrator,
    # whose permissive policy applies. SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    DataSource = apps.get_model('core', 'DataSource')
    Unit = apps.get_model('core', 'Unit')
    Parameter = apps.get_model('core', 'Parameter')

    DataSource.objects.using(alias).get_or_create(name=SOURCE['name'], defaults=SOURCE)
    units = {symbol: Unit.objects.using(alias).get_or_create(symbol=symbol, defaults={'name': name})[0]
             for name, symbol in UNITS}
    for code, name, symbol, low, high in PARAMETERS:
        Parameter.objects.using(alias).get_or_create(code=code, defaults={
            'name': name, 'canonical_unit': units[symbol], 'plausible_min': low, 'plausible_max': high})


def unseed(apps, schema_editor):
    # Fails (PROTECT) once observations or sites use these rows; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'Parameter').objects.using(alias).filter(code__in=[p[0] for p in PARAMETERS]).delete()
    apps.get_model('core', 'Unit').objects.using(alias).filter(symbol__in=[s for _, s in UNITS]).delete()
    apps.get_model('core', 'DataSource').objects.using(alias).filter(name=SOURCE['name']).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0019_seed_dec_spills_source')]
    operations = [migrations.RunPython(seed, unseed)]
