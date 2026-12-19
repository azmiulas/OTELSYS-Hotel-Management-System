from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0021_guest_room_plan"),
        ("hotel", "0021_random_master_folio_numbers"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservationroomplan",
            name="checkin_cancelled",
            field=models.BooleanField(default=False),
        ),
    ]
