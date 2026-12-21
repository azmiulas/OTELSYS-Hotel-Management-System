from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0055_guest_checkout_timestamp"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservationguestdraft",
            name="check_in_date",
            field=models.DateField(blank=True, null=True, verbose_name="Kişisel Check-in tarihi"),
        ),
        migrations.AddField(
            model_name="reservationguestdraft",
            name="check_out_date",
            field=models.DateField(blank=True, null=True, verbose_name="Planlanan kişisel Check-out tarihi"),
        ),
    ]
