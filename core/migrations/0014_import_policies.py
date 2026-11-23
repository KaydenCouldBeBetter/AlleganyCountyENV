from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # D54-D56: the importer may write USGS-approved values as validated and remove flags USGS dropped.
    dependencies = [('core', '0013_seed_usgs_reference')]
    operations = [run_sql_file('0014_import_policies')]
