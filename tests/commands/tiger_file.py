"""A made-up TIGER/Line county subdivision file, small enough to write by hand.

A shapefile is three binary files plus a projection, so this builds one with `struct` and zips it as
`tl_<year>_<state>_cousub.zip` (the layout the Census Bureau ships and `add_locality --file` reads).
No GIS writer is installed and none is needed: each town is one square.

Each town is a dict: state, county, funcstat, name, geoid, aland (square metres) and box (x0, y0, x1, y1).
"""
import struct
import zipfile

# What TIGER ships in its .prj: geographic NAD83, which add_locality converts to WGS84.
NAD83 = ('GEOGCS["GCS_North_American_1983",DATUM["D_North_American_1983",SPHEROID["GRS_1980",6378137.0,'
         '298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')

# (name, type, length, decimals): the fields read_towns uses, as TIGER types them.
FIELDS = [('STATEFP', 'C', 2, 0), ('COUNTYFP', 'C', 3, 0), ('FUNCSTAT', 'C', 1, 0),
          ('NAME', 'C', 100, 0), ('GEOID', 'C', 10, 0), ('ALAND', 'N', 14, 0)]


def _file_header(length_bytes, towns):
    xs = [x for t in towns for x in (t['box'][0], t['box'][2])]
    ys = [y for t in towns for y in (t['box'][1], t['box'][3])]
    return (struct.pack('>7i', 9994, 0, 0, 0, 0, 0, length_bytes // 2) + struct.pack('<2i', 1000, 5)
            + struct.pack('<8d', min(xs), min(ys), max(xs), max(ys), 0, 0, 0, 0))


def _shp_and_shx(towns):
    records, index, offset_words = [], [], 50   # the 100-byte header is 50 16-bit words
    for number, town in enumerate(towns, 1):
        x0, y0, x1, y1 = town['box']
        ring = [(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]   # clockwise: an outer ring
        content = (struct.pack('<i4d2i', 5, x0, y0, x1, y1, 1, len(ring)) + struct.pack('<i', 0)
                   + b''.join(struct.pack('<2d', *point) for point in ring))
        records.append(struct.pack('>2i', number, len(content) // 2) + content)
        index.append(struct.pack('>2i', offset_words, len(content) // 2))
        offset_words += 4 + len(content) // 2
    shp = _file_header(100 + sum(map(len, records)), towns) + b''.join(records)
    shx = _file_header(100 + 8 * len(index), towns) + b''.join(index)
    return shp, shx


def _dbf(towns):
    header_length = 33 + 32 * len(FIELDS)
    record_length = 1 + sum(field[2] for field in FIELDS)
    out = struct.pack('<4BIHH20x', 3, 126, 1, 1, len(towns), header_length, record_length)
    for name, kind, length, decimals in FIELDS:
        out += struct.pack('<11sc4xBB14x', name.encode(), kind.encode(), length, decimals)
    out += b'\r'
    values = {'STATEFP': 'state', 'COUNTYFP': 'county', 'FUNCSTAT': 'funcstat', 'NAME': 'name', 'GEOID': 'geoid',
              'ALAND': 'aland'}
    for town in towns:
        row = b' '   # not deleted
        for name, kind, length, _ in FIELDS:
            text = str(town[values[name]])
            row += (text.ljust(length) if kind == 'C' else text.rjust(length)).encode('ascii')
        out += row
    return out + b'\x1a'


def write_tiger_zip(path, towns, year=2025, state='99'):
    """Write the zip to `path` and return it."""
    stem = f'tl_{year}_{state}_cousub'
    shp, shx = _shp_and_shx(towns)
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr(f'{stem}.shp', shp)
        archive.writestr(f'{stem}.shx', shx)
        archive.writestr(f'{stem}.dbf', _dbf(towns))
        archive.writestr(f'{stem}.prj', NAD83)
    return path
