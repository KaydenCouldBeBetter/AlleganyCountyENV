"""Every table that must be under forced RLS. A table added later without RLS fails test_structure."""
PROTECTED = [
    'core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
    'core_sitetype', 'core_qualifier', 'core_site', 'core_welldetail', 'core_spilldetail', 'core_remediationdetail',
    'core_importrun', 'core_importrequest', 'core_observation', 'core_observationqualifier', 'core_stewardassignment',
    'core_savedcomparison', 'core_savedcomparisonlocality', 'core_watch', 'core_notification',
    'core_exportlog', 'core_backuplog', 'auth_user_groups',
]
# Django infrastructure that must work before identity is known (trap 4): deliberately without RLS.
UNPROTECTED_DJANGO = ['django_session', 'django_content_type', 'auth_permission', 'auth_group', 'auth_user',
                      'django_admin_log', 'django_migrations',
                      'django_cache']   # production's shared cache (migration 0035); grants in test_shared_cache.py
# Account data used signed out (registration, the verification link), so deliberately without RLS like auth_user
# (migration 0026, A-2). The only core_* tables allowed without it; grants are tested in test_accounts.py.
UNPROTECTED_ACCOUNT = ['core_account', 'core_accounttoken']
# django-axes (migration 0027, NFR S4): failures are recorded during sign-in, before identity is known. Grants are
# tested in tests/accounts/test_lockout.py.
UNPROTECTED_AXES = ['axes_accessattempt', 'axes_accessattemptexpiration', 'axes_accesslog', 'axes_accessfailurelog']
# django-otp (migration 0028, A-4): both steps of an Admin's sign-in run before identity is known. Grants are tested in
# tests/accounts/test_two_step.py.
UNPROTECTED_OTP = ['otp_totp_totpdevice', 'otp_static_staticdevice', 'otp_static_statictoken']
REFERENCE = ['core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
             'core_sitetype', 'core_qualifier']
