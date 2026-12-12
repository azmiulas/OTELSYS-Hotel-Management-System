from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0015_reservation_booking_status_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservation",
            name="staff_note",
            field=models.TextField(blank=True, verbose_name="Personel notu"),
        ),
        migrations.AddField(
            model_name="reservation",
            name="ota_guest_note",
            field=models.TextField(blank=True, verbose_name="OTA misafir notu"),
        ),
    ]
