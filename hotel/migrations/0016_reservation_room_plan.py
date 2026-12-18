# Generated for independent room-level reservation lifecycle.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0015_reservation_booking_status_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ReservationRoomPlan",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("room_type", models.CharField(max_length=30, verbose_name="Oda tipi")),
                ("room_order", models.PositiveSmallIntegerField(default=1)),
                ("guest_count", models.PositiveSmallIntegerField(default=1)),
                ("children_count", models.PositiveSmallIntegerField(default=0)),
                ("price", models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ("currency", models.CharField(choices=[("TRY", "TL"), ("USD", "USD"), ("EUR", "EUR"), ("GBP", "GBP"), ("CHF", "CHF"), ("AUD", "AUD"), ("CAD", "CAD")], default="TRY", max_length=3)),
                ("status", models.CharField(choices=[("reserved", "Rezervasyon"), ("checked_in", "Check-in"), ("checked_out", "Check-out"), ("cancelled", "İptal")], default="reserved", max_length=20)),
                ("cancelled_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("cancelled_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="cancelled_reservation_room_plans", to=settings.AUTH_USER_MODEL)),
                ("reservation", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="room_plans", to="hotel.reservation")),
                ("room", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reservation_room_plans", to="hotel.room")),
            ],
            options={"ordering": ["room_order", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="reservationroomplan",
            constraint=models.UniqueConstraint(fields=("reservation", "room_order"), name="one_room_plan_order_per_reservation"),
        ),
        migrations.AddIndex(
            model_name="reservationroomplan",
            index=models.Index(fields=["room", "status"], name="room_plan_room_status_idx"),
        ),
    ]
