from django.db import migrations, models
from django.db.models import F


def initialize_channel_room_types(apps, schema_editor):
    Plan = apps.get_model("hotel", "ReservationRoomTypePlan")
    Plan.objects.using(schema_editor.connection.alias).update(
        channel_room_type=F("room_type"),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0032_enable_existing_room_type_daily_rates"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservationroomtypeplan",
            name="channel_room_type",
            field=models.CharField(blank=True, max_length=30, verbose_name="Kanal oda tipi"),
        ),
        migrations.RunPython(initialize_channel_room_types, migrations.RunPython.noop),
    ]
