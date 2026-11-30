"""One request-level proof that identity reaches the database (D37, trap 3)."""
from django.contrib.auth import get_user_model
from django.db import connections
from django.http import JsonResponse
from django.test import Client, RequestFactory, override_settings
from django.urls import path

from .base import DB, SecurityTestCase, pass_second_step


def observations_view(request):
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE status = 'rejected'), current_setting('app.user_id', true) FROM core_observation")
        total, rejected, uid = cur.fetchone()
    return JsonResponse({'total': total, 'rejected': rejected, 'uid': uid})


urlpatterns = [path('t/obs/', observations_view)]


@override_settings(ROOT_URLCONF='tests.security.test_middleware', ALLOWED_HOSTS=['testserver'])
class MiddlewareTests(SecurityTestCase):
    def setUp(self):
        # Make the test client's "default" connection the rolled-back superuser connection acting as envdb_web,
        # so uncommitted fixtures are visible and RLS applies exactly as in production.
        self._orig = connections['default']
        connections['default'] = connections[DB]
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')

    def tearDown(self):
        connections[DB].cursor().execute('RESET ROLE')
        connections['default'] = self._orig

    def get(self, who=None):
        c = Client()
        if who:
            connections[DB].cursor().execute('RESET ROLE')  # the fixture writer gives an Admin their second step
            user = get_user_model().objects.using(DB).get(pk=self.users[who])
            c.force_login(user)
            pass_second_step(c, user)
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        return c.get('/t/obs/').json()

    def test_steward_sees_rejected_rows_in_their_town_and_anonymous_does_not(self):
        sam = self.get('sam')
        self.assertEqual((sam['total'], sam['rejected']), (5, 1))
        anon = self.get()
        self.assertEqual((anon['total'], anon['rejected']), (2, 0))
        self.assertEqual(anon['uid'], '')   # explicitly cleared, nothing leaks from the previous request

    def test_admin_sees_everything(self):
        self.assertEqual(self.get('kayden')['total'], 6)

    def test_inactive_user_session_is_anonymous(self):
        c = Client()
        c.force_login(get_user_model().objects.using(DB).get(pk=self.jordan))
        connections[DB].cursor().execute("UPDATE auth_user SET is_active = false WHERE id = %s", [self.jordan])
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        self.assertEqual(c.get('/t/obs/').json()['total'], 2)

    def test_password_sign_in_and_session_work_under_envdb_web(self):
        """Trap 4: sign-in and session loading read Django's own tables before identity is known."""
        from django.contrib.auth.hashers import make_password
        connections[DB].cursor().execute('RESET ROLE')
        connections[DB].cursor().execute("UPDATE auth_user SET password = %s WHERE id = %s",
                                         [make_password('correct horse battery'), self.jordan])
        connections[DB].cursor().execute('SET LOCAL ROLE envdb_web')
        # django-axes (step 5) counts attempts per request, so authenticate() needs one; Client.login() passes it on.
        request = RequestFactory().post('/accounts/login/')
        c = Client()
        self.assertTrue(c.login(request=request, username='jordan', password='correct horse battery'))
        self.assertEqual(c.get('/t/obs/').json()['total'], 4)  # Analyst: validated + provisional
        self.assertFalse(Client().login(request=request, username='jordan', password='wrong'))
