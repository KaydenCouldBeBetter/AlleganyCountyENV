from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    dependencies = [('core', '0007_audit_log')]
    operations = [run_sql_file('0008_triggers')]
