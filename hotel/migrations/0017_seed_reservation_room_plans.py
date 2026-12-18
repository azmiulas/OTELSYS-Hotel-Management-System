from django.db import migrations


def seed_room_plans(apps, schema_editor):
    Reservation = apps.get_model("hotel", "Reservation")
    ReservationRoomPlan = apps.get_model("hotel", "ReservationRoomPlan")
    for reservation in Reservation.objects.all().iterator():
        count = max(1, reservation.room_count or 1)
        base_guests, extra_guests = divmod(reservation.guest_count or 1, count)
        base_children, extra_children = divmod(reservation.children_count or 0, count)
        for order in range(1, count + 1):
            ReservationRoomPlan.objects.get_or_create(
                reservation_id=reservation.pk, room_order=order,
                defaults={
                    "room_id": reservation.room_id if order == 1 else None,
                    "room_type": reservation.room_type,
                    "guest_count": base_guests + (1 if order <= extra_guests else 0),
                    "children_count": base_children + (1 if order <= extra_children else 0),
                    "price": reservation.price,
                    "currency": reservation.currency,
                    "status": "cancelled" if reservation.status == "Iptal" else (
                        "checked_in" if reservation.status == "Check-in" else (
                            "checked_out" if reservation.status == "Check-out" else "reserved"
                        )
                    ),
                },
            )


class Migration(migrations.Migration):
    dependencies = [("hotel", "0016_reservation_room_plan")]
    operations = [migrations.RunPython(seed_room_plans, migrations.RunPython.noop)]
