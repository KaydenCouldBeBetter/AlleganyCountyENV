import django.contrib.postgres.constraints
import django.contrib.postgres.fields
import django.contrib.postgres.fields.ranges
import django.db.models.expressions
import django.db.models.functions.comparison
from django.contrib.postgres.operations import BtreeGistExtension
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0002_composite_fks_geography_index')]

    operations = [
        # No-op when the bootstrap (db/bootstrap/extensions.sql) already created it.
        BtreeGistExtension(),
        migrations.RemoveConstraint(model_name='standard', name='standard_no_overlap'),
        migrations.AddConstraint(
            model_name='standard',
            constraint=django.contrib.postgres.constraints.ExclusionConstraint(
                name='standard_no_overlap',
                expressions=[
                    ('parameter', '='),
                    (django.db.models.functions.comparison.Coalesce(
                        'water_class', django.db.models.expressions.Value(-1), output_field=models.IntegerField()), '='),
                    ('comparator', '='),
                    ('averaging_period', '='),
                    (django.db.models.expressions.Func(
                        models.F('effective_from'), models.F('effective_to'), django.db.models.expressions.Value('[]'),
                        function='daterange',
                        output_field=django.contrib.postgres.fields.ranges.DateRangeField()), '&&'),
                ],
            ),
        ),
    ]
