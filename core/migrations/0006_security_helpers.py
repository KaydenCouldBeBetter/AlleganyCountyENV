from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    dependencies = [('core', '0005_seed_site_types'), ('auth', '0012_alter_user_first_name_max_length')]
    operations = [run_sql_file('0006_helpers')]
