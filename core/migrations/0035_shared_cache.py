from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # Phase 7: the shared cache table for production's Gunicorn processes (core/sql/0035_shared_cache.sql).

    dependencies = [
        ('core', '0034_import_requests'),
    ]

    operations = [
        run_sql_file('0035_shared_cache'),
    ]
