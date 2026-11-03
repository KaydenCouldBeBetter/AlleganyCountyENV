"""Every table that must be under forced RLS. A table added later without RLS fails test_structure."""
PROTECTED = [
    'core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
    'core_sitetype', 'core_qualifier', 'core_site', 'core_welldetail', 'core_spilldetail', 'core_remediationdetail',
    'core_importrun', 'core_observation', 'core_observationqualifier', 'core_stewardassignment',
    'core_savedcomparison', 'core_savedcomparisonlocality', 'core_watch', 'core_notification',
    'core_exportlog', 'core_backuplog', 'auth_user_groups',
]
# Django infrastructure that must work before identity is known (trap 4): deliberately without RLS.
UNPROTECTED_DJANGO = ['django_session', 'django_content_type', 'auth_permission', 'auth_group', 'auth_user',
                      'django_admin_log', 'django_migrations']
REFERENCE = ['core_locality', 'core_datasource', 'core_unit', 'core_parameter', 'core_waterclass', 'core_standard',
             'core_sitetype', 'core_qualifier']
