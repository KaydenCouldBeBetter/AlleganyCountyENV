from datetime import date

from django.db import IntegrityError, connections, transaction
from django.test import TestCase

from core.models import Parameter, Standard, Unit, WaterClass


class StandardOverlapTests(TestCase):
    databases = {'migrator'}

    @classmethod
    def setUpTestData(cls):
        # The migrator connection starts as envdb_owner, which RLS gives no policy (D41).
        # Dropping to the login role envdb_migrator is what the permissive migrator policy covers.
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')
        unit = Unit.objects.using('migrator').create(name='pH units', symbol='pH')
        cls.ph = Parameter.objects.using('migrator').create(
            code='PH', name='pH', canonical_unit=unit, plausible_min=0, plausible_max=14)
        # Not 'C': the real class codes are seeded by migration 0022.
        cls.class_c = WaterClass.objects.using('migrator').create(code='test-C', description='Class C')

    def standard(self, **kw):
        defaults = dict(parameter=self.ph, water_class=None, comparator='max', limit_value=8.5,
                        compare_statistic='value', averaging_period='single_sample',
                        citation='test', effective_from=date(2016, 1, 1), effective_to=None)
        return Standard(**{**defaults, **kw})

    def save(self, std):
        std.save(using='migrator')

    def test_overlapping_all_class_standards_are_refused(self):
        self.save(self.standard())
        with self.assertRaises(IntegrityError), transaction.atomic(using='migrator'):
            self.save(self.standard(limit_value=9, effective_from=date(2020, 1, 1)))

    def test_same_class_overlap_is_refused(self):
        self.save(self.standard(water_class=self.class_c))
        with self.assertRaises(IntegrityError), transaction.atomic(using='migrator'):
            self.save(self.standard(water_class=self.class_c, effective_from=date(2020, 1, 1)))

    def test_all_class_and_specific_class_coexist(self):
        self.save(self.standard())
        self.save(self.standard(water_class=self.class_c))

    def test_non_overlapping_dates_coexist(self):
        self.save(self.standard(effective_to=date(2019, 12, 31)))
        self.save(self.standard(effective_from=date(2020, 1, 1)))

    def test_ph_min_and_max_rows_coexist(self):
        self.save(self.standard(comparator='min', limit_value=6.5))
        self.save(self.standard(comparator='max', limit_value=8.5))
