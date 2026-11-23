from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # Views and functions in the analysis schema, plus envdb_readonly's Public-level access (docs/analysis.md).
    dependencies = [('core', '0010_seed_streamflow_reference')]
    operations = [run_sql_file('0011_analysis')]
