"""The one access rule for staff model admins (core/staff_access.py): each role against each permission.

The role is whatever app_role() says for the acting user, the same answer row-level security uses, so an inactive
Admin counts as Public and a Steward never passes an Admin-only check.
"""
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connections
from django.test import RequestFactory

from core.models import AuditLog
from core.staff_access import RoleModelAdmin

from .base import DB, SecurityTestCase


class Probe(RoleModelAdmin):
    view_roles = ('steward', 'admin')
    add_roles = ('admin',)
    change_roles = ('admin',)
    # delete_roles left empty: nobody


class StaffAccessTests(SecurityTestCase):
    def setUp(self):
        self._orig = connections['default']
        connections['default'] = connections[DB]
        self.probe = Probe(AuditLog, admin.AdminSite())

    def tearDown(self):
        connections['default'] = self._orig
        super().tearDown()

    def request(self, who):
        self.act_as(who)
        request = RequestFactory().get('/staff/')
        uid = self.users[who]
        request.user = get_user_model().objects.using(DB).get(pk=uid) if uid else AnonymousUser()
        return request

    def answers(self, who):
        r = self.request(who)
        p = self.probe
        return (p.has_view_permission(r), p.has_module_permission(r), p.has_add_permission(r),
                p.has_change_permission(r), p.has_delete_permission(r))

    def test_each_role(self):
        expected = {
            'public': (False, False, False, False, False),
            'jordan': (False, False, False, False, False),   # Analyst
            'sam': (True, True, False, False, False),         # Steward
            'kayden': (True, True, True, True, False),        # Admin
            'pat': (False, False, False, False, False),       # an Admin who is switched off is Public
        }
        for who, answer in expected.items():
            with self.subTest(who):
                self.assertEqual(self.answers(who), answer)

    def test_an_empty_tuple_is_nobody(self):
        r = self.request('kayden')
        self.assertFalse(self.probe.has_delete_permission(r))

    def test_audit_log_is_admin_only_and_read_only(self):
        audit = admin.site._registry[AuditLog]
        for who, view in [('public', False), ('jordan', False), ('sam', False), ('kayden', True), ('pat', False)]:
            with self.subTest(who):
                r = self.request(who)
                self.assertEqual(audit.has_view_permission(r), view)
                self.assertFalse(audit.has_add_permission(r))
                self.assertFalse(audit.has_change_permission(r))
                self.assertFalse(audit.has_delete_permission(r))
