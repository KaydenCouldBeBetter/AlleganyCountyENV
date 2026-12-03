"""Write USGS daily values into the database (docs/session-5-usgs-importer-plan.md, sections 2-3).

Runs as envdb_import: it reads reference data, upserts sites and observations, and keeps qualifier flags in sync.
The database enforces the rules too (0014: never 'rejected', never a row a person reviewed); this module follows
them so a normal run is never refused.

    run, result = import_usgs(alias, county, UsgsClient(api_key))
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib.gis.geos import Point
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Min, Q

from core.importers.runs import ImportResult, execute_run, start_run
from core.importers.usgs import DAILY_MEAN, LOCAL_TZ
from core.models import DataSource, Locality, Observation, ObservationQualifier, Parameter, Qualifier, Site

SOURCE_NAME = 'USGS Water Data APIs'   # seeded by migration 0010
HISTORY_START = date(2016, 1, 1)       # D18: observations 2016 to present
ROUTINE_DAYS = 30                      # D59: routine re-runs look back at least this far

# USGS parameter code -> (our parameter code, the unit USGS must report it in). Seeded by 0010 / 0013.
PARAMETERS = {
    '00060': ('streamflow', 'ft^3/s'),
    '72019': ('groundwater_depth', 'ft'),
    '00065': ('gage_height', 'ft'),
}
SITE_TYPES = {'ST': 'stream_gage', 'GW': 'groundwater_well'}  # USGS site type code -> our site_type code
APPROVAL = {'Approved': ('validated', 'A'), 'Provisional': ('provisional', 'P')}  # D55, D56
QUALIFIER_CODES = {'ESTIMATED': 'e', 'ICE': 'Ice', 'REVISED': 'R', 'GREATERTHAN': '>', 'LESSTHAN': '<', 'EQUIP': 'Eqp'}
SIX_PLACES = Decimal('0.000001')       # Observation.value has 6 decimal places
MAX_EXAMPLES = 5                       # example days listed per warning or note


def import_usgs(alias, county, client, *, start=None, end=None, sites=None, today=None, request=None):
    """Import every live USGS daily series in `county` (a county Locality). Returns (ImportRun, ImportResult).
    start/end override the window (D59); sites limits the run to these monitoring location ids."""
    source = DataSource.objects.using(alias).filter(name=SOURCE_NAME).first()
    if source is None:
        raise ImproperlyConfigured(f'Data source {SOURCE_NAME!r} is missing; run the migrations (0010).')
    run = start_run(alias, source, locality=county, request=request)
    loader = _Loader(alias, county, client, source, start, end, sites, today or datetime.now(LOCAL_TZ).date())
    return run, execute_run(alias, run, loader.load)


def owned_by_importer(obs):
    """Mirror of the import_update policy (0014, 0032): provisional, or validated by the importer itself (D54, D55),
    and never corrected by a person."""
    return obs.corrected_at is None and (obs.status == 'provisional' or (
        obs.status == 'validated' and obs.import_run_id is not None and obs.reviewed_by_id is None))


# The same rule as owned_by_importer, for queries.
OWNED = Q(corrected_at__isnull=True) & (
    Q(status='provisional') | Q(status='validated', import_run__isnull=False, reviewed_by__isnull=True))


def plain(number):
    """Decimal('100000.000000') -> '100000' (normalize() alone would give '1E+5')."""
    return f'{number.normalize():f}'


def record_id(series, day):
    return f'{series.site_id}:{series.parameter_code}:{DAILY_MEAN}:{day.isoformat()}'


def local_midnight(day):
    """Daily values are stored at local midnight America/New_York (design B); Django saves them as UTC."""
    return datetime.combine(day, time.min, tzinfo=LOCAL_TZ)


class _Loader:
    def __init__(self, alias, county, client, source, start, end, sites, today):
        self.alias, self.county, self.client, self.source = alias, county, client, source
        self.start, self.end, self.sites, self.today = start, end, set(sites or ()), today
        self.result = ImportResult()
        self.unknown_words = set()

    # --- whole run ----------------------------------------------------------------------------------
    def load(self, run):
        self.run = run
        self.parameters = {p.code: p for p in Parameter.objects.using(self.alias).filter(
            code__in=[ours for ours, _ in PARAMETERS.values()])}
        missing = {ours for ours, _ in PARAMETERS.values()} - set(self.parameters)
        if missing:
            raise ImproperlyConfigured(f'Parameters {sorted(missing)} are missing; run the migrations (0010, 0013).')
        self.qualifiers = Qualifier.objects.using(self.alias).in_bulk(field_name='code')

        state, county3 = self.county.fips[:2], self.county.fips[2:]
        all_series = self.client.discover_series(state, county3, set(PARAMETERS), self.start or HISTORY_START)
        if self.sites:
            for absent in sorted(self.sites - {s.site_id for s in all_series}):
                self.result.warnings.append(f'{absent}: no live daily series found in county {self.county.fips}.')
            all_series = [s for s in all_series if s.site_id in self.sites]

        for series in all_series:
            self.load_series(series)

        if self.unknown_words:
            self.result.warnings.append(
                f'Unknown USGS qualifier(s) {", ".join(sorted(self.unknown_words))}: values imported without them. '
                'An Admin can add the qualifier and re-run.')
        self.result.sha256, self.result.size_bytes = self.client.checksum, self.client.bytes_read
        return self.result

    # --- one series ---------------------------------------------------------------------------------
    def load_series(self, series):
        label = f'{series.site_id} {series.parameter_code}'
        site_type = SITE_TYPES.get(series.site_type_code)
        if site_type is None:
            self.result.warnings.append(f'{label}: USGS site type {series.site_type_code!r} is not mapped; skipped.')
            return
        point = Point(series.lon, series.lat, srid=4326)
        if not Locality.objects.using(self.alias).filter(level='town', parent=self.county, boundary__covers=point).exists():
            self.result.warnings.append(
                f'{label}: location ({series.lat:.5f}, {series.lon:.5f}) is outside every town of '
                f'{self.county.name}; skipped.')
            return

        site = self.upsert_site(series, site_type, point)
        parameter = self.parameters[PARAMETERS[series.parameter_code][0]]
        first = self.start or self.default_start(site, parameter)
        last = self.end or self.today
        if first > last:
            return
        values = self.client.daily_values(series, first, last)
        self.write(series, site, parameter, values)

    def upsert_site(self, series, site_type, point):
        name = series.site_name[:200]
        site = Site.objects.using(self.alias).filter(data_source=self.source, source_site_id=series.site_id).first()
        if site is None:
            # locality is left empty on purpose: the site_set_locality trigger sets it from the point.
            site = Site(name=name, site_type_id=site_type, data_source=self.source, source_site_id=series.site_id,
                        location=point)
            site.save(using=self.alias)
            self.result.notes.append(f'Site {series.site_id} ({name}): added.')
            return site
        changed = [f for f, new in (('name', name), ('site_type_id', site_type)) if getattr(site, f) != new]
        if not site.location.equals_exact(point, tolerance=1e-9):
            changed.append('location')
        if changed:
            site.name, site.site_type_id, site.location = name, site_type, point
            site.save(using=self.alias, update_fields=changed)
            self.result.notes.append(f'Site {series.site_id}: updated {", ".join(changed)}.')
        return site

    def default_start(self, site, parameter):
        """D59: everything since 2016 on the first load; afterwards the earlier of 30 days ago and the oldest
        value USGS has not approved yet, so approvals and revisions are picked up. Only values the importer may
        still change count: one a person reviewed or corrected keeps its 'P' flag for good."""
        mine = Observation.objects.using(self.alias).filter(data_source=self.source, site=site, parameter=parameter)
        if not mine.exists():
            return HISTORY_START
        routine = self.today - timedelta(days=ROUTINE_DAYS)
        oldest_provisional = mine.filter(OWNED, qualifiers__code='P').aggregate(m=Min('observed_at'))['m']
        if oldest_provisional is None:
            return routine
        return min(routine, oldest_provisional.astimezone(LOCAL_TZ).date())

    # --- values -------------------------------------------------------------------------------------
    def parse(self, series, parameter, value, seen_days):
        """Return (number, status, flag codes) or a reason string if the value cannot be used."""
        if value.day in seen_days:
            return 'duplicate day'
        seen_days.add(value.day)
        expected_unit = PARAMETERS[series.parameter_code][1]
        if value.unit != expected_unit:
            return f'unit {value.unit!r} instead of {expected_unit!r}'
        try:
            number = Decimal(value.value).quantize(SIX_PLACES)
        except (InvalidOperation, TypeError, ValueError):
            return f'not a number ({value.value!r})'
        if not number.is_finite():
            return f'not a number ({value.value!r})'
        if not parameter.plausible_min <= number <= parameter.plausible_max:
            return f'outside the plausible range {plain(parameter.plausible_min)} to {plain(parameter.plausible_max)}'
        if value.approval_status not in APPROVAL:
            return f'unknown approval status {value.approval_status!r}'
        status, approval_code = APPROVAL[value.approval_status]
        codes = {approval_code}
        for word in value.qualifiers:
            code = QUALIFIER_CODES.get(word)
            if code is None or code not in self.qualifiers:
                self.unknown_words.add(word)  # D57: import the value without this flag
            else:
                codes.add(code)
        if approval_code not in self.qualifiers:
            raise ImproperlyConfigured(f'Qualifier {approval_code!r} is missing; run the migrations (0013).')
        return number, status, codes

    def _existing_values(self, keys):
        existing = {o.source_record_id: o for o in Observation.objects.using(self.alias).filter(
            data_source=self.source, source_record_id__in=keys)}
        flags = defaultdict(dict)  # observation id -> {code: junction row id}
        for row_id, obs_id, code in ObservationQualifier.objects.using(self.alias).filter(
                observation_id__in=[o.pk for o in existing.values()]).values_list('id', 'observation_id', 'qualifier__code'):
            flags[obs_id][code] = row_id
        return existing, flags

    def write(self, series, site, parameter, values):
        label = f'{series.site_id} {series.parameter_code}'
        keys = [record_id(series, v.day) for v in values]
        existing, flags = self._existing_values(keys)
        new_rows = []
        changed, add_flags, drop_flags = [], [], []
        rejected, kept_reviewed = defaultdict(list), []
        seen_days = set()

        for value, key in zip(values, keys):
            parsed = self.parse(series, parameter, value, seen_days)
            if isinstance(parsed, str):
                rejected[parsed].append(value.day)
                continue
            number, status, codes = parsed
            obs = existing.get(key)
            if obs is None:
                obs = Observation(
                    site=site, parameter=parameter, observed_at=local_midnight(value.day), value=number,
                    data_source=self.source, source_record_id=key, import_run=self.run, status=status, reject_reason='')
                new_rows.append((obs, codes))
                continue
            if not owned_by_importer(obs):
                self.result.skipped += 1  # D54, 0032: a person reviewed or corrected it
                if obs.value != number:
                    kept_reviewed.append(f'{value.day} (kept {plain(obs.value)}, USGS now {plain(number)})')
                continue
            current = flags[obs.pk]
            fields_changed = obs.value != number or obs.status != status
            if not fields_changed and current.keys() == codes:
                self.result.unchanged += 1
                continue
            if fields_changed:
                obs.value, obs.status, obs.import_run = number, status, self.run
                changed.append(obs)
            add_flags += [ObservationQualifier(observation=obs, qualifier=self.qualifiers[c]) for c in codes - current.keys()]
            drop_flags += [current[c] for c in current.keys() - codes]
            self.result.updated += 1

        self._write_batch(label, new_rows, changed, add_flags, drop_flags)
        self._report_unwritten(label, rejected, kept_reviewed)

    def _write_batch(self, label, new_rows, changed, add_flags, drop_flags):
        if new_rows:
            created = Observation.objects.using(self.alias).bulk_create(
                [obs for obs, _ in new_rows], batch_size=1000)
            for obs, (_, codes) in zip(created, new_rows):
                add_flags += [ObservationQualifier(observation=obs, qualifier=self.qualifiers[c]) for c in codes]
            self.result.added += len(created)
        if changed:
            matched = Observation.objects.using(self.alias).bulk_update(
                changed, ['value', 'status', 'import_run'], batch_size=1000)
            if matched != len(changed):
                # RLS refused some rows, e.g. a Steward reviewed them during this run. Fail rather than lose a change.
                raise RuntimeError(f'{label}: the database updated {matched} of {len(changed)} observations.')
        if drop_flags:
            ObservationQualifier.objects.using(self.alias).filter(pk__in=drop_flags).delete()
        if add_flags:
            ObservationQualifier.objects.using(self.alias).bulk_create(add_flags, batch_size=1000)

    def _report_unwritten(self, label, rejected, kept_reviewed):
        for reason, days in rejected.items():
            self.result.rejected += len(days)
            examples = ', '.join(d.isoformat() for d in days[:MAX_EXAMPLES]) + (' …' if len(days) > MAX_EXAMPLES else '')
            self.result.warnings.append(f'{label}: {len(days)} value(s) rejected, {reason}: {examples}')
        if kept_reviewed:
            more = ' …' if len(kept_reviewed) > MAX_EXAMPLES else ''
            self.result.notes.append(f'{label}: {len(kept_reviewed)} reviewed or corrected value(s) differ from USGS and were '
                                     f'kept (D54): {"; ".join(kept_reviewed[:MAX_EXAMPLES])}{more}')
