"""SWIS town codes -> Census town FIPS codes (R11 spills; decision D67).

NY State datasets (DEC spills, remediation sites) name the municipality with a SWIS code, NY's own numbering,
not FIPS. The first four digits identify the county and the town; villages share their town's four digits (the
Village of Belmont, 022801, is in the Town of Amity, 0228). A 4-digit code ending in 00 (Allegany: '0200') is
the county itself and names no town.

Built Nov 24, 2026 by joining two published sources on the GNIS feature id, never on names (D20):
  - NYS ITS "New York State Locality Hierarchy with Websites" (data.ny.gov 55k6-h6qq): swis_code, gnis_id
  - Census TIGERweb county subdivisions (Places_CouSub_ConCity_SubMCD, layer 1): COUSUBNS (= GNIS id), GEOID
All 29 Allegany towns matched, the names agreed in both sources and in envdb, and every envdb town is covered.
TIGER's 30th subdivision, Oil Springs Reservation (functional status F), is not a town here (D47).
Check: 16 of Allegany's 18 DEC cleanup sites carry the SWIS code of the town their point lies in; the other two
lie within 300 m of a town line (DEC assigns SWIS by its own records, not by the point).

Rebuild only if NY renumbers a town or another county is added.
"""

# county FIPS -> {4-digit SWIS town code -> town FIPS (Locality.fips)}
TOWNS_BY_SWIS = {
    '36003': {
        '0220': '3600301209',  # Alfred
        '0222': '3600301319',  # Allen
        '0224': '3600301429',  # Alma
        '0226': '3600301451',  # Almond
        '0228': '3600302011',  # Amity
        '0230': '3600302154',  # Andover
        '0232': '3600302187',  # Angelica
        '0234': '3600305573',  # Belfast
        '0236': '3600306717',  # Birdsall
        '0238': '3600307201',  # Bolivar
        '0240': '3600311253',  # Burns
        '0242': '3600312243',  # Caneadea
        '0244': '3600313475',  # Centerville
        '0246': '3600315990',  # Clarksville
        '0248': '3600319367',  # Cuba
        '0250': '3600327705',  # Friendship
        '0252': '3600328563',  # Genesee
        '0254': '3600329905',  # Granger
        '0256': '3600330994',  # Grove
        '0258': '3600336112',  # Hume
        '0260': '3600337297',  # Independence
        '0262': '3600350375',  # New Hudson
        '0264': '3600364166',  # Rushford
        '0266': '3600365772',  # Scio
        '0268': '3600378201',  # Ward
        '0270': '3600379103',  # Wellsville
        '0272': '3600379202',  # West Almond
        '0274': '3600382095',  # Willing
        '0276': '3600382623',  # Wirt
    },
}


def swis_county_code(county_fips):
    """'36003' -> '02': the SWIS county part shared by every town code of the county. None if not mapped."""
    towns = TOWNS_BY_SWIS.get(county_fips)
    return next(iter(towns))[:2] if towns else None


def town_fips(county_fips, swis_code):
    """A spill's SWIS code ('0266', or a 6-digit '026601') -> the town's FIPS, or None if it names no town of the
    county (the county-level code '0200', another county's code, or a code not in the table)."""
    return TOWNS_BY_SWIS.get(county_fips, {}).get(str(swis_code or '')[:4])
