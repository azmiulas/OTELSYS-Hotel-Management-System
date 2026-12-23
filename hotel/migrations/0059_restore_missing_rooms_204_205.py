from django.db import migrations


def restore_missing_rooms(apps, schema_editor):
    Room = apps.get_model("hotel", "Room")
    database = schema_editor.connection.alias
    if database != "default":
        return

    # Restore only missing catalog entries. Existing room records and their
    # housekeeping state, reservations, and other relations remain untouched.
    Room.objects.using(database).get_or_create(
        number="204",
        defaults={"room_type": "STD"},
    )
    Room.objects.using(database).get_or_create(
        number="205",
        defaults={"room_type": "TWN"},
    )


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0058_reservation_original_guest_count"),
    ]

    operations = [
        migrations.RunPython(restore_missing_rooms, migrations.RunPython.noop),
    ]
