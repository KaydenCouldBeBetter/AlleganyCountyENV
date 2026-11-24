from django.db import migrations

# The USGS source's wording, checked against USGS's own pages on Nov 24, 2026 (open item since session 5):
#  - Copyrights and Credits (terms_url): "USGS-authored or produced data and information are considered to be in the
#    U.S. Public Domain", with the suggested credit line "Credit: U.S. Geological Survey". The terms text of 0010
#    already says this, so it is kept.
#  - Provisional Data Statement (https://waterdata.usgs.gov/provisional-data-statement/): "This information is
#    preliminary or provisional and is subject to revision."
# The 0010 attribution named streamflow and NWIS only; the source now also gives groundwater levels and stream stage,
# through the Water Data APIs (import_usgs, session 5).
NAME = 'USGS Water Data APIs'
OLD = {
    'attribution': 'Streamflow data: U.S. Geological Survey, National Water Information System. '
                   'Provisional data are subject to revision.',
    'terms': 'USGS-authored data are in the public domain. Credit the U.S. Geological Survey as the source.',
}
NEW = {
    'attribution': 'Credit: U.S. Geological Survey. Streamflow, groundwater levels and stream stage from the USGS Water '
                   'Data APIs. Provisional data are preliminary and subject to revision.',
    'terms': 'USGS-authored data are in the public domain. Credit the U.S. Geological Survey as the source. '
             'Provisional data: https://waterdata.usgs.gov/provisional-data-statement/',
}


def update(apps, schema_editor, before, after):
    alias = schema_editor.connection.alias
    # Forced RLS: the connection runs as the owner, which has no policy (D41). SET LOCAL ends with this migration.
    schema_editor.connection.cursor().execute('SET LOCAL ROLE NONE')
    DataSource = apps.get_model('core', 'DataSource')
    for field in after:
        # Only text still exactly as seeded: an Admin's own edit is never overwritten (US-20).
        DataSource.objects.using(alias).filter(name=NAME, **{field: before[field]}).update(**{field: after[field]})


class Migration(migrations.Migration):
    dependencies = [('core', '0023_censored_comparisons')]
    operations = [migrations.RunPython(lambda apps, se: update(apps, se, OLD, NEW),
                                       lambda apps, se: update(apps, se, NEW, OLD))]
