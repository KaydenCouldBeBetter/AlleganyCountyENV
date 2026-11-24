from django.db import migrations

# Data source for the DEC wells importer (R5; core/importers/dec_wells.py, decisions D63-D65).
# Terms checked Nov 23, 2026: OPEN-NY Terms of Use (data.ny.gov). They require no attribution, but every source
# here carries attribution text (requirements section 3), so DEC's Division of Mineral Resources is credited as
# the dataset's own page names it. The terms forbid using the State seal and graphics; we use neither.
SOURCE = {
    'name': 'NYS DEC Oil, Gas & Other Regulated Wells',
    'home_url': 'https://data.ny.gov/Energy-Environment/Oil-Gas-Other-Regulated-Wells-Beginning-1860/szye-wmt3',
    'terms': 'OPEN-NY Terms of Use: free to use and redistribute; attribution is not required. Provided as is, '
             'without warranty. DEC notes the data may contain errors.',
    'terms_url': 'https://data.ny.gov/download/77gx-ii52/application%2Fpdf',
    'attribution': 'Well data: New York State Department of Environmental Conservation, Division of Mineral '
                   'Resources, via data.ny.gov.',
}


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to envdb_migrator,
    # whose permissive policy applies. SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).get_or_create(name=SOURCE['name'], defaults=SOURCE)


def unseed(apps, schema_editor):
    # Fails (PROTECT) once wells use this source; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).filter(name=SOURCE['name']).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0015_series_last_reported')]
    operations = [migrations.RunPython(seed, unseed)]
