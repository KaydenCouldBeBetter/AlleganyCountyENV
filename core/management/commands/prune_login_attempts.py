"""Remove expired lockout state even when nobody signs in."""
from axes.helpers import get_cool_off
from axes.models import AccessAttempt
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Delete expired login attempts without printing identities or changing active locks.'

    def add_arguments(self, parser):
        parser.add_argument('--database', default='migrator')

    def handle(self, *args, **options):
        count, _ = AccessAttempt.objects.using(options['database']).filter(
            attempt_time__lt=timezone.now() - get_cool_off()).delete()
        self.stdout.write(f'Removed {count} expired login attempts.')
