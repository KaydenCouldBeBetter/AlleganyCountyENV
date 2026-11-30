from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # Accounts step 5 (NFR S4, A-3): the web role may use django-axes's attempt tables, and nothing else of axes.
    # Depends on axes's last migration, so its tables exist before the grants.
    dependencies = [
        ('core', '0026_accounts'),
        ('axes', '0010_accessattemptexpiration'),
    ]
    operations = [run_sql_file('0027_axes_grants')]
