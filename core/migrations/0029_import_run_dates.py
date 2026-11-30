from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # Session 9, Q1: the date each reading's import run finished, for the provenance columns of Analyze CSV exports
    # (A-07, US-11), without giving Analysts access to import runs.
    dependencies = [('core', '0028_two_step')]
    operations = [run_sql_file('0029_import_run_dates')]
