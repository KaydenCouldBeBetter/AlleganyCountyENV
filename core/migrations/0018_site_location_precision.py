from django.db import migrations, models

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # D67: a site can be known only to its town (DEC spills give a SWIS town code, no coordinates). Its point is a
    # stand-in inside the town; the proximity functions stop measuring distances from it (0018 SQL).
    dependencies = [('core', '0017_seed_dec_remediation_source')]

    operations = [
        migrations.AddField(
            model_name='site',
            name='location_precision',
            field=models.CharField(choices=[('exact', 'Exact point'), ('town', 'Town only: the point is a stand-in inside the town')], db_default='exact', default='exact', max_length=5),
        ),
        migrations.AddConstraint(
            model_name='site',
            constraint=models.CheckConstraint(condition=models.Q(('location_precision__in', ['exact', 'town'])), name='site_location_precision_valid'),
        ),
        run_sql_file('0018_town_precision_proximity'),
    ]
