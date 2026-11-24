from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # D81: the date each data source was last imported successfully, for "retrieved <date>" on the site pages (US-03),
    # without giving Public access to import runs.
    dependencies = [('core', '0024_usgs_attribution')]
    operations = [run_sql_file('0025_source_last_retrieved')]
