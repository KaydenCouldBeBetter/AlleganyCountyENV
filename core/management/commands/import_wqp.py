"""Import Water Quality Portal results for a county (R3; docs/session-6-water-quality-plan.md; D69-D73).

    manage.py import_wqp 36003                    # everything since 2016 (about 2.7 MB); safe to re-run
    manage.py import_wqp 36003 --dry-run          # fetch and report, save nothing
    manage.py import_wqp 36003 --start 2024-01-01 # a shorter window, for tests and dry runs

Finds stations and results by county FIPS code (D20), writes through the envdb_import role, sets a water class on
sites that have none (D73), and is safe to re-run. Exit code 1 when the run fails; a failed run changes nothing and
is recorded as 'failed'.
"""
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections, transaction

from core.importers.wqp import WqpClient, WqpError
from core.importers.wqp_loader import import_wqp
from core.management.commands.add_locality import fips5
from core.management.commands.import_usgs import iso_date
from core.models import Locality


class Command(BaseCommand):
    help = 'Import Water Quality Portal results (13 measures with NY standards or context) for a county.'

    def add_arguments(self, parser):
        parser.add_argument('county_fips', type=fips5, help='5-digit state + county FIPS code, e.g. 36003.')
        parser.add_argument('--start', type=iso_date, help='First day (YYYY-MM-DD). Default: 2016-01-01, every run.')
        parser.add_argument('--dry-run', action='store_true', help='Fetch and report, then roll everything back.')
        parser.add_argument('--database', default='import', help='Database alias to write to (default: import).')

    def handle(self, *args, **options):
        alias = options['database']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')
        county = Locality.objects.using(alias).filter(level='county', fips=options['county_fips']).first()
        if county is None:
            raise CommandError(f"County {options['county_fips']} is not loaded; run add_locality first.")

        dry_run = options['dry_run']
        self.stdout.write(f'Importing Water Quality Portal results for {county.name} ({county.fips})'
                          + (' (dry run: nothing will be saved)' if dry_run else ''))
        client = WqpClient()
        try:
            if dry_run:
                with transaction.atomic(using=alias):
                    run, result = import_wqp(alias, county, client, since=options['start'])
                    transaction.set_rollback(True, using=alias)
            else:
                run, result = import_wqp(alias, county, client, since=options['start'])
        except (WqpError, DatabaseError, ImproperlyConfigured, RuntimeError) as exc:
            where = 'Nothing was saved (dry run).' if dry_run else 'Nothing was changed; the run is recorded as failed.'
            raise CommandError(f'WQP import failed: {exc}\n{where}') from exc

        for note in result.notes:
            self.stdout.write(f'  {note}')
        for warning in result.warnings:
            self.stderr.write(self.style.WARNING(f'Warning: {warning}'))
        size = f'{result.size_bytes / 1e6:.1f} MB' if result.size_bytes else '0 MB'
        summary = (f'{result.added} added, {result.updated} updated, {result.skipped} skipped (reviewed by a person), '
                   f'{result.rejected} rejected, {result.unchanged} unchanged. '
                   f'WQP responses: {size}, SHA-256 {result.sha256}')
        if dry_run:
            self.stdout.write(self.style.SUCCESS(f'Dry run, rolled back: {summary}'))
        else:
            self.stdout.write(self.style.SUCCESS(f'Import run #{run.pk} succeeded: {summary}'))
