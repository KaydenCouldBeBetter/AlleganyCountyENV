from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # D76: a reading flagged '<' or '>' is a bound; it is compared with a standard only where the bound decides
    # (exceeds / meets), else 'not_determinable'. A non-detect never exceeds a maximum (W-1).
    dependencies = [('core', '0022_seed_water_classes_standards')]
    operations = [run_sql_file('0023_censored_comparisons')]
