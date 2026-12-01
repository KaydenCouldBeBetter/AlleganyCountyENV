"""Shared harness for the security tests.

Fixtures are inserted as the Postgres superuser (triggers still fire), then every
check runs after SET LOCAL ROLE envdb_web with app.user_id set exactly the way the
middleware sets it. Everything happens inside TestCase's transaction and rolls back.
"""
from contextlib import contextmanager

from django.db import DatabaseError, connections, transaction
from django.test import TestCase

DB = 'superuser'


def square(x0, y0, x1, y1):
    return f'ST_Multi(ST_GeomFromText(\'POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))\',4326))'


class SecurityTestCase(TestCase):
    databases = {DB}

    # --- fixtures -----------------------------------------------------------
    @classmethod
    def setUpTestData(cls):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')

        def one(sql, params=None):
            cur.execute(sql, params or [])
            return cur.fetchone()[0]

        # A made-up county (FIPS 99001; state 99 does not exist) with three adjacent test towns. It sits far
        # from Allegany so these tests keep working after the real TIGER towns are loaded into the same database.
        cls.county = one(f"INSERT INTO core_locality (name, level, fips, boundary) VALUES ('Test County','county','99001',{square(-108.0, 42.0, -107.7, 42.5)}) RETURNING id")
        towns = {}
        for name, fips, x0, x1 in [('Alfred', '9900101000', -108.0, -107.9), ('Almond', '9900102000', -107.9, -107.8),
                                    ('Wellsville', '9900103000', -107.8, -107.7)]:
            towns[name] = one("INSERT INTO core_locality (name, level, fips, parent_id, boundary) "
                              f"VALUES (%s,'town',%s,%s,{square(x0, 42.0, x1, 42.5)}) RETURNING id", [name, fips, cls.county])
        cls.alfred, cls.almond, cls.wellsville = towns['Alfred'], towns['Almond'], towns['Wellsville']

        for g in ('Analyst', 'Steward', 'Admin'):
            cur.execute('INSERT INTO auth_group (name) VALUES (%s) ON CONFLICT (name) DO NOTHING', [g])
        cls.groups = {}
        cur.execute('SELECT name, id FROM auth_group')
        cls.groups = dict(cur.fetchall())

        def user(name, group=None, active=True):
            uid = one("INSERT INTO auth_user (password, is_superuser, username, first_name, last_name, email, is_staff, is_active, date_joined) "
                      "VALUES ('!', false, %s, '', '', %s, false, %s, now()) RETURNING id", [name, f'{name}@example.org', active])
            if group:
                cur.execute('INSERT INTO auth_user_groups (user_id, group_id) VALUES (%s,%s)', [uid, cls.groups[group]])
            return uid

        # Kayden first so he is the active Admin when Pat (inactive Admin-group member) is added.
        cls.kayden = user('kayden', 'Admin')
        cls.pat = user('pat', 'Admin', active=False)
        cls.jordan = user('jordan', 'Analyst')
        cls.sam = user('sam', 'Steward')
        cls.casey = user('casey', 'Steward')
        for uid, loc in [(cls.sam, cls.alfred), (cls.casey, cls.county)]:
            cur.execute('INSERT INTO core_stewardassignment (user_id, locality_id, created_at) VALUES (%s,%s,now())', [uid, loc])

        cls.source = one("INSERT INTO core_datasource (name, attribution, home_url, terms, terms_url) VALUES ('Test source','Test','','','') RETURNING id")
        # mg/L is seeded by migration 0020; reuse it (the no-op update makes RETURNING give the existing row).
        unit = one("INSERT INTO core_unit (name, symbol) VALUES ('milligrams per liter','mg/L') "
                   "ON CONFLICT (symbol) DO UPDATE SET symbol = EXCLUDED.symbol RETURNING id")
        cls.param = one("INSERT INTO core_parameter (code,name,canonical_unit_id,plausible_min,plausible_max) VALUES ('DO','Dissolved oxygen',%s,0,25) RETURNING id", [unit])
        cls.alfred_site = cls.insert_site(cur, 'Alfred gage', 'A1', -107.95, 42.25)
        cls.almond_site = cls.insert_site(cur, 'Almond gage', 'B1', -107.85, 42.25)

        cls.obs = {}
        for town, site in [('alfred', cls.alfred_site), ('almond', cls.almond_site)]:
            for code, status in [('V', 'validated'), ('P', 'provisional'), ('R', 'rejected')]:
                cls.obs[f'{town}_{code}'] = one(
                    "INSERT INTO core_observation (site_id, parameter_id, observed_at, value, data_source_id, entered_by_id, status, reject_reason) "
                    "VALUES (%s,%s,now(),5,%s,%s,%s,%s) RETURNING id",
                    [site, cls.param, cls.source, cls.kayden, status, 'bad sensor' if status == 'rejected' else ''])
        cls.users = {'public': None, 'pat': cls.pat, 'jordan': cls.jordan, 'sam': cls.sam, 'casey': cls.casey, 'kayden': cls.kayden}

    @classmethod
    def insert_site(cls, cur, name, source_id, lon, lat):
        # locality_id is left out on purpose: the site_set_locality trigger must fill it.
        cur.execute("INSERT INTO core_site (name, site_type_id, data_source_id, source_site_id, water_class_citation, location) "
                    "VALUES (%s,'stream_gage',%s,%s,'',ST_SetSRID(ST_MakePoint(%s,%s),4326)) RETURNING id",
                    [name, cls.source, source_id, lon, lat])
        return cur.fetchone()[0]

    # --- acting as a user ---------------------------------------------------
    def act_as(self, who=None, role='envdb_web'):
        """Switch the connection to `role` and set app.user_id like the middleware. Returns a cursor."""
        uid = self.users[who] if isinstance(who, str) else who
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(f'SET LOCAL ROLE {role}')
        cur.execute("SELECT set_config('app.user_id', %s, true)", [str(uid) if uid else ''])
        return cur

    def q(self, who, sql, params=None, role='envdb_web'):
        cur = self.act_as(who, role)
        cur.execute(sql, params or [])
        return cur.fetchall() if cur.description else cur.rowcount

    def scalar(self, who, sql, params=None, role='envdb_web'):
        return self.q(who, sql, params, role)[0][0]

    @contextmanager
    def logged_in_as_migrator(self):
        """The connection as settings.DATABASES['migrator'] opens it: logged in as envdb_migrator, acting as
        envdb_owner. A command's SET LOCAL ROLE NONE then gives envdb_migrator, as it does for real; after only
        SET ROLE it would give the superuser, and a missing grant or policy would go unnoticed."""
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute("SELECT set_config('app.user_id', '', true)")
        cur.execute('SET LOCAL SESSION AUTHORIZATION envdb_migrator')
        cur.execute('SET LOCAL ROLE envdb_owner')
        try:
            yield
        finally:
            cur.execute('RESET SESSION AUTHORIZATION')

    @contextmanager
    def assertDbError(self, sqlstate, fragment=None):
        """The block must fail with exactly this SQLSTATE (and message fragment), not just any error."""
        with self.assertRaises(DatabaseError) as cm:
            with transaction.atomic(using=DB):
                yield
        cause = cm.exception.__cause__
        self.assertEqual(getattr(cause, 'sqlstate', None), sqlstate, f'wrong SQLSTATE; got: {cause}')
        if fragment:
            self.assertIn(fragment, str(cause))

    def tearDown(self):
        connections[DB].cursor().execute('RESET ROLE')


def pass_second_step(client, user):
    """For tests that sign a fixture in with force_login: an Admin also needs the second step (accounts.twostep), or
    AdminSecondStepMiddleware signs the session out. Give the Admin a confirmed authenticator and record in the
    session that it passed, as a real sign-in does. Does nothing for other roles. Run as the fixture writer (the
    superuser connection, before SET LOCAL ROLE)."""
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from accounts.twostep import PASSED
    if not user.groups.filter(name='Admin').exists():
        return
    device = (TOTPDevice.objects.filter(user=user, confirmed=True).first()
              or TOTPDevice.objects.create(user=user, name='Test authenticator', confirmed=True))
    session = client.session
    session[PASSED] = device.persistent_id
    session.save()
