from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hotel", "0060_cash_voucher_exchange_type")]
    operations = [
        migrations.AddField("room", "licensed", models.BooleanField(default=True, verbose_name="Ruhsatlı oda")),
        migrations.AddField("room", "online_channel_enabled", models.BooleanField(default=True, verbose_name="Online satışa açık")),
        migrations.AddField("room", "bed_configuration", models.CharField(blank=True, max_length=160, verbose_name="Yatak düzeni")),
        migrations.AddField("room", "balcony", models.BooleanField(default=False, verbose_name="Balkon")),
        migrations.AddField("room", "terrace", models.BooleanField(default=False, verbose_name="Teras")),
        migrations.AddField("room", "smoking_area", models.BooleanField(default=False, verbose_name="Sigara alanı")),
        migrations.AddField("room", "extra_bed_allowed", models.BooleanField(default=False, verbose_name="İlave yatak")),
        migrations.AddField("room", "max_occupancy", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="Azami kapasite")),
        migrations.AddField("room", "inventory_notes", models.TextField(blank=True, verbose_name="Envanter notları")),
    ]
