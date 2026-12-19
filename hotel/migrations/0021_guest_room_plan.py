from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0020_room_folio_identity"),
    ]

    operations = [
        migrations.AddField(
            model_name="guest",
            name="room_plan",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="guests",
                to="hotel.reservationroomplan",
            ),
        ),
    ]
