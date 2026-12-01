"""G-12 Data sources: what each source provides, and the rows of its table."""
from .analyze import sources_retrieved
from .queries import sources_shown

# DataSource has no column for this (D122). Keyed by name, which the importers also find their source by.
WHAT_WE_USE = {
    'Census TIGER/Line 2025': 'Town boundaries',
    'USGS Water Data APIs': 'Monitoring sites; daily stream flow, stream stage and groundwater levels',
    'Water Quality Portal': 'Water-quality sampling sites and results',
    'NYS DEC Oil, Gas & Other Regulated Wells': 'Well locations, type and status',
    'NYS DEC Environmental Remediation Sites': 'Cleanup sites',
    'NYS DEC Spill Incidents': 'Spill reports, located by town',
    'Manual entry': 'Sites and readings entered by our data stewards',  # DataSource.MANUAL
}


def source_rows():
    """[{source, provides, retrieved}] for sources_shown(); `provides` and `retrieved` are None when unknown."""
    sources = list(sources_shown())
    retrieved = sources_retrieved(s.pk for s in sources)
    return [{'source': s, 'provides': WHAT_WE_USE.get(s.name), 'retrieved': retrieved.get(s.pk)} for s in sources]
