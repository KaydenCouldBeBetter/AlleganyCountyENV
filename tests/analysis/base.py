"""Shared harness for the analysis-layer tests (core/sql/0011_analysis.sql, docs/analysis.md).

Builds on the security fixtures: the made-up county 99001 with towns Alfred, Almond and Wellsville
(each 0.1° of longitude wide), its users, and two stream gages (alfred_site, almond_site). Each scenario
adds its own parameters, so counts never mix with the security fixtures' DO readings or with another
scenario. Fixtures are inserted as the superuser; every check runs as envdb_web (or envdb_readonly)
under real row-level security.
"""
import math
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import connections

from tests.security.base import DB, SecurityTestCase

NY = ZoneInfo('America/New_York')


def local(y, m, d, hh=12, mm=0):
    """A wall-clock time in Allegany County (stored as UTC by the database)."""
    return datetime(y, m, d, hh, mm, tzinfo=NY)


def haversine_m(lon1, lat1, lon2, lat2):
    """Great-circle distance on a sphere, an independent check on PostGIS (US-09: within 1%)."""
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def percentile_cont(values, fraction):
    """PostgreSQL's percentile_cont: linear interpolation between the closest ranks."""
    v = sorted(values)
    pos = fraction * (len(v) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (pos - lo) * (v[hi] - v[lo])


class AnalysisTestCase(SecurityTestCase):

    # --- fixture builders (call from setUpTestData with the superuser cursor) -----------------
    @classmethod
    def cursor(cls):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        return cur

    @classmethod
    def one(cls, cur, sql, params=None):
        cur.execute(sql, params or [])
        return cur.fetchone()[0]

    @classmethod
    def make_parameter(cls, cur, code, plausible_min=-1000, plausible_max=100000):
        unit = cls.one(cur, "INSERT INTO core_unit (name, symbol) VALUES (%s, %s) RETURNING id", [f'{code} unit', f'u-{code}'])
        return cls.one(cur, "INSERT INTO core_parameter (code, name, canonical_unit_id, plausible_min, plausible_max) "
                            "VALUES (%s, %s, %s, %s, %s) RETURNING id", [code, code, unit, plausible_min, plausible_max])

    @classmethod
    def make_water_class(cls, cur, code):
        return cls.one(cur, "INSERT INTO core_waterclass (code, description, citation) VALUES (%s, %s, '') RETURNING id",
                       [code, f'Class {code}'])

    @classmethod
    def make_standard(cls, cur, parameter, comparator, limit, statistic='value', averaging='single_sample',
                      water_class=None, start='2000-01-01', end=None):
        return cls.one(cur, "INSERT INTO core_standard (parameter_id, water_class_id, comparator, limit_value, "
                            "compare_statistic, averaging_period, citation, effective_from, effective_to) "
                            "VALUES (%s, %s, %s, %s, %s, %s, '6 NYCRR Part 703 (test)', %s, %s) RETURNING id",
                       [parameter, water_class, comparator, limit, statistic, averaging, start, end])

    @classmethod
    def make_site(cls, cur, name, site_type, lon, lat, water_class=None):
        # locality_id is filled by the site_set_locality trigger.
        return cls.one(cur, "INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_id, "
                            "water_class_citation, location) VALUES (%s, %s, %s, %s, %s, %s, "
                            "ST_SetSRID(ST_MakePoint(%s, %s), 4326)) RETURNING id",
                       [name, site_type, cls.source, name, water_class, 'Part 941 (test)' if water_class else '', lon, lat])

    @classmethod
    def make_reading(cls, cur, site, parameter, when, value, status='validated'):
        return cls.one(cur, "INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                            "entered_by_id, status, reject_reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                       [site, parameter, when, value, cls.source, cls.kayden, status,
                        'bad sensor' if status == 'rejected' else ''])

    @classmethod
    def make_readings(cls, cur, site, parameter, times, values, status='validated'):
        """Many readings in one statement."""
        cur.execute("INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, "
                    "entered_by_id, status, reject_reason) "
                    "SELECT %s, %s, t, v, %s, %s, %s, '' FROM unnest(%s::timestamptz[], %s::numeric[]) AS x(t, v)",
                    [site, parameter, cls.source, cls.kayden, status, list(times), list(values)])

    # --- running checks -----------------------------------------------------------------------
    def rows(self, who, sql, params=None, provisional=False, role='envdb_web'):
        """Run as `who`, with the Analyst toggle on or off (set exactly the way the app sets it)."""
        cur = self.act_as(who, role)
        cur.execute("SELECT set_config('app.include_provisional', %s, true)", ['on' if provisional else ''])
        cur.execute(sql, params or [])
        return cur.fetchall()

    def value(self, who, sql, params=None, provisional=False, role='envdb_web'):
        return self.rows(who, sql, params, provisional, role)[0][0]
