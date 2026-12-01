from django.db import migrations, models

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # S-12 (US-19; docs/session-11-staff-users.md): the last-Admin check takes a lock, and core_account records when an
    # account's two-step sign-in was last reset. django-otp's tables hold secrets and are not audited; core_account is,
    # so the audit log shows who reset it and when.
    dependencies = [('core', '0030_seed_manual_source')]
    operations = [
        run_sql_file('0031_last_admin_lock'),
        migrations.AddField('account', 'two_step_reset_at', models.DateTimeField(
            blank=True, null=True, help_text='When two-step sign-in was last reset (staff site or reset_2fa).')),
    ]
