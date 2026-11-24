from django.db import migrations

# Data source for the DEC spills importer (R11; docs/session-6-importers-plan.md section 5; decisions D67, D68).
# Terms checked Nov 24, 2026: OPEN-NY Terms of Use, like 0016 and 0017. Spills have no coordinates: each is placed
# in the town its SWIS code names (D67). The facility-name and street fields are not imported: for private
# dwellings they can name the household (D68).
SOURCE = {
    'name': 'NYS DEC Spill Incidents',
    'home_url': 'https://data.ny.gov/Energy-Environment/Spill-Incidents/u44d-k5fk',
    'terms': 'OPEN-NY Terms of Use: free to use and redistribute; attribution is not required. Provided as is, '
             'without warranty. DEC enters spills as reported and cannot field-check them all. Located by town only.',
    'terms_url': 'https://data.ny.gov/download/77gx-ii52/application%2Fpdf',
    'attribution': 'Spill data: New York State Department of Environmental Conservation, via data.ny.gov.',
}


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to envdb_migrator,
    # whose permissive policy applies. SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).get_or_create(name=SOURCE['name'], defaults=SOURCE)


def unseed(apps, schema_editor):
    # Fails (PROTECT) once spills use this source; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).filter(name=SOURCE['name']).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0018_site_location_precision')]
    operations = [migrations.RunPython(seed, unseed)]
