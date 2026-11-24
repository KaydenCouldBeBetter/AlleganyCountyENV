"""NYS DEC Environmental Remediation Sites client (R10): fetch the cleanup sites inside a box from data.ny.gov.

No database access. Returns plain dataclasses; core/importers/dec_remediation_loader.py maps them to
Site + RemediationDetail. Dataset c6ci-rzpg, checked Nov 23, 2026: updated daily; one row per site x control x
operable unit x contaminant (Allegany: 18 sites in 1,225 rows), grouped here into one record per program_number.
Code meanings are copied from DEC's data dictionary (NYSDEC_EnvironmentalRemediationSites_DataDictionary.pdf).
Owner, operator and disposal names and addresses are never requested: they can name private individuals.
HTTP, paging and checksums: core/importers/socrata.py.
"""
from collections import defaultdict
from dataclasses import dataclass

from core.importers.socrata import SocrataClient, number, text

COLUMNS = ('program_number', 'program_type', 'program_facility_name', 'siteclass', 'latitude', 'longitude', 'county')

PROGRAM_TYPES = {
    'HW': 'State Superfund Program', 'BCP': 'Brownfield Cleanup Program', 'VCP': 'Voluntary Cleanup Program',
    'ERP': 'Environmental Restoration Program', 'RCRA': 'Hazardous Waste Management Program',
}

SITE_CLASSES = {
    '02': 'Significant threat to the environment or to health',
    '03': 'Contamination does not presently constitute a significant threat',
    '04': 'Properly closed; requires continued site management',
    '05': 'No further action required',
    'A': 'Active', 'C': 'Completed',
    'P': 'Potential: preliminary information indicates the site may have contamination',
    'PR': 'Subject to the requirements of RCRA', 'N': 'No further action',
}
# Codes not in the dictionary are stored and shown as they are.


@dataclass(frozen=True)
class RemediationRecord:
    program_number: str   # DEC's site code, e.g. '902003'
    name: str
    program_type: str     # DEC code, e.g. 'HW'
    site_class: str       # DEC code, e.g. '04'
    lat: float | None     # None when DEC has no usable location
    lon: float | None
    county: str           # DEC's county name, for reporting only (filtering is by geometry, never by name)


class DecRemediationClient(SocrataClient):
    DATASET = 'c6ci-rzpg'

    def sites_in_box(self, west, south, east, north):
        """Every cleanup site whose point lies in the box (D20: by geometry), as (records, problems).
        Rows of one site are grouped; a site whose rows disagree is reported as a problem and left out."""
        where = f'within_box(georeference, {north}, {west}, {south}, {east})'
        groups, problems = defaultdict(list), []
        # ':id' is Socrata's own row id: unique, so offset paging neither skips nor repeats rows.
        for row in self.rows(select=COLUMNS, where=where, order=':id'):
            if not isinstance(row, dict):
                problems.append('a row that is not a JSON object')
                continue
            site_code = text(row.get('program_number'))
            if not site_code or len(site_code) > 20:
                problems.append(f'a row with program number {site_code!r}')
                continue
            groups[site_code].append(row)
        records = []
        for site_code, rows in sorted(groups.items()):
            record, problem = group_rows(site_code, rows)
            if problem:
                problems.append(problem)
            else:
                records.append(record)
        return records, problems


def group_rows(site_code, rows):
    """All rows of one site -> (RemediationRecord, None), or (None, problem) if they disagree."""
    values = {}
    for field in ('program_type', 'program_facility_name', 'siteclass', 'latitude', 'longitude', 'county'):
        seen = {text(r.get(field)) for r in rows} - {''}
        if len(seen) > 1:
            return None, f'site {site_code}: its rows disagree on {field} ({", ".join(sorted(seen))})'
        values[field] = seen.pop() if seen else ''
    lat, lon = number(values['latitude']), number(values['longitude'])
    located = lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0, 0)
    return RemediationRecord(
        program_number=site_code,
        name=values['program_facility_name'],
        program_type=values['program_type'].upper(),
        site_class=values['siteclass'].upper(),
        lat=float(lat) if located else None,
        lon=float(lon) if located else None,
        county=values['county'],
    ), None
