import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # US-17, S-05 (docs/session-11-staff-readings.md): a person's correction needs a reason, is stamped by the database
    # and is safe from imports; the web role may change only a reading's value, status and reasons.
    dependencies = [('core', '0031_staff_users'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField('observation', 'correction_reason', models.TextField(blank=True, default='', db_default='')),
        migrations.AddField('observation', 'corrected_by', models.ForeignKey(
            blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
            related_name='corrected_observations', to=settings.AUTH_USER_MODEL)),
        migrations.AddField('observation', 'corrected_at', models.DateTimeField(blank=True, null=True)),
        migrations.AddConstraint('observation', models.CheckConstraint(
            condition=(models.Q(correction_reason='', corrected_by__isnull=True, corrected_at__isnull=True)
                       | (~models.Q(correction_reason='')
                          & models.Q(corrected_by__isnull=False, corrected_at__isnull=False))),
            name='observation_correction_complete')),
        run_sql_file('0032_corrections'),
    ]
