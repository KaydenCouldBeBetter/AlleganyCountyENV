"""Import NYS DEC environmental remediation (cleanup) sites for a county (R10; decision D66).

    manage.py import_dec_remediation 36003              # add new sites, keep loaded sites up to date
    manage.py import_dec_remediation 36003 --dry-run    # fetch and report, save nothing

Finds sites by geometry (D20: the county's extent, then the exact town), writes through the envdb_import role,
and is safe to re-run. Exit code 1 when the run fails; a failed run changes nothing and is recorded as 'failed'.
"""
from core.importers.dec_remediation import DecRemediationClient
from core.importers.dec_remediation_loader import import_dec_remediation
from core.management.dec_import import DecImportCommand


class Command(DecImportCommand):
    help = 'Import NYS DEC environmental remediation (cleanup) sites for a county.'
    label = 'DEC cleanup sites'

    def handle(self, *args, **options):
        self.run_import(options, DecRemediationClient, import_dec_remediation)
