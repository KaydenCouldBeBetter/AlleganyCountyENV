from django.db import migrations

# The three pressure codes are the ones the detail tables are pinned to
# (well_detail, spill_detail, remediation_detail CHECK constraints).
SITE_TYPES = [
    ('oil_gas_well', 'Oil, gas or other regulated well', 'pressure'),
    ('spill', 'Spill incident', 'pressure'),
    ('remediation_site', 'Environmental remediation site', 'pressure'),
    ('stream_gage', 'Stream gage', 'monitoring'),
    ('water_quality_site', 'Water-quality site', 'monitoring'),
    ('groundwater_well', 'Groundwater monitoring well', 'monitoring'),
]


def seed(apps, schema_editor):
    SiteType = apps.get_model('core', 'SiteType')
    SiteType.objects.using(schema_editor.connection.alias).bulk_create(
        [SiteType(code=c, name=n, kind=k) for c, n, k in SITE_TYPES]
    )


def unseed(apps, schema_editor):
    SiteType = apps.get_model('core', 'SiteType')
    SiteType.objects.using(schema_editor.connection.alias).filter(code__in=[c for c, _, _ in SITE_TYPES]).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0004_auth_user_hardening')]
    operations = [migrations.RunPython(seed, unseed)]
