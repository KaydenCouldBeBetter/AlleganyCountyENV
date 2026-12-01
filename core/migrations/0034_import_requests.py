import django.db.models.deletion
import django.db.models.functions.datetime
from django.conf import settings
from django.db import migrations, models

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # S-09 (US-13; docs/session-11-staff-imports.md): the web app saves a request and a separate worker runs it; the web
    # role no longer writes import runs.

    dependencies = [
        ('core', '0033_observation_history'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ImportRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('importer', models.CharField(choices=[('usgs', 'USGS daily values'), ('wqp', 'Water Quality Portal results'), ('dec_wells', 'DEC oil and gas wells'), ('dec_remediation', 'DEC cleanup sites'), ('dec_spills', 'DEC spill incidents')], max_length=20)),
                ('requested_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now())),
                ('status', models.CharField(choices=[('waiting', 'Waiting'), ('running', 'Running'), ('succeeded', 'Succeeded'), ('failed', 'Failed')], db_default='waiting', default='waiting', max_length=10)),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('error_message', models.TextField(blank=True, db_default='', default='')),
                ('import_run', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='request', to='core.importrun')),
                ('locality', models.ForeignKey(help_text='The county to import.', on_delete=django.db.models.deletion.PROTECT, related_name='import_requests', to='core.locality')),
                ('requested_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='import_requests', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'indexes': [models.Index(fields=['-requested_at'], name='import_request_asked_idx')],
                'constraints': [models.CheckConstraint(condition=models.Q(('importer__in', ['usgs', 'wqp', 'dec_wells', 'dec_remediation', 'dec_spills'])), name='import_request_importer_valid'), models.CheckConstraint(condition=models.Q(models.Q(('error_message', ''), ('finished_at__isnull', True), ('import_run__isnull', True), ('started_at__isnull', True), ('status', 'waiting')), models.Q(('error_message', ''), ('finished_at__isnull', True), ('started_at__isnull', False), ('status', 'running')), models.Q(('error_message', ''), ('finished_at__isnull', False), ('import_run__isnull', False), ('started_at__isnull', False), ('status', 'succeeded')), models.Q(('finished_at__isnull', False), ('started_at__isnull', False), ('status', 'failed')), _connector='OR'), name='import_request_status_consistent'), models.CheckConstraint(condition=models.Q(('finished_at__isnull', True), ('finished_at__gte', models.F('started_at')), _connector='OR'), name='import_request_times_ordered'), models.UniqueConstraint(condition=models.Q(('status__in', ['waiting', 'running'])), fields=('importer', 'locality'), name='import_request_one_at_a_time')],
            },
        ),
        run_sql_file('0034_import_requests'),
    ]
