import django.db.models.deletion
from django.db import migrations, models


def remove_legacy_unassigned_locks(apps, schema_editor):
    RoomDateLock = apps.get_model("hotel", "RoomDateLock")
    RoomDateLock.objects.using(schema_editor.connection.alias).all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0022_room_date_lock"),
    ]

    operations = [
        migrations.AddField(
            model_name="roomdatelock",
            name="reservation",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="room_date_locks",
                to="hotel.reservation",
            ),
        ),
        migrations.RunPython(remove_legacy_unassigned_locks, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="roomdatelock",
            name="reservation",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="room_date_locks",
                to="hotel.reservation",
            ),
        ),
    ]
