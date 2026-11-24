from django.db import migrations, models


class Migration(migrations.Migration):
    # D72: Water Quality Portal station ids reach 71 characters (Chesapeake Monitoring Cooperative), past the old 60.
    # Widening a varchar is a catalog change in PostgreSQL: no table rewrite, and the site_source_id_uniq index stays.
    # The reverse fails while any id is longer than 60, which is intended: it would otherwise cut ids short.
    dependencies = [('core', '0020_seed_wqp_reference')]

    operations = [
        migrations.AlterField(
            model_name='site',
            name='source_site_id',
            field=models.CharField(help_text='Unique within the data source.', max_length=120),
        ),
    ]
