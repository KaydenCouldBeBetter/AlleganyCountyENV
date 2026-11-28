from django.db import connections

from .base import DB, SecurityTestCase
from .tables import PROTECTED, UNPROTECTED_ACCOUNT, UNPROTECTED_AXES, UNPROTECTED_DJANGO, UNPROTECTED_OTP


class GuardTests(SecurityTestCase):
    """Trap 5: if the test role could bypass RLS, every visibility test would pass vacuously."""

    def test_acting_role_is_really_envdb_web_without_bypass(self):
        cur = self.act_as('kayden')
        cur.execute("SELECT current_user, r.rolsuper, r.rolbypassrls FROM pg_roles r WHERE r.rolname = current_user")
        self.assertEqual(cur.fetchone(), ('envdb_web', False, False))

    def test_envdb_web_owns_no_protected_table(self):
        cur = self.act_as('kayden')
        cur.execute("SELECT relname FROM pg_class WHERE relname = ANY(%s) AND pg_get_userbyid(relowner) <> 'envdb_owner'", [PROTECTED])
        self.assertEqual(cur.fetchall(), [])

    def test_only_backup_bypasses_rls(self):
        cur = connections[DB].cursor()
        cur.execute("SELECT rolname FROM pg_roles WHERE rolbypassrls AND rolname LIKE 'envdb\\_%' ORDER BY 1")
        self.assertEqual([r[0] for r in cur.fetchall()], ['envdb_backup'])


class CatalogTests(SecurityTestCase):
    def test_every_protected_table_has_enabled_and_forced_rls(self):
        cur = connections[DB].cursor()
        cur.execute("SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = ANY(%s)", [PROTECTED])
        found = {r[0]: r[1:] for r in cur.fetchall()}
        self.assertEqual(sorted(found), sorted(PROTECTED))
        bad = {t: v for t, v in found.items() if v != (True, True)}
        self.assertEqual(bad, {}, 'tables missing ENABLE or FORCE ROW LEVEL SECURITY')

    def test_audit_log_has_forced_rls(self):
        cur = connections[DB].cursor()
        cur.execute("SELECT relrowsecurity, relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'audit' AND relname = 'audit_log'")
        self.assertEqual(cur.fetchone(), (True, True))

    def test_no_unlisted_core_table_lacks_rls(self):
        """A new core_* table must be added to PROTECTED (and get policies), not forgotten. The account tables are
        the one listed exception (UNPROTECTED_ACCOUNT)."""
        cur = connections[DB].cursor()
        cur.execute("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND relkind = 'r' AND relname LIKE 'core\\_%' AND NOT relforcerowsecurity "
                    "ORDER BY 1")
        self.assertEqual([r[0] for r in cur.fetchall()], sorted(UNPROTECTED_ACCOUNT))

    def test_django_infrastructure_tables_are_outside_rls(self):
        cur = connections[DB].cursor()
        cur.execute("SELECT relname FROM pg_class WHERE relname = ANY(%s) AND relrowsecurity",
                    [UNPROTECTED_DJANGO + UNPROTECTED_ACCOUNT + UNPROTECTED_AXES + UNPROTECTED_OTP])
        self.assertEqual(cur.fetchall(), [])

    def test_no_superuser_flag_possible(self):
        with self.assertDbError('23514', 'auth_user_no_superuser'):
            connections[DB].cursor().execute("UPDATE auth_user SET is_superuser = true WHERE id = %s", [self.kayden])

    def test_owner_sees_zero_observations(self):
        """D41: an app misconfigured to connect as the owner fails closed."""
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_observation', role='envdb_owner'), 0)

    def test_web_cannot_delete_observations_even_via_grant(self):
        self.assertFalse(self.scalar(None, "SELECT has_table_privilege('envdb_web','core_observation','DELETE')"))
        self.assertFalse(self.scalar(None, "SELECT has_table_privilege('envdb_import','core_observation','DELETE')"))

    def test_definer_functions_are_hardened(self):
        cur = connections[DB].cursor()
        cur.execute("""SELECT p.proname, pg_get_userbyid(p.proowner), p.proconfig::text,
                              has_function_privilege('public', p.oid, 'EXECUTE')
                       FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                       WHERE p.prosecdef AND n.nspname IN ('public','audit')""")
        rows = cur.fetchall()
        self.assertGreaterEqual(len(rows), 4)  # three helpers + log_change
        for name, owner, config, public_exec in rows:
            self.assertEqual(owner, 'envdb_definer', name)
            self.assertIn('search_path=pg_catalog', config or '', name)
            self.assertFalse(public_exec, f'{name} executable by PUBLIC')


class MigratorSeedingTests(SecurityTestCase):
    """Trap 2: policies follow current_user. Seeds must run as envdb_migrator (permissive policy), not envdb_owner."""

    def test_migrator_can_seed_reference_data(self):
        self.assertEqual(self.q(None, "INSERT INTO core_unit (name, symbol) VALUES ('seeded','sd')", role='envdb_migrator'), 1)

    def test_owner_cannot_seed_reference_data(self):
        with self.assertDbError('42501', 'row-level security'):
            self.q(None, "INSERT INTO core_unit (name, symbol) VALUES ('seeded','sd')", role='envdb_owner')
