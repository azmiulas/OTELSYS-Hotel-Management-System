from django.db import migrations, models
from django.utils.translation import gettext_lazy as _


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0059_restore_missing_rooms_204_205"),
    ]

    operations = [
        migrations.AddField(
            model_name="cashvoucher",
            name="operation_type",
            field=models.CharField(
                choices=[
                    ("cash", _("Kasa İşlemi")),
                    ("exchange_buy", _("Döviz Alış")),
                    ("exchange_sell", _("Döviz Satış")),
                ],
                default="cash",
                max_length=16,
                verbose_name="İşlem tipi",
            ),
        ),
    ]
