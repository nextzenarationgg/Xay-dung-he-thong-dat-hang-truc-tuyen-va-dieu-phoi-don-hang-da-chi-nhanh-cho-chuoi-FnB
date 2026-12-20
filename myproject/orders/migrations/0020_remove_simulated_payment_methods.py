from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("orders", "0019_deactivate_untouched_seed_products")]

    operations = [
        migrations.AlterField(
            model_name="order",
            name="payment_method",
            field=models.CharField(
                choices=[
                    ("cod", "Tiền mặt khi nhận hàng"),
                    ("qr", "Chuyển khoản QR"),
                ],
                max_length=10,
            ),
        ),
    ]
