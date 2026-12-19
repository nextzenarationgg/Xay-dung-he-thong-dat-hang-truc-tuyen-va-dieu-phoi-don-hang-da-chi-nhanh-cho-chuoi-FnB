from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0016_product_image_url"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="order",
            name="voucher_code",
        ),
        migrations.RemoveField(
            model_name="order",
            name="discount",
        ),
    ]
