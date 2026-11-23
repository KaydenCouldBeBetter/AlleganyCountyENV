from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    dependencies = [('core', '0011_analysis')]
    operations = [run_sql_file('0012_audit_user_index')]
