# Generated for OTA guest-note synchronization.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0038_room_guest_drafts"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservation",
            name="ota_guest_note",
            field=models.TextField(blank=True, verbose_name="OTA Misafir Notu"),
        ),
    ]
