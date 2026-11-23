"""The analysis schema is built so the caller's row-level security always applies (design.md C, D51)."""
from django.db import connections

from tests.security.base import DB, SecurityTestCase


class AnalysisCatalogTests(SecurityTestCase):
    def objects(self, sql):
        cur = connections[DB].cursor()
        cur.execute('RESET ROLE')
        cur.execute(sql)
        return cur.fetchall()

    def views(self):
        return self.objects("SELECT c.oid, c.relname, c.relkind, c.reloptions, pg_get_userbyid(c.relowner) "
                            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname = 'analysis' AND c.relkind IN ('v', 'm', 'r')")

    def functions(self):
        return self.objects("SELECT p.oid, p.proname, p.prosecdef, pg_get_userbyid(p.proowner) "
                            "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'analysis'")

    def test_every_view_runs_as_the_caller(self):
        rows = self.views()
        self.assertGreaterEqual(len(rows), 10)
        # A materialized view cannot be security_invoker, and refreshes as its owner, who sees nothing (D41).
        self.assertEqual([r[1] for r in rows if r[2] != 'v'], [])
        self.assertEqual([r[1] for r in rows if 'security_invoker=true' not in (r[3] or [])], [])

    def test_no_function_runs_as_its_owner(self):
        rows = self.functions()
        self.assertGreaterEqual(len(rows), 8)
        self.assertEqual([r[1] for r in rows if r[2]], [])

    def test_owned_by_envdb_owner(self):
        self.assertEqual([r[1] for r in self.views() if r[4] != 'envdb_owner'], [])
        self.assertEqual([r[1] for r in self.functions() if r[3] != 'envdb_owner'], [])

    def test_web_and_readonly_may_use_everything_others_may_not(self):
        cur = connections[DB].cursor()
        for oid, name, *_ in self.views():
            cur.execute("SELECT has_table_privilege('envdb_web', %s, 'SELECT'), has_table_privilege('envdb_readonly', %s, 'SELECT'), "
                        "has_table_privilege('envdb_import', %s, 'SELECT')", [oid, oid, oid])
            self.assertEqual(cur.fetchone(), (True, True, False), name)
        for oid, name, *_ in self.functions():
            cur.execute("SELECT has_function_privilege('envdb_web', %s, 'EXECUTE'), "
                        "has_function_privilege('envdb_readonly', %s, 'EXECUTE'), has_function_privilege('public', %s, 'EXECUTE')",
                        [oid, oid, oid])
            self.assertEqual(cur.fetchone(), (True, True, False), name)
