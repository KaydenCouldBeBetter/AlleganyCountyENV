"""Remove registrations that were never confirmed, and long-dead email-change links (review finding 10).

    manage.py purge_unconfirmed [--days 7] [--dry-run]

An account counts as never confirmed while it is inactive, has no email_verified_at, and still holds its verification
link row (accounts.registration._waiting). Those whose link was sent more than --days ago are deleted, with their
account row and membership (cascades). An unconfirmed account that staff switched off has no link row (review 8) and
is kept, so its address stays taken. Email-change links that expired more than --days ago are deleted too.

Runs through the migrator, like create_admin: the web role may not delete users. Prints counts only, never addresses.
Scheduling it daily is Phase 7.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from django.utils import timezone

from core.models import AccountToken

User = get_user_model()
LINK_LIFE = timedelta(hours=24)  # accounts.tokens.VALID_FOR (not imported: core must not depend on the accounts app)


class Command(BaseCommand):
    help = 'Delete never-confirmed registrations and expired email-change links older than --days.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=7, help='Only links sent more than this many days ago (default 7).')
        parser.add_argument('--dry-run', action='store_true', help='Count what would be removed; change nothing.')
        parser.add_argument('--database', default='migrator', help='Database alias to write to (default: migrator).')

    def handle(self, *args, **options):
        alias, days = options['database'], options['days']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')
        if days < 1:
            raise CommandError('--days must be at least 1 (a link works for 24 hours).')
        cutoff = timezone.now() - timedelta(days=days)
        with transaction.atomic(using=alias):
            connections[alias].cursor().execute('SET LOCAL ROLE NONE')  # as envdb_migrator, as in create_admin
            waiting = User.objects.using(alias).filter(
                is_active=False, account__email_verified_at__isnull=True,
                account_tokens__purpose=AccountToken.VERIFY, account_tokens__sent_at__lt=cutoff)
            changes = AccountToken.objects.using(alias).filter(purpose=AccountToken.EMAIL_CHANGE,
                                                               sent_at__lt=cutoff - LINK_LIFE)
            users, links = waiting.count(), changes.count()
            if not options['dry_run']:
                User.objects.using(alias).filter(pk__in=list(waiting.values_list('pk', flat=True))).delete()
                changes.delete()
        verb = 'Would remove' if options['dry_run'] else 'Removed'
        self.stdout.write(f'{verb} {users} never-confirmed registration{"" if users == 1 else "s"} and {links} expired '
                          f'email-change link{"" if links == 1 else "s"} (older than {days} days).')
