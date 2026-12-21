from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hotel", "0054_guest_personal_stay_dates")]

    operations = [
        migrations.AddField(
            model_name="guest",
            name="checked_out_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="Kişisel çıkış işlem zamanı"),
        ),
    ]
