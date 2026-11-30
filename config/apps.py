from django.contrib.admin.apps import AdminConfig


class StaffAdminConfig(AdminConfig):
    """django.contrib.admin with accounts.staff.StaffSite as admin.site, so every @admin.register in the project
    lands on the staff site (A-5)."""
    default_site = 'accounts.staff.StaffSite'
