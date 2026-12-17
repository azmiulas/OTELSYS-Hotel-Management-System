# Generated for reservation-level master and room folios.
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0043_cashvoucher"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReservationFolio",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("room", "ODA"), ("master", "MASTER")], max_length=10)),
                ("is_open", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                ("reservation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="folios", to="hotel.reservation")),
                ("room_plan", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="folios", to="hotel.reservationroomplan")),
            ],
            options={"ordering": ["reservation_id", "kind", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="reservationfolio",
            constraint=models.UniqueConstraint(condition=models.Q(("kind", "master")), fields=("reservation",), name="one_master_folio_per_reservation"),
        ),
        migrations.AddConstraint(
            model_name="reservationfolio",
            constraint=models.UniqueConstraint(condition=models.Q(("kind", "room"), ("room_plan__isnull", False)), fields=("room_plan",), name="one_room_folio_per_room_plan"),
        ),
        migrations.AddConstraint(
            model_name="reservationfolio",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("kind", "room"), ("room_plan__isnull", False))
                    | models.Q(("kind", "master"), ("room_plan__isnull", True))
                ),
                name="reservation_folio_kind_room_plan",
            ),
        ),
    ]
