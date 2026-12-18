from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hotel", "0021_room_block")]

    operations = [
        migrations.AlterField(
            model_name="room",
            name="housekeeping_status",
            field=models.CharField(
                choices=[("clean", "Temiz"), ("dirty", "Kirli"), ("dnd", "DND"), ("ooo", "Out Of Order")],
                default="dirty",
                max_length=10,
                verbose_name="Temizlik durumu",
            ),
        ),
    ]
