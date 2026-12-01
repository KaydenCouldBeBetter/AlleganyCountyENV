"""One rule for what each role may do to a model in the staff site (/staff/).

Django decides model permissions from the user's own permission rows. Here roles come from groups under
row-level security (D42), so permissions are not used at all: a model admin names the roles that may view, add,
change and delete, and the answer comes from `database_role(request)`, which is `app_role()`, the function every
policy in the database uses. The staff site and the data can then never disagree about who may do what, and a
role missing from a tuple is refused even if the database would have allowed it (the database is still the last word).

When the database does refuse a save, the form comes back with what was typed and the reason in plain words
(core/refusals.py). Override `refusal_message` to say more about one model's refusals.
"""
from django.contrib import admin
from django.db import DatabaseError

from accounts.staff import database_role

from .refusals import refusal_message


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

    # --- when the database refuses a save ---------------------------------------------------------------
    def refusal_message(self, request, error):
        """Plain words for a refusal, or None to let the error through (a bug, not a rule)."""
        return refusal_message(error)

    def save_model(self, request, obj, form, change):
        # Row-level security hides a row from UPDATE without an error. Django would then try to INSERT it, which
        # fails for a misleading reason; force_update raises NotUpdated instead.
        obj.save(force_update=change)

    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except DatabaseError as error:
            refused = self.refusal_message(request, error)
            if request.method != 'POST' or not refused:
                raise
        # Django's admin saves in a savepoint, so nothing is left of the attempt. Show the same form again: get_form
        # adds the reason as an error, so this time nothing is saved.
        request.refused_save = refused
        return super().changeform_view(request, object_id, form_url, extra_context)

    def get_form(self, request, obj=None, change=False, **kwargs):
        form_class = super().get_form(request, obj, change=change, **kwargs)
        refused = getattr(request, 'refused_save', None)
        if not refused:
            return form_class

        class RefusedForm(form_class):
            def _post_clean(self):
                super()._post_clean()
                self.add_error(None, refused)

        return RefusedForm
