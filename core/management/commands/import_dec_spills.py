"""Import NYS DEC spill incidents for a county (R11; decisions D67, D68).

    manage.py import_dec_spills 36003              # add new spills, keep loaded spills up to date
    manage.py import_dec_spills 36003 --dry-run    # fetch and report, save nothing

Finds spills by the county's SWIS code and places each in the town its SWIS code names (D67), writes through the
envdb_import role, and is safe to re-run. Exit code 1 when the run fails; a failed run changes nothing.
"""
from core.importers.dec_spills import DecSpillsClient
from core.importers.dec_spills_loader import import_dec_spills
from core.management.dec_import import DecImportCommand


class Command(DecImportCommand):
    help = 'Import NYS DEC spill incidents for a county, placed by town.'
    label = 'DEC spills'

    def handle(self, *args, **options):
        self.run_import(options, DecSpillsClient, import_dec_spills)
