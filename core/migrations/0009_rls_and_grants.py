from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # The grants cover Django's own tables, so those apps must be migrated first.
    dependencies = [
        ('core', '0008_data_triggers'),
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
        ('sessions', '0001_initial'),
        ('admin', '0003_logentry_add_action_flag_choices'),
    ]
    operations = [run_sql_file('0009_rls')]
