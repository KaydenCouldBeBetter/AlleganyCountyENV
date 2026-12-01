"""Write DEC environmental remediation (cleanup) sites into the database (R10; decision D66).

Runs as envdb_import: reads reference data, adds and updates Site + RemediationDetail rows, never deletes
(session 3). D66: every program and every site class is loaded; the class says whether a site is an open case or
closed, so completed cleanups stay on the record.
    run, result = import_dec_remediation(alias, county, DecRemediationClient())
"""
from django.contrib.gis.geos import Point
from django.core.exceptions import ImproperlyConfigured

from core.importers.runs import ImportResult, execute_run, start_run
from core.models import DataSource, Locality, RemediationDetail, Site

SOURCE_NAME = 'NYS DEC Environmental Remediation Sites'   # seeded by migration 0017
SITE_TYPE = 'remediation_site'
MAX_EXAMPLES = 5


def import_dec_remediation(alias, county, client, *, request=None):
    """Import the DEC cleanup sites of `county` (a county Locality). Returns (ImportRun, ImportResult)."""
    source = DataSource.objects.using(alias).filter(name=SOURCE_NAME).first()
    if source is None:
        raise ImproperlyConfigured(f'Data source {SOURCE_NAME!r} is missing; run the migrations (0017).')
    run = start_run(alias, source, locality=county, request=request)
    return run, execute_run(alias, run, _Loader(alias, county, client, source).load)


def _examples(codes):
    shown = ', '.join(codes[:MAX_EXAMPLES])
    return shown + (f' and {len(codes) - MAX_EXAMPLES} more' if len(codes) > MAX_EXAMPLES else '')


class _Loader:
    def __init__(self, alias, county, client, source):
        self.alias, self.county, self.client, self.source = alias, county, client, source
        self.result = ImportResult()

    def load(self, run):
        towns = list(Locality.objects.using(self.alias).filter(level='town', parent=self.county))
        if not towns:
            raise ImproperlyConfigured(f'{self.county.name} has no towns loaded; run add_locality first.')
        self.towns = [t.boundary.prepared for t in towns]

        # D20: by geometry. The box is the county's extent; the exact town check below drops what lies outside.
        west, south, east, north = self.county.boundary.extent
        records, problems = self.client.sites_in_box(west, south, east, north)
        self.result.sha256, self.result.size_bytes = self.client.checksum, self.client.bytes_read
        if problems:
            self.result.rejected += len(problems)
            self.result.warnings.append(f'{len(problems)} site(s) could not be read: {"; ".join(problems[:MAX_EXAMPLES])}.')

        existing = {s.source_site_id: s for s in
                    Site.objects.using(self.alias).filter(data_source=self.source).select_related('remediationdetail')}
        unlocated, outside = [], []
        seen = set()
        for record in records:
            seen.add(record.program_number)
            site = existing.get(record.program_number)
            if record.lat is None:
                if site is None:
                    unlocated.append(record.program_number)
                    continue
                point = site.location   # DEC dropped the location: keep ours, still update the details
            else:
                point = Point(record.lon, record.lat, srid=4326)
            if not any(town.covers(point) for town in self.towns):
                outside.append(record)   # the box's corners reach into neighbouring counties
                continue
            if site is None:
                self.add(record, point)
            else:
                self.update(site, record, point)

        self.result.rejected += len(unlocated)
        if unlocated:
            self.result.warnings.append(f"{len(unlocated)} site(s) have no location in DEC's data; skipped: "
                                        f'{_examples(unlocated)}.')
        here = self.county.name.removesuffix(' County').casefold()
        elsewhere = [r.program_number for r in outside if r.county.casefold() != here]
        strays = [r.program_number for r in outside if r.county.casefold() == here]
        if elsewhere:
            self.result.notes.append(f'{len(elsewhere)} site(s) in the box but in another county; skipped.')
        if strays:
            # DEC files these under this county, yet the point is outside every town: worth a look.
            self.result.rejected += len(strays)
            self.result.warnings.append(f'{len(strays)} site(s) filed under {self.county.name} lie outside every '
                                        f'town; skipped: {_examples(strays)}.')
        missing = sorted(set(existing) - seen)
        if missing:
            self.result.warnings.append(f"{len(missing)} loaded site(s) are no longer in DEC's data; kept as they "
                                        f'were: {_examples(missing)}.')
        return self.result

    def detail_values(self, record):
        return {'program': record.program_type, 'classification': record.site_class}

    def add(self, record, point):
        # locality is left empty on purpose: the site_set_locality trigger sets it from the point.
        site = Site(name=self.name(record), site_type_id=SITE_TYPE, data_source=self.source,
                    source_site_id=record.program_number, location=point)
        site.save(using=self.alias)
        RemediationDetail(site=site, dec_site_number=record.program_number,
                          **self.detail_values(record)).save(using=self.alias)
        self.result.added += 1
        self.result.notes.append(f'Site {record.program_number} ({site.name}): added.')

    def update(self, site, record, point):
        changed = []
        if site.name != self.name(record):
            site.name = self.name(record)
            changed.append('name')
        if not site.location.equals_exact(point, tolerance=1e-9):
            site.location = point
            changed.append('location')
        if changed:
            site.save(using=self.alias, update_fields=changed)

        detail = getattr(site, 'remediationdetail', None)
        values = self.detail_values(record)
        if detail is None:   # a site row without its detail row: restore it
            RemediationDetail(site=site, dec_site_number=record.program_number, **values).save(using=self.alias)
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
            self.result.notes.append(f'Site {record.program_number}: updated {", ".join(changed)}.')
        else:
            self.result.unchanged += 1

    @staticmethod
    def name(record):
        return (record.name or f'Cleanup site {record.program_number}')[:200]
