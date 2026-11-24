from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # D62: the date each series last reported, for the P-03 "Live" badge, without revealing provisional values.
    dependencies = [('core', '0014_import_policies')]
    operations = [run_sql_file('0015_series_last_reported')]
