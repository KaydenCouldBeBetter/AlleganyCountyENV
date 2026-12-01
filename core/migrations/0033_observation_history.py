from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # S-06 (US-17): a reading's history, for Admins and for Stewards of its site's town.
    dependencies = [('core', '0032_corrections')]
    operations = [run_sql_file('0033_observation_history')]
