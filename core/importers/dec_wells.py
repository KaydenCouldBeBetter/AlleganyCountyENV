"""NYS DEC Oil, Gas & Other Regulated Wells client (R5): fetch a county's wells from data.ny.gov.

No database access. Returns plain dataclasses; core/importers/dec_wells_loader.py maps them to Site + WellDetail.
Dataset szye-wmt3, checked Nov 23, 2026: one row per well (unique 14-digit API number), updated quarterly.
Code meanings are copied from DEC's data dictionary (NYSDEC_OilGasAndOtherRegulatedWells_DataDictionary.pdf).
HTTP, paging and checksums: core/importers/socrata.py.
"""
from dataclasses import dataclass
from datetime import date

from core.importers.socrata import SocrataClient, SocrataError, day, number, ny_county_code, text

# Only what the loader stores or reports. county is read only to report rows DEC files under another county.
COLUMNS = ('api_well_number', 'well_name', 'company_name', 'well_type', 'well_status', 'status_date',
           'date_spudded', 'true_vertical_depth_ft', 'drilled_depth_ft', 'surface_latitude', 'surface_longitude',
           'county')

WELL_TYPES = {
    'BR': 'Brine', 'DH': 'Dry hole', 'DS': 'Disposal', 'DW': 'Dry wildcat', 'GD': 'Gas development',
    'GE': 'Gas extension', 'GW': 'Gas wildcat', 'IG': 'Injection gas', 'IW': 'Enhanced oil recovery, injection',
    'LP': 'Liquefied petroleum gas storage', 'MB': 'Monitoring brine', 'MM': 'Monitoring, miscellaneous',
    'MS': 'Monitoring storage', 'NL': 'Not listed', 'OD': 'Oil development', 'OE': 'Oil extension',
    'OW': 'Oil wildcat', 'SG': 'Stratigraphic', 'ST': 'Storage', 'TH': 'Geothermal',
}

WELL_STATUSES = {
    'AC': 'Active', 'AR': 'Application received', 'CA': 'Cancelled', 'DC': 'Drilling completed',
    'DD': 'Drilled deeper', 'DG': 'Drilling in progress', 'EX': 'Expired permit', 'IN': 'Inactive',
    'NR': 'Not reported on annual well report', 'PA': 'Plugged and abandoned', 'PI': 'Permit issued',
    'PB': 'Plugged back', 'PM': 'Plugged back multilateral', 'RE': 'Refunded fee', 'RW': 'Released, water well',
    'SI': 'Shut-in', 'TA': 'Temporarily abandoned', 'TR': 'Transferred permit', 'UN': 'Unknown',
    'UL': 'Unknown, located', 'UM': 'Unknown, not found', 'VP': 'Voided permit',
}
# Not every code in the data is in the dictionary (Nov 2026: 'CO', 11 Allegany rows). Pages show such a code as is.

LOADED_STATUSES = frozenset({'AC', 'IN'})  # D63: Active and Inactive wells only


@dataclass(frozen=True)
class WellRecord:
    api_well_number: str        # 14 digits, e.g. '31003721660000'
    name: str
    company: str
    well_type: str              # DEC code, e.g. 'OD'
    well_status: str            # DEC code, e.g. 'AC'
    status_date: date | None
    spud_date: date | None
    total_depth_ft: int | None  # true vertical depth, else drilled depth; DEC writes 0 for unknown
    lat: float | None           # None when DEC has no usable surface location
    lon: float | None
    county: str                 # DEC's county name, for reporting only (filtering is by code, never by name)


def format_api(api_number):
    """'31003721660000' -> '31-003-72166-00-00' (state, county, hole, sidetrack, completion)."""
    n = api_number
    return f'{n[:2]}-{n[2:5]}-{n[5:10]}-{n[10:12]}-{n[12:14]}'


class DecWellsClient(SocrataClient):
    DATASET = 'szye-wmt3'

    def county_wells(self, county_fips):
        """Every well DEC files under this county code, as (records, problems). county_fips is the 5-digit state +
        county code; DEC's county_code is the county part (Allegany 36003 -> 3). Problems are row-level
        messages for rows that could not be read; they are reported, not fatal."""
        where = f'county_code={ny_county_code(county_fips)}'
        records, problems, seen = [], [], set()
        for row in self.rows(select=COLUMNS, where=where, order='api_well_number'):
            record, problem = parse_row(row)
            if problem:
                problems.append(problem)
                continue
            if record.api_well_number in seen:
                raise SocrataError(f'data.ny.gov returned well {record.api_well_number} twice; the dataset may have '
                               'changed during the download. Run the import again.')
            seen.add(record.api_well_number)
            records.append(record)
        return records, problems


def parse_row(row):
    """One data.ny.gov row -> (WellRecord, None), or (None, problem) when it cannot be used at all."""
    if not isinstance(row, dict):
        return None, 'a row that is not a JSON object'
    api_number = str(row.get('api_well_number') or '').strip()
    if len(api_number) != 14 or not api_number.isdigit():
        return None, f'a row with API well number {api_number!r} (expected 14 digits)'
    lat, lon = number(row.get('surface_latitude')), number(row.get('surface_longitude'))
    located = lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0, 0)
    depth = number(row.get('true_vertical_depth_ft')) or number(row.get('drilled_depth_ft'))
    return WellRecord(
        api_well_number=api_number,
        name=text(row.get('well_name')),
        company=text(row.get('company_name')),
        well_type=text(row.get('well_type')).upper(),
        well_status=text(row.get('well_status')).upper(),
        status_date=day(row.get('status_date')),
        spud_date=day(row.get('date_spudded')),
        total_depth_ft=int(depth) if depth and depth > 0 else None,
        lat=float(lat) if located else None,
        lon=float(lon) if located else None,
        county=text(row.get('county')),
    ), None
