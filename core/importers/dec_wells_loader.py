"""Write DEC oil, gas and other regulated wells into the database (R5; decisions D63-D64).

Runs as envdb_import: reads reference data, adds and updates Site + WellDetail rows, never deletes (session 3).
    run, result = import_dec_wells(alias, county, DecWellsClient())

D63: only Active and Inactive wells are added. D64: a well already loaded is kept up to date whatever its status
now is, so a well DEC has since plugged shows as plugged instead of staying "Active" here.
"""
from django.contrib.gis.geos import Point
from django.core.exceptions import ImproperlyConfigured

from core.importers.dec_wells import LOADED_STATUSES, format_api
from core.importers.runs import ImportResult, execute_run, start_run
from core.models import DataSource, Locality, Site, WellDetail

SOURCE_NAME = 'NYS DEC Oil, Gas & Other Regulated Wells'   # seeded by migration 0016
SITE_TYPE = 'oil_gas_well'
MAX_EXAMPLES = 5   # API numbers listed per warning
DETAIL_FIELDS = ('well_type', 'well_status', 'spud_date', 'total_depth_ft')


def import_dec_wells(alias, county, client, *, request=None):
    """Import the DEC wells of `county` (a county Locality). Returns (ImportRun, ImportResult)."""
    source = DataSource.objects.using(alias).filter(name=SOURCE_NAME).first()
    if source is None:
        raise ImproperlyConfigured(f'Data source {SOURCE_NAME!r} is missing; run the migrations (0016).')
    run = start_run(alias, source, locality=county, request=request)
    return run, execute_run(alias, run, _Loader(alias, county, client, source).load)


def _examples(numbers):
    shown = ', '.join(format_api(n) for n in numbers[:MAX_EXAMPLES])
    return shown + (f' and {len(numbers) - MAX_EXAMPLES} more' if len(numbers) > MAX_EXAMPLES else '')


class _Loader:
    def __init__(self, alias, county, client, source):
        self.alias, self.county, self.client, self.source = alias, county, client, source
        self.result = ImportResult()

    def load(self, run):
        records, problems = self.client.county_wells(self.county.fips)
        self.result.sha256, self.result.size_bytes = self.client.checksum, self.client.bytes_read
        if problems:
            self.result.rejected += len(problems)
            self.result.warnings.append(f'{len(problems)} row(s) could not be read, e.g. {"; ".join(problems[:MAX_EXAMPLES])}.')

        self.towns = [t.boundary.prepared for t in
                      Locality.objects.using(self.alias).filter(level='town', parent=self.county)]
        if not self.towns:
            raise ImproperlyConfigured(f'{self.county.name} has no towns loaded; run add_locality first.')
        self.existing = {s.source_site_id: s for s in
                         Site.objects.using(self.alias).filter(data_source=self.source).select_related('welldetail')}

        unlocated, outside, other_county, not_loaded = [], [], [], 0
        seen = set()
        for record in records:
            seen.add(record.api_well_number)
            site = self.existing.get(record.api_well_number)
            if site is None and record.well_status not in LOADED_STATUSES:
                not_loaded += 1   # D63: never added; nothing to keep up to date
                continue
            if record.lat is None:
                if site is None:
                    unlocated.append(record.api_well_number)
                    continue
                point = site.location   # DEC dropped the location: keep ours, still update the details
            else:
                point = Point(record.lon, record.lat, srid=4326)
            if not any(town.covers(point) for town in self.towns):
                # The site_set_locality trigger would refuse it. DEC files a few wells under this county's code
                # that lie in a neighbouring county.
                (other_county if record.county.casefold() != self.county.name.split(' County')[0].casefold()
                 else outside).append(record.api_well_number)
                continue
            if site is None:
                self.add(record, point)
            else:
                self.update(site, record, point)

        self.result.rejected += len(unlocated) + len(outside) + len(other_county)
        if unlocated:
            self.result.warnings.append(f'{len(unlocated)} well(s) have no location in DEC\'s data; skipped: '
                                        f'{_examples(unlocated)}.')
        if outside:
            self.result.warnings.append(f'{len(outside)} well(s) lie outside every town of {self.county.name}; '
                                        f'skipped: {_examples(outside)}.')
        if other_county:
            self.result.notes.append(f'{len(other_county)} well(s) filed under this county code but named and '
                                     f'located in another county; skipped: {_examples(other_county)}.')
        missing = sorted(set(self.existing) - seen)
        if missing:
            self.result.warnings.append(f'{len(missing)} loaded well(s) are no longer in DEC\'s data; kept as they '
                                        f'were: {_examples(missing)}.')
        self.result.notes.append(f'{len(records)} DEC rows read; {not_loaded} not loaded because their status is '
                                 'not Active or Inactive (D63).')
        return self.result

    def add(self, record, point):
        # locality is left empty on purpose: the site_set_locality trigger sets it from the point.
        site = Site(name=self.name(record), site_type_id=SITE_TYPE, data_source=self.source,
                    source_site_id=record.api_well_number, location=point)
        site.save(using=self.alias)
        WellDetail(site=site, api_well_number=format_api(record.api_well_number),
                   **{f: getattr(record, f) for f in DETAIL_FIELDS}).save(using=self.alias)
        self.result.added += 1

    def update(self, site, record, point):
        changed_site = [f for f, new in (('name', self.name(record)),) if getattr(site, f) != new]
        if not site.location.equals_exact(point, tolerance=1e-9):
            changed_site.append('location')
        if changed_site:
            site.name, site.location = self.name(record), point
            site.save(using=self.alias, update_fields=changed_site)

        detail = getattr(site, 'welldetail', None)
        if detail is None:   # a site row without its detail row (e.g. an interrupted manual edit): restore it
            WellDetail(site=site, api_well_number=format_api(record.api_well_number),
                       **{f: getattr(record, f) for f in DETAIL_FIELDS}).save(using=self.alias)
            changed_detail = ['detail']
        else:
            changed_detail = [f for f in DETAIL_FIELDS if getattr(detail, f) != getattr(record, f)]
            if changed_detail:
                for f in changed_detail:
                    setattr(detail, f, getattr(record, f))
                detail.save(using=self.alias, update_fields=changed_detail)

        if changed_site or changed_detail:
            self.result.updated += 1
        else:
            self.result.unchanged += 1

    @staticmethod
    def name(record):
        return (record.name or f'Well {format_api(record.api_well_number)}')[:200]
