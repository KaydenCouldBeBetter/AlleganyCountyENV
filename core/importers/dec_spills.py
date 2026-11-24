"""NYS DEC Spill Incidents client (R11): fetch a county's spills from data.ny.gov.

No database access. Returns plain dataclasses; core/importers/dec_spills_loader.py maps them to Site + SpillDetail.
Dataset u44d-k5fk, checked Nov 24, 2026: one row per spill x material (Allegany: 1,667 spills in 1,813 rows since
1984), grouped here into one record per spill_number. No coordinates: a 4-digit SWIS code names the town (D67).
From DEC's data dictionary: a quantity of 0 means unknown, and a quantity can include contaminated soil or water.
The facility name and street fields are never requested: for private dwellings they can name the household (D68).
HTTP, paging and checksums: core/importers/socrata.py.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from core.importers.socrata import SocrataClient, SocrataError, day, number, text
from core.importers.swis import swis_county_code

COLUMNS = ('spill_number', 'swis_code', 'spill_date', 'close_date', 'material_name', 'quantity', 'units')


@dataclass(frozen=True)
class SpillRecord:
    spill_number: str                # DEC's 7-digit spill number, e.g. '0111273'
    swis_code: str                   # e.g. '0230'; names the town (core/importers/swis.py)
    spill_date: date | None
    close_date: date | None          # None while the spill is open
    materials: tuple[str, ...]       # in DEC's row order, each once
    quantity_gallons: Decimal | None # sum of the rows reported in gallons; None when none is (0 means unknown)


class DecSpillsClient(SocrataClient):
    DATASET = 'u44d-k5fk'

    def county_spills(self, county_fips):
        """Every spill DEC files under the county's SWIS code, as (records, problems). Rows of one spill are
        grouped; a spill whose rows disagree on its town or dates is reported as a problem and left out."""
        prefix = swis_county_code(county_fips)
        if prefix is None:
            raise SocrataError(f'No SWIS town table for county {county_fips}; add it to core/importers/swis.py.')
        groups, problems = defaultdict(list), []
        # ':id' is Socrata's own row id: unique, so offset paging neither skips nor repeats rows.
        for row in self.rows(select=COLUMNS, where=f"starts_with(swis_code, '{prefix}')", order=':id'):
            if not isinstance(row, dict):
                problems.append('a row that is not a JSON object')
                continue
            spill_number = text(row.get('spill_number'))
            if not spill_number or len(spill_number) > 20:
                problems.append(f'a row with spill number {spill_number!r}')
                continue
            groups[spill_number].append(row)
        records = []
        for spill_number, rows in sorted(groups.items()):
            record, problem = group_rows(spill_number, rows)
            if problem:
                problems.append(problem)
            else:
                records.append(record)
        return records, problems


def group_rows(spill_number, rows):
    """All rows of one spill -> (SpillRecord, None), or (None, problem) if they disagree on its town or dates."""
    values = {}
    for field in ('swis_code', 'spill_date', 'close_date'):
        seen = {text(r.get(field)) for r in rows} - {''}
        if len(seen) > 1:
            return None, f'spill {spill_number}: its rows disagree on {field} ({", ".join(sorted(seen))})'
        values[field] = seen.pop() if seen else ''
    materials = tuple(dict.fromkeys(m for m in (text(r.get('material_name')) for r in rows) if m))
    gallons = [q for q in (number(r.get('quantity')) for r in rows
                           if text(r.get('units')).casefold() == 'gallons') if q is not None and q > 0]
    return SpillRecord(
        spill_number=spill_number,
        swis_code=values['swis_code'],
        spill_date=day(values['spill_date']),
        close_date=day(values['close_date']),
        materials=materials,
        quantity_gallons=sum(gallons) if gallons else None,
    ), None
