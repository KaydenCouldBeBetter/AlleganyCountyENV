from django.db import migrations

# Data source for readings and sites entered by hand in the staff site (S-04, S-08; US-14, US-16): every reading and
# site names the source it came from. It is never imported, so import_status leaves it out, and the public pages name
# it only once it supplies something they show (web.queries.sources_shown).
SOURCE = {
    'name': 'Manual entry',  # DataSource.MANUAL
    'home_url': '',
    'terms': 'Entered by hand in this site by its data stewards. Each reading records who entered it, and stays '
             'provisional until it is reviewed.',
    'terms_url': '',
    'attribution': 'Entered by the data stewards of Allegany Env Data.',
}


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). Drop to envdb_migrator,
    # whose permissive policy applies. SET LOCAL ends with this migration's transaction.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).get_or_create(name=SOURCE['name'], defaults=SOURCE)


def unseed(apps, schema_editor):
    # Fails (PROTECT) once a reading or site uses this source; that is intended.
    alias = schema_editor.connection.alias
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    apps.get_model('core', 'DataSource').objects.using(alias).filter(name=SOURCE['name']).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0029_import_run_dates')]
    operations = [migrations.RunPython(seed, unseed)]
