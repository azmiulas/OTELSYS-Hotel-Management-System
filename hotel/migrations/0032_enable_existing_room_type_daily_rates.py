from django.db import migrations


def enable_plans_with_rates(apps, schema_editor):
    ReservationRoomTypePlan = apps.get_model("hotel", "ReservationRoomTypePlan")
    database = schema_editor.connection.alias
    for plan in ReservationRoomTypePlan.objects.using(database).select_related(
        "reservation",
    ).prefetch_related("nightly_rates").iterator(chunk_size=500):
        expected_nights = (plan.reservation.check_out - plan.reservation.check_in).days
        matching_nights = sum(
            plan.reservation.check_in <= rate.service_date < plan.reservation.check_out
            for rate in plan.nightly_rates.all()
        )
        if expected_nights > 0 and matching_nights == expected_nights:
            ReservationRoomTypePlan.objects.using(database).filter(
                pk=plan.pk,
            ).update(daily_rate_enabled=True)


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0031_room_type_daily_rate_toggle"),
    ]

    operations = [
        migrations.RunPython(enable_plans_with_rates, migrations.RunPython.noop),
    ]
