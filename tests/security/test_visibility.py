from .base import SecurityTestCase

COLUMNS = ['alfred_V', 'alfred_P', 'alfred_R', 'almond_V', 'almond_P', 'almond_R']
# The permission matrix (requirements.md section 6, rows 1, 3, 4). 1 = visible.
EXPECTED = {
    'public': [1, 0, 0, 1, 0, 0],
    'pat':    [1, 0, 0, 1, 0, 0],  # Admin group but inactive -> Public
    'jordan': [1, 1, 0, 1, 1, 0],
    'sam':    [1, 1, 1, 1, 1, 0],  # Steward of Alfred: rejected only in Alfred
    'casey':  [1, 1, 1, 1, 1, 1],  # county assignment covers Alfred and Almond
    'kayden': [1, 1, 1, 1, 1, 1],
}
TOTALS = {'public': 2, 'pat': 2, 'jordan': 4, 'sam': 5, 'casey': 6, 'kayden': 6}


class ObservationReadTests(SecurityTestCase):
    def visible(self, who):
        ids = {r[0] for r in self.q(who, 'SELECT id FROM core_observation')}
        return [int(self.obs[c] in ids) for c in COLUMNS]

    def test_matrix(self):
        for who, expected in EXPECTED.items():
            with self.subTest(user=who):
                self.assertEqual(self.visible(who), expected)
                self.assertEqual(sum(expected), TOTALS[who])

    def test_unknown_user_id_is_public(self):
        self.assertEqual(self.scalar(999999, 'SELECT count(*) FROM core_observation'), 2)

    def test_garbage_identity_is_public(self):
        cur = self.act_as(None)
        cur.execute("SELECT set_config('app.user_id', 'not-a-number', true)")
        cur.execute('SELECT count(*) FROM core_observation')
        self.assertEqual(cur.fetchone()[0], 2)

    def test_unset_identity_is_public(self):
        cur = self.act_as(None)
        cur.execute("RESET app.user_id")
        cur.execute('SELECT count(*) FROM core_observation')
        self.assertEqual(cur.fetchone()[0], 2)

    def test_site_and_reference_data_readable_by_everyone(self):
        for who in EXPECTED:
            with self.subTest(user=who):
                self.assertEqual(self.scalar(who, 'SELECT count(*) FROM core_site'), 2)
                # Only the fixture's own localities (FIPS 99001...); real towns may be loaded in this database.
                self.assertEqual(self.scalar(who, 'SELECT count(*) FROM core_locality WHERE fips LIKE %s', ['99001%']), 4)
                self.assertGreaterEqual(self.scalar(who, 'SELECT count(*) FROM core_sitetype'), 6)


class HelperFunctionTests(SecurityTestCase):
    def test_roles(self):
        expected = {'public': 'public', 'pat': 'public', 'jordan': 'analyst', 'sam': 'steward',
                    'casey': 'steward', 'kayden': 'admin'}
        for who, role in expected.items():
            with self.subTest(user=who):
                self.assertEqual(self.scalar(who, 'SELECT app_role()'), role)

    def test_user_id_null_for_inactive_and_unknown(self):
        self.assertIsNone(self.scalar('pat', 'SELECT app_user_id()'))
        self.assertIsNone(self.scalar(999999, 'SELECT app_user_id()'))
        self.assertEqual(self.scalar('sam', 'SELECT app_user_id()'), self.sam)

    def test_localities(self):
        self.assertEqual(sorted(self.scalar('sam', 'SELECT app_localities()')), [self.alfred])
        self.assertEqual(sorted(self.scalar('casey', 'SELECT app_localities()')),
                         sorted([self.county, self.alfred, self.almond, self.wellsville]))
        for who in ('public', 'jordan', 'kayden'):
            self.assertEqual(self.scalar(who, 'SELECT app_localities()'), [], who)

    def test_helpers_resolve_despite_rls_on_their_tables(self):
        """Trap 1: a helper that silently saw zero rows would make everyone Public."""
        self.assertEqual(self.scalar('kayden', 'SELECT app_role()'), 'admin')
        self.assertEqual(self.scalar('kayden', 'SELECT count(*) FROM core_stewardassignment'), 2)
