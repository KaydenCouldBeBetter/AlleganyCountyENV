from django.db import migrations

# Things the ORM can't express (design.md part B): detail tables point at
# (site id, site type) so a detail row can only attach to a site of its type,
# and distance queries use a geography index alongside the geometry GiST index.
DETAIL_TABLES = ['core_welldetail', 'core_spilldetail', 'core_remediationdetail']

forward = [
    f"""ALTER TABLE {t} ADD CONSTRAINT {t}_site_type_fk
        FOREIGN KEY (site_id, site_type_code) REFERENCES core_site (id, site_type_id)"""
    for t in DETAIL_TABLES
] + ["CREATE INDEX site_location_geog_idx ON core_site USING gist ((location::geography))"]

reverse = ["DROP INDEX site_location_geog_idx"] + [
    f"ALTER TABLE {t} DROP CONSTRAINT {t}_site_type_fk" for t in DETAIL_TABLES
]


class Migration(migrations.Migration):
    dependencies = [('core', '0001_initial')]
    operations = [migrations.RunSQL(forward, reverse)]
