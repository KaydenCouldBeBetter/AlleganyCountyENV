from django.db import migrations, models

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    dependencies = [('core', '0006_security_helpers')]
    operations = [
        run_sql_file('0007_audit'),
        # State only: the table above is created by SQL.
        migrations.CreateModel(
            name='AuditLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('occurred_at', models.DateTimeField()),
                ('user_id', models.BigIntegerField(null=True)),
                ('db_role', models.TextField()),
                ('table_name', models.TextField()),
                ('row_pk', models.TextField()),
                ('action', models.TextField()),
                ('old_row', models.JSONField(null=True)),
                ('new_row', models.JSONField(null=True)),
            ],
            options={'db_table': '"audit"."audit_log"', 'ordering': ['-occurred_at'], 'managed': False},
        ),
    ]
