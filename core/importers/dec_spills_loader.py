"""Write DEC spill incidents into the database (R11; decisions D67, D68).

Runs as envdb_import: reads reference data, adds and updates Site + SpillDetail rows, never deletes (session 3).
D67: spills have no coordinates. Each is placed in the town its SWIS code names, at a stand-in point inside the
town (GEOS point_on_surface), with location_precision = 'town'. Spills with only the county's SWIS code name no
town and are skipped. D68: full history (S-2), named from what was spilled and when, never from DEC's facility
name or street (private dwellings); gallons only when DEC reports a positive amount in gallons (0 means unknown).
    run, result = import_dec_spills(alias, county, DecSpillsClient())
"""
from django.core.exceptions import ImproperlyConfigured

from core.importers.runs import ImportResult, execute_run, start_run
from core.importers.swis import town_fips
from core.models import DataSource, Locality, Site, SpillDetail

SOURCE_NAME = 'NYS DEC Spill Incidents'   # seeded by migration 0019
SITE_TYPE = 'spill'
MAX_EXAMPLES = 5


def import_dec_spills(alias, county, client, *, request=None):
    """Import the DEC spills of `county` (a county Locality). Returns (ImportRun, ImportResult)."""
    source = DataSource.objects.using(alias).filter(name=SOURCE_NAME).first()
    if source is None:
        raise ImproperlyConfigured(f'Data source {SOURCE_NAME!r} is missing; run the migrations (0019).')
    run = start_run(alias, source, locality=county, request=request)
    return run, execute_run(alias, run, _Loader(alias, county, client, source).load)


def spill_name(record):
    """'Spill of gasoline and 2 other materials, 2002-02-27'. Never DEC's facility name (D68)."""
    if not record.materials:
        return f'Spill {record.spill_number}'
    name = f'Spill of {record.materials[0]}'
    if len(record.materials) > 1:
        others = len(record.materials) - 1
        name += f' and {others} other material{"s" if others > 1 else ""}'
    if record.spill_date:
        name += f', {record.spill_date.isoformat()}'
    return name[:200]


def _examples(codes):
    shown = ', '.join(codes[:MAX_EXAMPLES])
    return shown + (f' and {len(codes) - MAX_EXAMPLES} more' if len(codes) > MAX_EXAMPLES else '')


class _Loader:
    def __init__(self, alias, county, client, source):
        self.alias, self.county, self.client, self.source = alias, county, client, source
        self.result = ImportResult()

    def load(self, run):
        towns = {t.fips: t for t in Locality.objects.using(self.alias).filter(level='town', parent=self.county)}
        if not towns:
            raise ImproperlyConfigured(f'{self.county.name} has no towns loaded; run add_locality first.')
        # One stand-in point per town, always inside it, so the site_set_locality trigger puts the spill there.
        self.stand_in = {fips: t.boundary.point_on_surface for fips, t in towns.items()}

        records, problems = self.client.county_spills(self.county.fips)
        self.result.sha256, self.result.size_bytes = self.client.checksum, self.client.bytes_read
        if problems:
            self.result.rejected += len(problems)
            self.result.warnings.append(f'{len(problems)} spill(s) could not be read: {"; ".join(problems[:MAX_EXAMPLES])}.')

        existing = {s.source_site_id: s for s in
                    Site.objects.using(self.alias).filter(data_source=self.source).select_related('spilldetail')}
        county_level, unknown = [], []
        seen = set()
        for record in records:
            seen.add(record.spill_number)
            fips = town_fips(self.county.fips, record.swis_code)
            if fips not in self.stand_in:
                (county_level if record.swis_code[2:4] == '00' else unknown).append(record.spill_number)
                continue
            site = existing.get(record.spill_number)
            if site is None:
                self.add(record, self.stand_in[fips])
            else:
                self.update(site, record, self.stand_in[fips])

        if county_level:
            self.result.notes.append(f'{len(county_level)} spill(s) carry only the county\'s SWIS code and name no '
                                     'town; skipped (D67).')
        if unknown:
            self.result.rejected += len(unknown)
            self.result.warnings.append(f'{len(unknown)} spill(s) have a SWIS code that is not a town of '
                                        f'{self.county.name}; skipped: {_examples(unknown)}.')
        missing = sorted(set(existing) - seen)
        if missing:
            self.result.warnings.append(f"{len(missing)} loaded spill(s) are no longer in DEC's data; kept as they "
                                        f'were: {_examples(missing)}.')
        return self.result

    @staticmethod
    def detail_values(record):
        return {'spill_date': record.spill_date, 'closed_date': record.close_date,
                'material_spilled': ', '.join(record.materials)[:200], 'quantity_gallons': record.quantity_gallons}

    def add(self, record, point):
        # locality is left empty on purpose: the site_set_locality trigger sets it from the point.
        site = Site(name=spill_name(record), site_type_id=SITE_TYPE, data_source=self.source,
                    source_site_id=record.spill_number, location=point, location_precision='town')
        site.save(using=self.alias)
        SpillDetail(site=site, spill_number=record.spill_number, **self.detail_values(record)).save(using=self.alias)
        self.result.added += 1

    def update(self, site, record, point):
        changed = []
        if site.name != spill_name(record):
            site.name = spill_name(record)
            changed.append('name')
        if not site.location.equals_exact(point, tolerance=1e-9) or site.location_precision != 'town':
            site.location, site.location_precision = point, 'town'   # DEC moved it to another town
            changed += ['location', 'location_precision']
        if changed:
            site.save(using=self.alias, update_fields=changed)

        detail = getattr(site, 'spilldetail', None)
        values = self.detail_values(record)
        if detail is None:   # a site row without its detail row: restore it
            SpillDetail(site=site, spill_number=record.spill_number, **values).save(using=self.alias)
            changed.append('detail')
        else:
            changed_detail = [f for f, v in values.items() if getattr(detail, f) != v]
            for f in changed_detail:
                setattr(detail, f, values[f])
            if changed_detail:
                detail.save(using=self.alias, update_fields=changed_detail)
                changed += changed_detail

        if changed:
            self.result.updated += 1
        else:
            self.result.unchanged += 1
