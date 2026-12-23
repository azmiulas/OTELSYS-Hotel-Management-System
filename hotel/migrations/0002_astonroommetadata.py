from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="AstonRoomMetadata",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("licensed", models.BooleanField(default=True)),
                ("online_channel_enabled", models.BooleanField(default=True)),
                ("bed_configuration", models.CharField(blank=True, max_length=120)),
                ("balcony", models.BooleanField(default=False)),
                ("terrace", models.BooleanField(default=False)),
                ("smoking_area", models.BooleanField(default=False)),
                ("extra_bed_allowed", models.BooleanField(default=False)),
                ("max_occupancy", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("notes", models.TextField(blank=True)),
                ("room", models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="aston_inventory",
                    to="hotel.room",
                )),
            ],
            options={
                "verbose_name": "Aston oda envanteri",
                "verbose_name_plural": "Aston oda envanteri",
            },
        ),
    ]
