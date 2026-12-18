import secrets

from django.db import migrations, models
import django.db.models.deletion


def generate_folio_number():
    return str(secrets.randbelow(90000) + 10000)


def allocate_number(existing):
    for _ in range(1000):
        value = str(secrets.randbelow(90000) + 10000)
        if value not in existing:
            existing.add(value)
            return value
    raise RuntimeError("Could not allocate a unique five-digit folio number.")


def create_room_folios(apps, schema_editor):
    RoomPlan = apps.get_model("hotel", "ReservationRoomPlan")
    RoomFolio = apps.get_model("hotel", "RoomFolio")
    existing = set(RoomFolio.objects.values_list("folio_number", flat=True))
    for plan in RoomPlan.objects.order_by("pk").iterator():
        RoomFolio.objects.get_or_create(
            room_plan_id=plan.pk,
            defaults={"folio_number": allocate_number(existing)},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0019_room_plan_audit_uniqueness"),
    ]

    operations = [
        migrations.CreateModel(
            name="RoomFolio",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("folio_number", models.CharField(default=generate_folio_number, max_length=5, unique=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("room_plan", models.OneToOneField(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="folio",
                    to="hotel.reservationroomplan",
                )),
            ],
            options={"ordering": ["folio_number"]},
        ),
        migrations.RunPython(create_room_folios, migrations.RunPython.noop),
    ]
