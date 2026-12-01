"""The importers the staff site can ask for (S-09). The form and the worker (run_import_requests) both use this list. Its
codes and labels are ImportRequest.IMPORTERS, which 0034's CHECK repeats; a test keeps this list in step with them."""
from dataclasses import dataclass
from typing import Callable

from django.conf import settings

from core.models import ImportRequest

from . import dec_remediation_loader, dec_spills_loader, dec_wells_loader, usgs_loader, wqp_loader
from .dec_remediation import DecRemediationClient
from .dec_spills import DecSpillsClient
from .dec_wells import DecWellsClient
from .usgs import UsgsClient
from .wqp import WqpClient


@dataclass(frozen=True)
class Importer:
    code: str
    label: str
    source_name: str   # DataSource.name
    module: str        # the loader, under core.importers
    run: Callable      # run(alias, county, request) -> (ImportRun, ImportResult)


def _importer(code, loader, start, client):
    return Importer(code, dict(ImportRequest.IMPORTERS)[code], loader.SOURCE_NAME, loader.__name__.rsplit('.', 1)[1],
                    lambda alias, county, request: start(alias, county, client(), request=request))


IMPORTERS = {importer.code: importer for importer in (
    _importer('usgs', usgs_loader, usgs_loader.import_usgs, lambda: UsgsClient(settings.USGS_API_KEY)),
    _importer('wqp', wqp_loader, wqp_loader.import_wqp, WqpClient),
    _importer('dec_wells', dec_wells_loader, dec_wells_loader.import_dec_wells, DecWellsClient),
    _importer('dec_remediation', dec_remediation_loader, dec_remediation_loader.import_dec_remediation,
              DecRemediationClient),
    _importer('dec_spills', dec_spills_loader, dec_spills_loader.import_dec_spills, DecSpillsClient),
)}
