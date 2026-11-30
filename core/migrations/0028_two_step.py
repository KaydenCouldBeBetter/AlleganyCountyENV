from django.db import migrations

from core.sqlfiles import run_sql_file


class Migration(migrations.Migration):
    # Accounts step 9 (A-4): the web role may use django-otp's device tables, and the sign-in page may ask whether a
    # user is an Admin before signing them in. Depends on django-otp's last migrations, so the tables exist first.
    dependencies = [
        ('core', '0027_axes_grants'),
        ('otp_totp', '0003_add_timestamps'),
        ('otp_static', '0003_add_timestamps'),
    ]
    operations = [run_sql_file('0028_two_step')]
