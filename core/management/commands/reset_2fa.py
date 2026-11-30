"""Remove an account's two-step sign-in (A-4), for an Admin who lost their device and their recovery codes.

    manage.py reset_2fa --email EMAIL

Removes their authenticator and recovery codes in one transaction, through the migrator like create_admin. Their next
sign-in sets two-step sign-in up again (forced for Admins), and any Admin session they still have ends at its next
request (accounts.middleware.AdminSecondStepMiddleware). Run it only after confirming who is asking: whoever then
signs in with the password sets up the new authenticator. In the staff site this will be the users screen (S-12).
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

User = get_user_model()


class Command(BaseCommand):
    help = "Remove an account's two-step sign-in so the next sign-in sets it up again."

    def add_arguments(self, parser):
        parser.add_argument('--email', required=True, help='Sign-in email of the account.')
        parser.add_argument('--database', default='migrator', help='Database alias to write to (default: migrator).')

    def handle(self, *args, **options):
        alias = options['database']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')
        email = (options['email'] or '').strip().lower()
        with transaction.atomic(using=alias):
            connections[alias].cursor().execute('SET LOCAL ROLE NONE')  # as envdb_migrator, as in create_admin
            user = User.objects.using(alias).filter(email__iexact=email).first()
            if user is None:
                raise CommandError(f'No account uses {email}.')
            apps, _ = TOTPDevice.objects.using(alias).filter(user=user).delete()
            codes, _ = StaticDevice.objects.using(alias).filter(user=user).delete()
        if not apps and not codes:
            self.stdout.write(f'{email} had no two-step sign-in set up; nothing changed.')
        else:
            self.stdout.write(self.style.SUCCESS(
                f'Removed two-step sign-in for {email}. Their next sign-in sets it up again.'))
