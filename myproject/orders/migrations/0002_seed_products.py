from django.db import migrations


def skip_sample_catalog(apps, schema_editor):
    """Keep new databases empty until products are added through the admin."""
    return None


class Migration(migrations.Migration):
    dependencies = [("orders", "0001_initial")]

    operations = [migrations.RunPython(skip_sample_catalog, migrations.RunPython.noop)]
