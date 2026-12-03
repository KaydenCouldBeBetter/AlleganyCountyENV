"""Shared arguments and reporting for DEC spill and cleanup commands."""
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections, transaction

from core.importers.socrata import SocrataError
from core.management.commands.add_locality import fips5
from core.models import Locality


class DecImportCommand(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument('county_fips', type=fips5, help='5-digit state + county FIPS code, e.g. 36003.')
        parser.add_argument('--dry-run', action='store_true', help='Fetch and report, then roll everything back.')
        parser.add_argument('--database', default='import', help='Database alias to write to (default: import).')

    def run_import(self, options, client_factory, importer):
        alias = options['database']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')
        county = Locality.objects.using(alias).filter(level='county', fips=options['county_fips']).first()
        if county is None:
            raise CommandError(f"County {options['county_fips']} is not loaded; run add_locality first.")

        dry_run = options['dry_run']
        self.stdout.write(f'Importing {self.label} for {county.name} ({county.fips})'
                          + (' (dry run: nothing will be saved)' if dry_run else ''))
        client = client_factory()
        try:
            if dry_run:
                with transaction.atomic(using=alias):
                    run, result = importer(alias, county, client)
                    transaction.set_rollback(True, using=alias)
            else:
                run, result = importer(alias, county, client)
        except (SocrataError, DatabaseError, ImproperlyConfigured) as exc:
            where = 'Nothing was saved (dry run).' if dry_run else 'Nothing was changed; the run is recorded as failed.'
            raise CommandError(f'{self.label} import failed: {exc}\n{where}') from exc

        for note in result.notes:
            self.stdout.write(f'  {note}')
        for warning in result.warnings:
            self.stderr.write(self.style.WARNING(f'Warning: {warning}'))
        size = f'{result.size_bytes / 1e3:.0f} KB' if result.size_bytes else '0 KB'
        summary = (f'{result.added} added, {result.updated} updated, {result.unchanged} unchanged, '
                   f'{result.rejected} rejected. data.ny.gov responses: {size}, SHA-256 {result.sha256}')
        if dry_run:
            self.stdout.write(self.style.SUCCESS(f'Dry run, rolled back: {summary}'))
        else:
            self.stdout.write(self.style.SUCCESS(f'Import run #{run.pk} succeeded: {summary}'))
