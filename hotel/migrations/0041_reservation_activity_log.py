# Generated for the OTELSYS append-only activity log.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0040_financial_amount_precision"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ReservationActivityLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reservation_number", models.CharField(blank=True, db_index=True, max_length=30)),
                ("room_number", models.CharField(blank=True, db_index=True, max_length=10)),
                ("activity_code", models.CharField(db_index=True, max_length=60)),
                ("description", models.TextField(blank=True)),
                ("old_value", models.TextField(blank=True)),
                ("new_value", models.TextField(blank=True)),
                ("reason", models.TextField(blank=True)),
                ("username", models.CharField(blank=True, db_index=True, max_length=150)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("reservation", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="activity_logs", to="hotel.reservation")),
                ("room", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="activity_logs", to="hotel.room")),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reservation_activity_logs", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "rezervasyon işlem kaydı",
                "verbose_name_plural": "rezervasyon işlem kayıtları",
                "ordering": ["-created_at", "-pk"],
                "indexes": [
                    models.Index(fields=["reservation_number", "created_at"], name="activity_res_date_idx"),
                    models.Index(fields=["room_number", "created_at"], name="activity_room_date_idx"),
                    models.Index(fields=["activity_code", "created_at"], name="activity_code_date_idx"),
                ],
            },
        ),
    ]
