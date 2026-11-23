"""Import USGS daily values for a county (US-13; docs/session-5-usgs-importer-plan.md).

    manage.py import_usgs 36003                      # first run: 2016 to today; later runs: recent + still-provisional
    manage.py import_usgs 36003 --dry-run            # fetch and report, save nothing
    manage.py import_usgs 36003 --start 2024-01-01 --end 2024-12-31 --site USGS-04221000

Finds series by county FIPS code (D20), writes through the envdb_import role, and is safe to re-run.
Exit code 1 when the run fails; a failed run changes nothing and is recorded as 'failed'.
"""
import argparse
from datetime import date

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections, transaction

from core.importers.usgs import UsgsClient, UsgsError
from core.importers.usgs_loader import import_usgs
from core.management.commands.add_locality import fips5
from core.models import Locality


def iso_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f'{value!r} is not a date in YYYY-MM-DD form') from None


class Command(BaseCommand):
    help = 'Import USGS daily values (streamflow, groundwater depth, gage height) for a county.'

    def add_arguments(self, parser):
        parser.add_argument('county_fips', type=fips5, help='5-digit state + county FIPS code, e.g. 36003.')
        parser.add_argument('--start', type=iso_date, help='First day (YYYY-MM-DD). Default: 2016-01-01 on the '
                            'first load, then the earlier of 30 days ago and the oldest still-provisional value.')
        parser.add_argument('--end', type=iso_date, help='Last day (YYYY-MM-DD). Default: today.')
        parser.add_argument('--site', action='append', metavar='USGS-ID', dest='sites',
                            help='Only this monitoring location, e.g. USGS-04221000. Repeatable.')
        parser.add_argument('--dry-run', action='store_true', help='Fetch and report, then roll everything back.')
        parser.add_argument('--database', default='import', help='Database alias to write to (default: import).')

    def handle(self, *args, **options):
        alias = options['database']
        if alias not in connections.settings:
            raise CommandError(f'Unknown database alias {alias!r}.')
        if options['start'] and options['end'] and options['end'] < options['start']:
            raise CommandError('--end is before --start.')
        county = Locality.objects.using(alias).filter(level='county', fips=options['county_fips']).first()
        if county is None:
            raise CommandError(f"County {options['county_fips']} is not loaded; run add_locality first.")

        dry_run = options['dry_run']
        self.stdout.write(f'Importing USGS daily values for {county.name} ({county.fips})'
                          + (' (dry run: nothing will be saved)' if dry_run else ''))
        client = UsgsClient(settings.USGS_API_KEY)
        try:
            if dry_run:
                with transaction.atomic(using=alias):
                    run, result = self.run(alias, county, client, options)
                    transaction.set_rollback(True, using=alias)
            else:
                run, result = self.run(alias, county, client, options)
        except (UsgsError, DatabaseError, ImproperlyConfigured, RuntimeError) as exc:
            where = 'Nothing was saved (dry run).' if dry_run else 'Nothing was changed; the run is recorded as failed.'
            raise CommandError(f'USGS import failed: {exc}\n{where}') from exc
        self.report(run, result, dry_run)

    def run(self, alias, county, client, options):
        return import_usgs(alias, county, client, start=options['start'], end=options['end'], sites=options['sites'])

    def report(self, run, result, dry_run):
        for note in result.notes:
            self.stdout.write(f'  {note}')
        for warning in result.warnings:
            self.stderr.write(self.style.WARNING(f'Warning: {warning}'))
        size = f'{result.size_bytes / 1e6:.1f} MB' if result.size_bytes else '0 MB'
        summary = (f'{result.added} added, {result.updated} updated, {result.skipped} skipped (reviewed by a person), '
                   f'{result.rejected} rejected, {result.unchanged} unchanged. '
                   f'USGS responses: {size}, SHA-256 {result.sha256}')
        if dry_run:
            self.stdout.write(self.style.SUCCESS(f'Dry run, rolled back: {summary}'))
        else:
            self.stdout.write(self.style.SUCCESS(f'Import run #{run.pk} succeeded: {summary}'))
