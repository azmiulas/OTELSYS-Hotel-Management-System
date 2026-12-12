from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0039_reservation_ota_guest_note"),
    ]

    operations = [
        migrations.AlterField(
            model_name="roompayment",
            name="amount",
            field=models.DecimalField(decimal_places=8, max_digits=20, verbose_name="Birim fiyat"),
        ),
        migrations.AlterField(
            model_name="manualposting",
            name="amount",
            field=models.DecimalField(decimal_places=8, max_digits=20, verbose_name="Birim fiyat"),
        ),
    ]
