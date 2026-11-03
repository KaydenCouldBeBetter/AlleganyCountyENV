from django.db import migrations

# US-05: one account per email, case-insensitive. Registration sets username = email.
# Blank emails (accounts made without one) are exempt so they don't collide.
# D38: no Django superusers; the first Admin is made by create_admin as a staff-group member.


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0003_standard_overlap_all_classes'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunSQL(
            "CREATE UNIQUE INDEX auth_user_email_lower_uniq ON auth_user (lower(email)) WHERE email <> ''",
            "DROP INDEX auth_user_email_lower_uniq",
        ),
        migrations.RunSQL(
            "ALTER TABLE auth_user ADD CONSTRAINT auth_user_no_superuser CHECK (is_superuser = false)",
            "ALTER TABLE auth_user DROP CONSTRAINT auth_user_no_superuser",
        ),
    ]
