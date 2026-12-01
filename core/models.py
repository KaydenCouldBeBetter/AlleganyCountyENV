"""Base tables for the Allegany County environmental data system.

Schema follows allegany-env-ui/docs/design.md (parts A and B). Triggers, RLS,
grants, the geography index and composite foreign keys are not expressible in
the ORM and live in hand-written migrations.
"""
from django.conf import settings
from django.contrib.gis.db import models
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db.models import F, Func, Q, Value
from django.db.models.functions import Coalesce, Now


# --- Places -----------------------------------------------------------------

class Locality(models.Model):
    """A county or a town (TIGER county subdivision). Hierarchy: county -> town."""
    LEVELS = [('county', 'County'), ('town', 'Town')]

    name = models.CharField(max_length=120)
    level = models.CharField(max_length=10, choices=LEVELS)
    fips = models.CharField(max_length=15, unique=True, help_text='Digits only: state+county, plus subdivision for towns.')
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='children')
    boundary = models.MultiPolygonField(srid=4326)
    land_area_km2 = models.DecimalField(max_digits=10, decimal_places=1, null=True, blank=True)

    class Meta:
        verbose_name_plural = 'localities'
        constraints = [
            models.CheckConstraint(condition=Q(level__in=['county', 'town']), name='locality_level_valid'),
            models.CheckConstraint(condition=Q(fips__regex=r'^[0-9]+$'), name='locality_fips_digits'),
            models.CheckConstraint(
                condition=Q(level='county', parent__isnull=True) | Q(level='town', parent__isnull=False),
                name='locality_parent_matches_level',
            ),
        ]
        indexes = [models.Index(fields=['parent'], name='locality_parent_idx')]

    def __str__(self):
        return self.name


# --- Reference data ---------------------------------------------------------

class DataSource(models.Model):
    MANUAL = 'Manual entry'  # readings and sites entered in the staff site (0030); never imported

    name = models.CharField(max_length=120, unique=True)
    home_url = models.URLField(blank=True)
    terms = models.TextField(blank=True)
    terms_url = models.URLField(blank=True)
    attribution = models.TextField(help_text='Shown exactly like this wherever this source\'s data appears, and in CSV exports.')

    def __str__(self):
        return self.name


class Unit(models.Model):
    name = models.CharField(max_length=60, unique=True)
    symbol = models.CharField(max_length=20, unique=True)

    def __str__(self):
        return self.symbol


class Parameter(models.Model):
    code = models.CharField(max_length=30, unique=True, help_text='Short code used in exports.')
    name = models.CharField(max_length=120)
    canonical_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name='parameters')
    plausible_min = models.DecimalField(max_digits=20, decimal_places=6)
    plausible_max = models.DecimalField(max_digits=20, decimal_places=6)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(plausible_min__lt=F('plausible_max')), name='parameter_range_ordered'),
        ]

    def __str__(self):
        return self.name


class WaterClass(models.Model):
    code = models.CharField(max_length=10, unique=True, help_text='6 NYCRR Part 701 class, e.g. C or C(T).')
    description = models.CharField(max_length=200)
    citation = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name_plural = 'water classes'

    def __str__(self):
        return self.code


class Standard(models.Model):
    COMPARATORS = [('max', 'max: value must not be above the limit'), ('min', 'min: value must not be below the limit')]
    # Which observation statistic is checked against the limit (D34).
    STATISTICS = [('value', 'value (each reading)'), ('daily_mean', 'daily mean'), ('annual_mean', 'annual mean')]
    AVERAGING = [('single_sample', 'Single sample'), ('daily_average', 'Daily average'), ('annual_mean', 'Annual mean')]

    parameter = models.ForeignKey(Parameter, on_delete=models.PROTECT, related_name='standards')
    water_class = models.ForeignKey(WaterClass, null=True, blank=True, on_delete=models.PROTECT, related_name='standards',
                                    help_text='Leave empty to apply to all classes.')
    comparator = models.CharField(max_length=3, choices=COMPARATORS)
    limit_value = models.DecimalField(max_digits=20, decimal_places=6, help_text="In the parameter's canonical unit.")
    compare_statistic = models.CharField(max_length=12, choices=STATISTICS)
    averaging_period = models.CharField(max_length=15, choices=AVERAGING)
    citation = models.CharField(max_length=200)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True, help_text='Leave empty if the standard still applies.')

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(comparator__in=['max', 'min']), name='standard_comparator_valid'),
            models.CheckConstraint(
                condition=Q(compare_statistic__in=['value', 'daily_mean', 'annual_mean']),
                name='standard_statistic_valid',
            ),
            models.CheckConstraint(
                condition=Q(averaging_period__in=['single_sample', 'daily_average', 'annual_mean']),
                name='standard_averaging_valid',
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F('effective_from')),
                name='standard_dates_ordered',
            ),
            # No overlapping effective dates per (parameter, class, comparator, averaging period).
            # NULL class means "all classes"; NULLs never compare equal in EXCLUDE, so it is coalesced to -1.
            # comparator is in the key so a two-sided standard (pH) can be a min row and a max row.
            ExclusionConstraint(
                name='standard_no_overlap',
                expressions=[
                    ('parameter', RangeOperators.EQUAL),
                    (Coalesce('water_class', Value(-1), output_field=models.IntegerField()), RangeOperators.EQUAL),
                    ('comparator', RangeOperators.EQUAL),
                    ('averaging_period', RangeOperators.EQUAL),
                    (Func(F('effective_from'), F('effective_to'), Value('[]'),
                          function='daterange', output_field=DateRangeField()), RangeOperators.OVERLAPS),
                ],
            ),
        ]

    def __str__(self):
        return f'{self.parameter} {self.comparator} {self.limit_value} ({self.water_class or "all classes"})'


class SiteType(models.Model):
    KINDS = [('monitoring', 'Monitoring'), ('pressure', 'Pressure')]

    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=KINDS)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=['monitoring', 'pressure']), name='site_type_kind_valid'),
        ]

    def __str__(self):
        return self.name


class Qualifier(models.Model):
    code = models.CharField(max_length=10, unique=True)
    meaning = models.CharField(max_length=200)

    def __str__(self):
        return self.code


# --- Sites ------------------------------------------------------------------

class Site(models.Model):
    """A monitoring site or a pressure (well, spill, cleanup site)."""
    name = models.CharField(max_length=200)
    site_type = models.ForeignKey(SiteType, to_field='code', on_delete=models.PROTECT, related_name='sites')
    data_source = models.ForeignKey(DataSource, on_delete=models.PROTECT, related_name='sites')
    # 120 (D72): Water Quality Portal station ids reach 71 characters (Chesapeake Monitoring Cooperative).
    source_site_id = models.CharField(max_length=120, help_text='Unique within the data source.')
    location = models.PointField(srid=4326)
    # D67: 'town' when the source names only the town (DEC spills: a SWIS code, no coordinates). The point is then a
    # stand-in inside that town (ST_PointOnSurface): right for counts per town, never drawn or measured as a place.
    PRECISIONS = [('exact', 'Exact point'), ('town', 'Town only: the point is a stand-in inside the town')]
    location_precision = models.CharField(max_length=5, choices=PRECISIONS, default='exact', db_default='exact')
    # Set by the site_set_locality trigger from the location (refused if outside every town).
    locality = models.ForeignKey(Locality, on_delete=models.PROTECT, related_name='sites', editable=False)
    water_class = models.ForeignKey(WaterClass, null=True, blank=True, on_delete=models.PROTECT, related_name='sites')
    water_class_citation = models.CharField(max_length=200, blank=True,
                                            help_text='Part 800-941 section that classifies this stream.')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['data_source', 'source_site_id'], name='site_source_id_uniq'),
            # Target for the detail tables' composite foreign keys (site_id, site_type_code).
            models.UniqueConstraint(fields=['id', 'site_type'], name='site_id_type_uniq'),
            models.CheckConstraint(
                condition=Q(water_class__isnull=True) | ~Q(water_class_citation=''),
                name='site_water_class_needs_citation',
            ),
            models.CheckConstraint(condition=Q(location_precision__in=['exact', 'town']),
                                   name='site_location_precision_valid'),
        ]
        indexes = [models.Index(fields=['locality'], name='site_locality_idx')]

    def __str__(self):
        return self.name


class _SiteDetail(models.Model):
    """Subtype table: one row per site of the matching type. The composite FK
    (site_id, site_type_code) -> site(id, site_type_id) is added in a RunSQL migration."""
    site = models.OneToOneField(Site, primary_key=True, on_delete=models.CASCADE, related_name='%(class)s')

    class Meta:
        abstract = True


class WellDetail(_SiteDetail):
    site_type_code = models.CharField(max_length=30, default='oil_gas_well', editable=False)
    api_well_number = models.CharField(max_length=20, unique=True)
    well_type = models.CharField(max_length=60, blank=True)
    well_status = models.CharField(max_length=60, blank=True)
    spud_date = models.DateField(null=True, blank=True)
    total_depth_ft = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(site_type_code='oil_gas_well'), name='well_detail_type_code')]


class SpillDetail(_SiteDetail):
    site_type_code = models.CharField(max_length=30, default='spill', editable=False)
    spill_number = models.CharField(max_length=20, unique=True)
    spill_date = models.DateField(null=True, blank=True)
    material_spilled = models.CharField(max_length=200, blank=True)
    quantity_gallons = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    closed_date = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(site_type_code='spill'), name='spill_detail_type_code')]


class RemediationDetail(_SiteDetail):
    site_type_code = models.CharField(max_length=30, default='remediation_site', editable=False)
    dec_site_number = models.CharField(max_length=20, unique=True)
    program = models.CharField(max_length=120, blank=True)
    classification = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=120, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(site_type_code='remediation_site'), name='remediation_detail_type_code'),
        ]


# --- Imports and observations ----------------------------------------------

class ImportRun(models.Model):
    STATUSES = [('running', 'Running'), ('succeeded', 'Succeeded'), ('failed', 'Failed')]

    data_source = models.ForeignKey(DataSource, on_delete=models.PROTECT, related_name='import_runs')
    locality = models.ForeignKey(Locality, null=True, blank=True, on_delete=models.PROTECT, related_name='import_runs',
                                 help_text='Area imported; empty means all of the running Steward\'s towns.')
    run_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                               related_name='import_runs', help_text='Empty for scheduled runs.')
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default='running')
    rows_added = models.PositiveIntegerField(default=0)
    rows_updated = models.PositiveIntegerField(default=0)
    rows_rejected = models.PositiveIntegerField(default=0)
    rows_skipped = models.PositiveIntegerField(default=0)
    file_sha256 = models.CharField(max_length=64, blank=True)
    file_size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    error_message = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(status__in=['running', 'succeeded', 'failed']), name='import_run_status_valid'),
            models.CheckConstraint(
                condition=Q(finished_at__isnull=True) | Q(finished_at__gte=F('started_at')),
                name='import_run_times_ordered',
            ),
            models.CheckConstraint(
                condition=Q(status='running') | Q(finished_at__isnull=False),
                name='import_run_finished_when_done',
            ),
        ]
        indexes = [models.Index(fields=['-started_at'], name='import_run_started_idx')]

    def __str__(self):
        return f'Import #{self.pk}'


class ImportRequest(models.Model):
    """Someone asked for an import in the staff site (S-09); the worker (run_import_requests) runs it. The web role may
    only insert the importer, county and who asked; only the worker can change a request; nobody deletes one (0034)."""
    IMPORTERS = [
        ('usgs', 'USGS daily values'), ('wqp', 'Water Quality Portal results'), ('dec_wells', 'DEC oil and gas wells'),
        ('dec_remediation', 'DEC cleanup sites'), ('dec_spills', 'DEC spill incidents'),
    ]
    WAITING, RUNNING, SUCCEEDED, FAILED = 'waiting', 'running', 'succeeded', 'failed'
    STATUSES = [(WAITING, 'Waiting'), (RUNNING, 'Running'), (SUCCEEDED, 'Succeeded'), (FAILED, 'Failed')]

    importer = models.CharField(max_length=20, choices=IMPORTERS)
    locality = models.ForeignKey(Locality, on_delete=models.PROTECT, related_name='import_requests',
                                 help_text='The county to import.')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='import_requests')
    requested_at = models.DateTimeField(db_default=Now())
    status = models.CharField(max_length=10, choices=STATUSES, default=WAITING, db_default=WAITING)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # Linked in the same transaction that creates the run, so a crash can't leave them apart.
    import_run = models.OneToOneField(ImportRun, null=True, blank=True, on_delete=models.PROTECT, related_name='request')
    error_message = models.TextField(blank=True, default='', db_default='')

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(importer__in=['usgs', 'wqp', 'dec_wells', 'dec_remediation', 'dec_spills']),
                name='import_request_importer_valid'),
            models.CheckConstraint(
                condition=(Q(status='waiting', started_at__isnull=True, finished_at__isnull=True,
                             import_run__isnull=True, error_message='')
                           | Q(status='running', started_at__isnull=False, finished_at__isnull=True, error_message='')
                           | Q(status='succeeded', started_at__isnull=False, finished_at__isnull=False,
                               import_run__isnull=False, error_message='')
                           | Q(status='failed', started_at__isnull=False, finished_at__isnull=False)),
                name='import_request_status_consistent'),
            models.CheckConstraint(
                condition=Q(finished_at__isnull=True) | Q(finished_at__gte=F('started_at')),
                name='import_request_times_ordered'),
            # The second of two identical requests is refused while the first is waiting or running.
            models.UniqueConstraint(fields=['importer', 'locality'], condition=Q(status__in=['waiting', 'running']),
                                    name='import_request_one_at_a_time'),
        ]
        indexes = [models.Index(fields=['-requested_at'], name='import_request_asked_idx')]

    def __str__(self):
        return f'Import request #{self.pk}'


class Observation(models.Model):
    STATUSES = [('provisional', 'Provisional'), ('validated', 'Validated'), ('rejected', 'Rejected')]

    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name='observations')
    parameter = models.ForeignKey(Parameter, on_delete=models.PROTECT, related_name='observations')
    observed_at = models.DateTimeField(help_text='Daily values at local midnight America/New_York; stored UTC.')
    value = models.DecimalField(max_digits=20, decimal_places=6, help_text="In the parameter's canonical unit.")
    data_source = models.ForeignKey(DataSource, on_delete=models.PROTECT, related_name='observations')
    source_record_id = models.CharField(max_length=120, null=True, blank=True)
    import_run = models.ForeignKey(ImportRun, null=True, blank=True, on_delete=models.PROTECT, related_name='observations')
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name='entered_observations')
    status = models.CharField(max_length=12, choices=STATUSES, default='provisional')
    reject_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name='reviewed_observations')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # The latest correction of the value by a person (0032). observation_stamp_correction sets who and when, and an
    # import never changes a corrected reading. Earlier values and reasons are in the audit log.
    correction_reason = models.TextField(blank=True, default='', db_default='')
    corrected_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name='corrected_observations')
    corrected_at = models.DateTimeField(null=True, blank=True)
    qualifiers = models.ManyToManyField('Qualifier', through='ObservationQualifier', related_name='observations')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['data_source', 'source_record_id'], name='observation_source_record_uniq'),
            models.CheckConstraint(
                condition=Q(status__in=['provisional', 'validated', 'rejected']), name='observation_status_valid',
            ),
            models.CheckConstraint(
                condition=~Q(status='rejected') | ~Q(reject_reason=''), name='observation_reject_needs_reason',
            ),
            models.CheckConstraint(
                condition=Q(import_run__isnull=False) | Q(entered_by__isnull=False), name='observation_has_provenance',
            ),
            models.CheckConstraint(
                condition=(Q(correction_reason='', corrected_by__isnull=True, corrected_at__isnull=True)
                           | (~Q(correction_reason='') & Q(corrected_by__isnull=False, corrected_at__isnull=False))),
                name='observation_correction_complete',
            ),
        ]
        indexes = [
            models.Index(fields=['site', 'parameter', 'observed_at'], name='observation_spt_idx'),
            models.Index(fields=['site'], name='observation_provisional_idx', condition=Q(status='provisional')),
        ]

    def __str__(self):
        return f'{self.site} {self.parameter} {self.observed_at:%Y-%m-%d}'


class ObservationQualifier(models.Model):
    observation = models.ForeignKey(Observation, on_delete=models.CASCADE)
    qualifier = models.ForeignKey(Qualifier, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['observation', 'qualifier'], name='observation_qualifier_uniq'),
        ]


# --- People and their data --------------------------------------------------

class Account(models.Model):
    """What the account screens need beyond auth_user (G-03, G-08; A-2): one full name, an organization, and when the
    email was verified (A-1: the account stays inactive until then). auth_user's first_name/last_name stay blank.

    Outside row-level security, like auth_user: registration and the verification link run signed out, before the
    database knows who is asking (docs/security.md). Audited (migration 0026), like auth_user."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='account')
    full_name = models.CharField(max_length=150)
    organization = models.CharField(max_length=200, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    # django-otp's tables hold secrets and are not audited; this table is, so a reset still shows who and when (0031).
    two_step_reset_at = models.DateTimeField(null=True, blank=True,
                                             help_text='When two-step sign-in was last reset (staff site or reset_2fa).')

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(full_name=''), name='account_full_name_present')]


class AccountToken(models.Model):
    """A one-time link sent by email: verify a new account (G-04, G-05) or confirm a new address (A-7).

    Only the SHA-256 of the token is stored; the link carries the token itself. One row per user and purpose: sending
    a new link overwrites the row, so older links stop working, and sent_at restarts the 60-second resend cooldown and
    the 24-hour expiry. Not audited: a short-lived secret, like django_session (migration 0026)."""
    VERIFY = 'verify'
    EMAIL_CHANGE = 'email_change'
    PURPOSES = [(VERIFY, 'Verify a new account'), (EMAIL_CHANGE, 'Confirm a new email address')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='account_tokens')
    purpose = models.CharField(max_length=20, choices=PURPOSES)
    token_hash = models.CharField(max_length=64, unique=True)
    new_email = models.EmailField(blank=True)  # the address being confirmed (email_change only)
    sent_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'purpose'], name='accounttoken_one_per_purpose'),
            models.CheckConstraint(condition=Q(purpose__in=['verify', 'email_change']), name='accounttoken_purpose_valid'),
            models.CheckConstraint(
                condition=Q(purpose='verify', new_email='') | (Q(purpose='email_change') & ~Q(new_email='')),
                name='accounttoken_new_email_only_for_email_change'),
            models.CheckConstraint(condition=Q(token_hash__regex=r'^[0-9a-f]{64}$'), name='accounttoken_hash_is_sha256_hex'),
        ]


class StewardAssignment(models.Model):
    """A county assignment covers its towns (resolved by app_localities())."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='steward_assignments')
    locality = models.ForeignKey(Locality, on_delete=models.PROTECT, related_name='steward_assignments')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'locality'], name='steward_assignment_uniq')]

    def __str__(self):
        return self.locality.name


class SavedComparison(models.Model):
    BASES = [('raw', 'Raw counts'), ('per_km2', 'Per km²')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_comparisons')
    name = models.CharField(max_length=120)
    measure = models.CharField(max_length=60, help_text='What is compared, e.g. oil_gas_wells or exceedances.')
    basis = models.CharField(max_length=7, choices=BASES, default='raw')
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    localities = models.ManyToManyField(Locality, through='SavedComparisonLocality', related_name='saved_comparisons')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'name'], name='saved_comparison_name_uniq'),
            models.CheckConstraint(condition=Q(basis__in=['raw', 'per_km2']), name='saved_comparison_basis_valid'),
            models.CheckConstraint(
                condition=Q(period_start__isnull=True) | Q(period_end__isnull=True) | Q(period_end__gte=F('period_start')),
                name='saved_comparison_period_ordered',
            ),
        ]

    def __str__(self):
        return self.name


class SavedComparisonLocality(models.Model):
    saved_comparison = models.ForeignKey(SavedComparison, on_delete=models.CASCADE)
    locality = models.ForeignKey(Locality, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['saved_comparison', 'locality'], name='saved_comparison_locality_uniq'),
        ]


class Watch(models.Model):
    """A followed town or site; exactly one of the two."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='watches')
    locality = models.ForeignKey(Locality, null=True, blank=True, on_delete=models.CASCADE, related_name='watches')
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.CASCADE, related_name='watches')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'watches'
        constraints = [
            models.CheckConstraint(
                condition=(Q(locality__isnull=False) & Q(site__isnull=True))
                | (Q(locality__isnull=True) & Q(site__isnull=False)),
                name='watch_exactly_one_target',
            ),
            models.UniqueConstraint(fields=['user', 'locality'], name='watch_user_locality_uniq'),
            models.UniqueConstraint(fields=['user', 'site'], name='watch_user_site_uniq'),
        ]


class Notification(models.Model):
    """Created by the notify_exceedance trigger when a validated reading at a watched place exceeds its standard."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    observation = models.ForeignKey(Observation, on_delete=models.CASCADE, related_name='notifications')
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'observation'], name='notification_user_observation_uniq')]
        indexes = [
            models.Index(fields=['user'], name='notification_unread_idx', condition=Q(read_at__isnull=True)),
        ]


# --- Logs -------------------------------------------------------------------

class ExportLog(models.Model):
    """One row per CSV export, written in the same transaction as the export."""
    TOOLS = [('exceedances', 'Exceedances'), ('proximity', 'Proximity'), ('trends', 'Trends'), ('compare', 'Compare towns')]
    ROLES = [('analyst', 'Analyst'), ('steward', 'Steward'), ('admin', 'Admin')]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='export_logs')
    role = models.CharField(max_length=10, choices=ROLES, help_text='Role at the time of export.')
    exported_at = models.DateTimeField(auto_now_add=True)
    tool = models.CharField(max_length=12, choices=TOOLS)
    filters = models.JSONField(help_text='Snapshot of the filters used.')
    row_count = models.PositiveIntegerField()
    file_sha256 = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(tool__in=['exceedances', 'proximity', 'trends', 'compare']), name='export_log_tool_valid'),
            models.CheckConstraint(condition=Q(role__in=['analyst', 'steward', 'admin']), name='export_log_role_valid'),
        ]
        indexes = [models.Index(fields=['-exported_at'], name='export_log_when_idx')]


class BackupLog(models.Model):
    KINDS = [('nightly', 'Nightly'), ('weekly', 'Weekly'), ('manual', 'Manual')]
    STATUSES = [('running', 'Running'), ('succeeded', 'Succeeded'), ('failed', 'Failed')]

    kind = models.CharField(max_length=7, choices=KINDS)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name='backups', help_text='Empty for scheduled backups.')
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default='running')
    file_name = models.CharField(max_length=255, blank=True)
    size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    error_message = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=['nightly', 'weekly', 'manual']), name='backup_log_kind_valid'),
            models.CheckConstraint(condition=Q(status__in=['running', 'succeeded', 'failed']), name='backup_log_status_valid'),
            models.CheckConstraint(
                condition=Q(status__in=['running', 'failed']) | ~Q(sha256=''),
                name='backup_log_success_has_checksum',
            ),
        ]
        indexes = [models.Index(fields=['-started_at'], name='backup_log_started_idx')]


class AuditLog(models.Model):
    """Append-only. Created by SQL (core/sql/0007_audit.sql); only the audit.log_change() trigger writes it."""
    occurred_at = models.DateTimeField()
    user_id = models.BigIntegerField(null=True)
    db_role = models.TextField()
    table_name = models.TextField()
    row_pk = models.TextField()
    action = models.TextField()
    old_row = models.JSONField(null=True)
    new_row = models.JSONField(null=True)

    class Meta:
        managed = False
        db_table = '"audit"."audit_log"'
        ordering = ['-occurred_at']
