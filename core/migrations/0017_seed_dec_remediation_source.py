from django.db import migrations

# Data source for the DEC remediation sites importer (R10; docs/session-6-importers-plan.md section 4).
# Terms checked Nov 23, 2026: OPEN-NY Terms of Use, like the wells (0016). DEC's site boundary shapefiles are not
# redistributable (requirements R10); this project uses the dataset's points only. Owner and operator names and
# addresses in the dataset are not imported.
SOURCE = {
    'name': 'NYS DEC Environmental Remediation Sites',
    'home_url': 'https://data.ny.gov/Energy-Environment/Environmental-Remediation-Sites/c6ci-rzpg',
    'terms': 'OPEN-NY Terms of Use: free to use and redistribute; attribution is not required. Provided as is, '
             'without warranty. DEC notes the data may contain errors. Site points only; DEC site boundaries are '
             'not redistributed.',
    'terms_url': 'https://data.ny.gov/download/77gx-ii52/application%2Fpdf',
    'attribution': 'Cleanup site data: New York State Department of Environmental Conservation, Division of '
                   'Environmental Remediation, via data.ny.gov.',
}


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to envdb_migrator,
    # whose permissive policy applies. SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).get_or_create(name=SOURCE['name'], defaults=SOURCE)


def unseed(apps, schema_editor):
    # Fails (PROTECT) once sites use this source; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).filter(name=SOURCE['name']).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0016_seed_dec_wells_source')]
    operations = [migrations.RunPython(seed, unseed)]
