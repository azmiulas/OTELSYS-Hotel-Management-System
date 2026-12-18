from django.db import migrations, models


def populate_room_blocks(apps, schema_editor):
    Room = apps.get_model("hotel", "Room")
    alias = schema_editor.connection.alias
    for room in Room.objects.using(alias).all().iterator():
        suffix = room.number[-1].upper() if room.number and room.number[-1].isalpha() else ""
        room.block = suffix or "A"
        room.save(update_fields=["block"])


class Migration(migrations.Migration):
    dependencies = [("hotel", "0020_room_folio_identity")]

    operations = [
        migrations.AddField(
            model_name="room",
            name="block",
            field=models.CharField(blank=True, default="", max_length=10, verbose_name="Oda blok"),
        ),
        migrations.RunPython(populate_room_blocks, migrations.RunPython.noop),
    ]
