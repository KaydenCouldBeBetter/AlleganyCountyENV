"""One rule for what each role may do to a model in the staff site (/staff/).

Django decides model permissions from the user's own permission rows. Here roles come from groups under
row-level security (D42), so permissions are not used at all: a model admin names the roles that may view, add,
change and delete, and the answer comes from `database_role(request)`, which is `app_role()`, the function every
policy in the database uses. The staff site and the data can then never disagree about who may do what, and a
role missing from a tuple is refused even if the database would have allowed it (the database is still the last word).
"""
from django.contrib import admin

from accounts.staff import database_role


class RoleModelAdmin(admin.ModelAdmin):
    """Name the roles (`'steward'`, `'admin'`) in each tuple. An empty tuple means nobody."""
    view_roles = ()
    add_roles = ()
    change_roles = ()
    delete_roles = ()

    def _role_in(self, request, roles):
        return request.user.is_active and database_role(request) in roles

    def has_view_permission(self, request, obj=None):
        return self._role_in(request, self.view_roles)

    # The index and the app list show a model only to those who may view it.
    has_module_permission = has_view_permission

    def has_add_permission(self, request):
        return self._role_in(request, self.add_roles)

    def has_change_permission(self, request, obj=None):
        return self._role_in(request, self.change_roles)

    def has_delete_permission(self, request, obj=None):
        return self._role_in(request, self.delete_roles)
