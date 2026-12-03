"""Write Water Quality Portal results into the database (R3; docs/session-6-water-quality-plan.md section 2; D69-D73).

Runs as envdb_import: reads reference data, adds and updates sites and observations, keeps flags in sync, never
deletes (session 3). What each result means is decided in core/importers/wqp_mapping.py; this module adds what needs
the database: one reading per visit, plausible ranges, sites, water classes and writes.

    run, result = import_wqp(alias, county, WqpClient())
"""
from collections import Counter, defaultdict
from datetime import date, datetime, time

from django.contrib.gis.geos import Point
from django.core.exceptions import ImproperlyConfigured

from core.importers.runs import ImportResult, execute_run, start_run
from core.importers.usgs_loader import owned_by_importer, plain
from core.importers.water_classes import water_class_for
from core.importers.wqp import LOCAL_TZ
from core.importers.wqp_mapping import RULES, Reading, interpret, site_type
from core.models import DataSource, Locality, Observation, ObservationQualifier, Parameter, Qualifier, Site, WaterClass

SOURCE_NAME = 'Water Quality Portal'   # seeded by migration 0020
HISTORY_START = date(2016, 1, 1)       # D18
PARAMETER_CODES = sorted({r.parameter for r in RULES if r.parameter})
FLAG_CODES = ('<', 'e')                # the qualifiers this importer sets (seeded by 0013)
MAX_EXAMPLES = 5


def import_wqp(alias, county, client, *, since=None, request=None):
    """Import the county's water-quality results since `since` (default 2016-01-01: the whole history, every run).
    Returns (ImportRun, ImportResult)."""
    source = DataSource.objects.using(alias).filter(name=SOURCE_NAME).first()
    if source is None:
        raise ImproperlyConfigured(f'Data source {SOURCE_NAME!r} is missing; run the migrations (0020).')
    run = start_run(alias, source, locality=county, request=request)
    loader = _Loader(alias, county, client, source, since or HISTORY_START)
    return run, execute_run(alias, run, loader.load)


def _examples(items):
    items = list(items)
    shown = ', '.join(str(i) for i in items[:MAX_EXAMPLES])
    return shown + (f' and {len(items) - MAX_EXAMPLES} more' if len(items) > MAX_EXAMPLES else '')


def _counts(counter):
    """Counter({'a': 2, 'b': 1}) -> 'a 2, b 1' (largest first)."""
    return ', '.join(f'{key} {n}' for key, n in counter.most_common())


class _Loader:
    def __init__(self, alias, county, client, source, since):
        self.alias, self.county, self.client, self.source, self.since = alias, county, client, source, since
        self.result = ImportResult()
        self.rejected = Counter()          # (parameter, reason) -> count

    # --- whole run ----------------------------------------------------------------------------------
    def load(self, run):
        self.run = run
        self.reference_data()
        stations = {s.site_id: s for s in self.client.stations(self.county.fips, self.since)}
        results, problems = self.client.results(self.county.fips, self.since)
        self.result.sha256, self.result.size_bytes = self.client.checksum, self.client.bytes_read
        if problems:   # also rejected by the mapping (no instant); listed here with the client's detail
            self.result.warnings.append(f'{len(problems)} result(s) with an unreadable date or time zone, e.g. '
                                        f'{"; ".join(problems[:MAX_EXAMPLES])}.')

        by_site = self.choose(results)
        self.write_sites_and_readings(by_site, stations)
        self.report_vanished({r.record_id for readings in by_site.values() for _, r in readings})
        for (parameter, reason), n in sorted(self.rejected.items()):
            self.result.rejected += n
            self.result.warnings.append(f'{parameter}: {n} value(s) rejected, {reason}.')
        return self.result

    def reference_data(self):
        self.parameters = Parameter.objects.using(self.alias).in_bulk(PARAMETER_CODES, field_name='code')
        missing = set(PARAMETER_CODES) - set(self.parameters)
        if missing:
            raise ImproperlyConfigured(f'Parameters {sorted(missing)} are missing; run the migrations (0020).')
        self.qualifiers = Qualifier.objects.using(self.alias).in_bulk(FLAG_CODES, field_name='code')
        if set(FLAG_CODES) - set(self.qualifiers):
            raise ImproperlyConfigured(f'Qualifiers {FLAG_CODES} are missing; run the migrations (0013).')
        self.classes = WaterClass.objects.using(self.alias).in_bulk(field_name='code')
        self.towns = [t.boundary.prepared for t in
                      Locality.objects.using(self.alias).filter(level='town', parent=self.county)]
        if not self.towns:
            raise ImproperlyConfigured(f'{self.county.name} has no towns loaded; run add_locality first.')

    # --- one reading per site, parameter and instant (D69) --------------------------------------------
    def choose(self, results):
        """Interpret every result, keep the best reading of each (site, parameter, instant), count the rest.
        Returns {site_id: [(result, Reading)]}."""
        skipped = defaultdict(Counter)     # kind -> Counter(reason)
        unknown_codes = Counter()
        candidates = defaultdict(list)
        for res in results:
            out = interpret(res)
            if isinstance(out, Reading):
                candidates[(res.site_id, out.parameter, res.observed_at)].append((res, out))
            elif out.kind == 'rejected':
                self.rejected[(out.parameter, out.reason)] += 1
            else:
                skipped[out.kind][out.reason] += 1

        by_site, second, ties = defaultdict(list), Counter(), []
        for (site_id, parameter, observed_at), found in candidates.items():
            found.sort(key=lambda c: (c[1].priority, not c[1].lab))
            rank = lambda c: (c[1].priority, c[1].lab)
            if len(found) > 1 and rank(found[0]) == rank(found[1]):
                ties.append(f'{site_id} {parameter} {observed_at:%Y-%m-%d %H:%M}')
                self.rejected[(parameter, 'two results for one visit, neither preferred (not loaded)')] += len(found)
                continue
            res, reading = found[0]
            value_range = self.parameters[parameter]
            if not value_range.plausible_min <= reading.value <= value_range.plausible_max:
                self.rejected[(parameter, f'outside the plausible range {plain(value_range.plausible_min)} to '
                                          f'{plain(value_range.plausible_max)} (e.g. {plain(reading.value)})')] += 1
                continue
            by_site[site_id].append((res, reading))
            unknown_codes.update(reading.unknown_codes)
            if len(found) > 1:
                second[parameter] += len(found) - 1

        ids = [r.record_id for readings in by_site.values() for _, r in readings]
        if len(ids) != len(set(ids)):   # cannot happen: an activity is one site and one instant
            raise RuntimeError(f'WQP record ids are not unique: {_examples(k for k, n in Counter(ids).items() if n > 1)}')

        if skipped['unmapped']:
            self.result.warnings.append('New spellings of measures we load, not loaded (add a rule in '
                                        f'core/importers/wqp_mapping.py): {_counts(skipped["unmapped"])}.')
        if unknown_codes:
            self.result.warnings.append(f'Unknown WQP qualifier code(s) {", ".join(sorted(unknown_codes))}: values '
                                        'imported without them (D71).')
        if ties:
            self.result.warnings.append(f'{len(ties)} visit(s) with two equally preferred results: {_examples(ties)}.')
        if second:
            self.result.notes.append(f'Second measurement of a visit left out (D69): {_counts(second)}.')
        if skipped['left_out']:
            self.result.notes.append(f'Measures left out: {_counts(skipped["left_out"])}.')
        if skipped['qc']:
            self.result.notes.append(f'Quality-control results skipped: {sum(skipped["qc"].values())}.')
        self.result.notes.append(f'Results of other measures, not loaded: {sum(skipped["other"].values())}.')
        return by_site

    # --- sites and observations -------------------------------------------------------------------------
    def write_sites_and_readings(self, by_site, stations):
        existing_sites = {s.source_site_id: s for s in Site.objects.using(self.alias).filter(data_source=self.source)}
        unclassified, outside, no_station = [], [], []
        writable = []   # (site, [(result, Reading)])
        for site_id, readings in sorted(by_site.items()):
            station = stations.get(site_id)
            if station is None or station.lat is None:
                no_station.append(site_id)
                for _, r in readings:
                    self.rejected[(r.parameter, 'station has no location in the WQP station list')] += 1
                continue
            point = Point(station.lon, station.lat, srid=4326)
            if not any(town.covers(point) for town in self.towns):
                outside.append(site_id)   # D60: the site_set_locality trigger would refuse it
                for _, r in readings:
                    self.rejected[(r.parameter, 'station outside every town of the county')] += 1
                continue
            site = self.upsert_site(existing_sites.get(site_id), station, point)
            if site.water_class_id is None:
                unclassified.append(site_id)
            writable.append((site, readings))

        if no_station:
            self.result.warnings.append(f'{len(no_station)} station(s) without a location: {_examples(no_station)}.')
        if outside:
            self.result.warnings.append(f'{len(outside)} station(s) outside every town of {self.county.name}: '
                                        f'{_examples(outside)}.')
        if unclassified:
            self.result.notes.append(f'{len(unclassified)} site(s) without a water class (no comparison with '
                                     f'standards until a Steward sets one): {_examples(unclassified)}.')
        not_created = len(set(stations) - set(by_site) - set(existing_sites))
        if not_created:
            self.result.notes.append(f'{not_created} station(s) with nothing to load: no site created.')
        self.write_readings(writable)

    def upsert_site(self, site, station, point):
        name, kind = (station.name or station.site_id)[:200], site_type(station.type_name)
        if site is None:
            # locality is left empty on purpose: the site_set_locality trigger sets it from the point.
            site = Site(name=name, site_type_id=kind, data_source=self.source, source_site_id=station.site_id,
                        location=point)
            self.classify(site, station.site_id)
            site.save(using=self.alias)
            self.result.notes.append(f'Site {station.site_id} ({name}): added'
                                     + (f', class {site.water_class.code}.' if site.water_class_id else '.'))
            return site
        changed = [f for f, new in (('name', name), ('site_type_id', kind)) if getattr(site, f) != new]
        if not site.location.equals_exact(point, tolerance=1e-9):
            changed.append('location')
        site.name, site.site_type_id, site.location = name, kind, point   # the type first: wells are GA by type
        if site.water_class_id is None:
            # D73: a Steward may have set the class since the bulk read. Hold the row until the import commits.
            site.refresh_from_db(using=self.alias, fields=['water_class', 'water_class_citation'],
                                 from_queryset=Site.objects.select_for_update())
        if site.water_class_id is None and self.classify(site, station.site_id):
            changed += ['water_class', 'water_class_citation']   # D73: only a site without a class
        if changed:
            site.save(using=self.alias, update_fields=changed)
            self.result.notes.append(f'Site {station.site_id}: updated {", ".join(changed)}.')
        return site

    def classify(self, site, station_id):
        """Set the class from core/importers/water_classes.py (D73). True if one was set."""
        known = water_class_for(station_id, site.site_type_id)
        if known is None:
            return False
        code, citation = known
        if code not in self.classes:
            raise ImproperlyConfigured(f'Water class {code!r} is missing; run the migrations (0022).')
        site.water_class, site.water_class_citation = self.classes[code], citation
        return True

    def write_readings(self, writable):
        keys = [r.record_id for _, readings in writable for _, r in readings]
        existing = {o.source_record_id: o for o in Observation.objects.using(self.alias).filter(
            data_source=self.source, source_record_id__in=keys)}
        flags = defaultdict(dict)   # observation id -> {code: junction row id}
        for row_id, obs_id, code in ObservationQualifier.objects.using(self.alias).filter(
                observation_id__in=[o.pk for o in existing.values()]).values_list('id', 'observation_id', 'qualifier__code'):
            flags[obs_id][code] = row_id

        new_rows, new_flags, changed, add_flags, drop_flags, kept_reviewed = [], [], [], [], [], []
        added = Counter()
        for site, readings in writable:
            for res, r in readings:
                parameter = self.parameters[r.parameter]
                obs = existing.get(r.record_id)
                if obs is None:
                    new_rows.append(Observation(
                        site=site, parameter=parameter, observed_at=res.observed_at, value=r.value,
                        data_source=self.source, source_record_id=r.record_id, import_run=self.run, status=r.status,
                        reject_reason=''))
                    new_flags.append(r.flags)
                    added[r.parameter] += 1
                    continue
                if not owned_by_importer(obs):
                    self.result.skipped += 1   # D54, 0032: a person reviewed or corrected it
                    if obs.value != r.value:
                        kept_reviewed.append(f'{r.record_id} (kept {plain(obs.value)}, WQP now {plain(r.value)})')
                    continue
                current = flags[obs.pk]
                same = (obs.value == r.value and obs.status == r.status and obs.observed_at == res.observed_at
                        and set(current) == set(r.flags))
                if same:
                    self.result.unchanged += 1
                    continue
                if (obs.value, obs.status, obs.observed_at) != (r.value, r.status, res.observed_at):
                    obs.value, obs.status, obs.observed_at, obs.import_run = r.value, r.status, res.observed_at, self.run
                    changed.append(obs)
                add_flags += [ObservationQualifier(observation=obs, qualifier=self.qualifiers[c])
                              for c in set(r.flags) - set(current)]
                drop_flags += [current[c] for c in set(current) - set(r.flags)]
                self.result.updated += 1

        if new_rows:
            created = Observation.objects.using(self.alias).bulk_create(new_rows, batch_size=1000)
            for obs, codes in zip(created, new_flags):
                add_flags += [ObservationQualifier(observation=obs, qualifier=self.qualifiers[c]) for c in codes]
            self.result.added += len(created)
            self.result.notes.append(f'Added by measure: {_counts(added)}.')
        if changed:
            matched = Observation.objects.using(self.alias).bulk_update(
                changed, ['value', 'status', 'observed_at', 'import_run'], batch_size=1000)
            if matched != len(changed):
                # RLS refused some rows, e.g. a Steward reviewed them during this run. Fail rather than lose a change.
                raise RuntimeError(f'The database updated {matched} of {len(changed)} observations.')
        if drop_flags:
            ObservationQualifier.objects.using(self.alias).filter(pk__in=drop_flags).delete()
        if add_flags:
            ObservationQualifier.objects.using(self.alias).bulk_create(add_flags, batch_size=1000)
        if kept_reviewed:
            self.result.notes.append(f'{len(kept_reviewed)} reviewed or corrected value(s) differ from WQP and were kept (D54): '
                                     f'{_examples(kept_reviewed)}')

    def report_vanished(self, seen_ids):
        """Results loaded earlier that WQP no longer returns are kept, never deleted (session 3), and reported."""
        since = datetime.combine(self.since, time.min, tzinfo=LOCAL_TZ)
        gone = (Observation.objects.using(self.alias).filter(data_source=self.source, observed_at__gte=since)
                .exclude(source_record_id__in=seen_ids).order_by('source_record_id'))
        count = gone.count()
        if count:
            shown = list(gone.values_list('source_record_id', flat=True)[:MAX_EXAMPLES])
            self.result.warnings.append(f"{count} loaded result(s) are no longer in WQP's data; kept as they were: "
                                        f'{", ".join(shown)}{" and more" if count > len(shown) else ""}.')
