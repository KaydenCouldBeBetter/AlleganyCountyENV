from django.db import connections
from django.test import TestCase

from core.models import DataSource, Parameter, Unit
from tests.security.base import SecurityTestCase


class SeedRowsTests(TestCase):
    databases = {'migrator'}

    @classmethod
    def setUpTestData(cls):
        connections['migrator'].cursor().execute('SET LOCAL ROLE NONE')

    def test_sources_carry_terms_and_attribution(self):
        for name in ('Census TIGER/Line 2025', 'USGS Water Data APIs'):
            src = DataSource.objects.using('migrator').get(name=name)
            self.assertTrue(src.attribution, name)
            self.assertTrue(src.terms, name)
            self.assertTrue(src.terms_url.startswith('https://'), name)

    def test_streamflow_parameter_uses_cubic_feet_per_second(self):
        p = Parameter.objects.using('migrator').select_related('canonical_unit').get(code='streamflow')
        self.assertEqual(p.canonical_unit.symbol, 'ft³/s')
        self.assertEqual((p.plausible_min, p.plausible_max), (0, 100000))

    def test_units_are_not_duplicated(self):
        self.assertEqual(Unit.objects.using('migrator').filter(symbol='ft³/s').count(), 1)


class SeedVisibleToPublicTests(SecurityTestCase):
    """Attribution is shown on public pages, so the Public role must be able to read it."""

    def test_public_reads_seeded_sources_and_parameter(self):
        names = {r[0] for r in self.q('public', "SELECT name FROM core_datasource")}
        self.assertLessEqual({'Census TIGER/Line 2025', 'USGS Water Data APIs'}, names)
        self.assertEqual(self.scalar('public', "SELECT count(*) FROM core_parameter WHERE code = 'streamflow'"), 1)
