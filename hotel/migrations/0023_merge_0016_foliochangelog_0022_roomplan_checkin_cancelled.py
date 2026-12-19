# Merge the parallel migration branches before applying room-plan cancellation fields.
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0016_foliochangelog"),
        ("hotel", "0022_roomplan_checkin_cancelled"),
    ]

    operations = []
