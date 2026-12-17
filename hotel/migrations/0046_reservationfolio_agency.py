from django.db import migrations, models


def copy_existing_reservation_agencies(apps, schema_editor):
    ReservationFolio = apps.get_model("hotel", "ReservationFolio")
    Reservation = apps.get_model("hotel", "Reservation")
    database = schema_editor.connection.alias

    agencies = dict(
        Reservation.objects.using(database).values_list("pk", "agency")
    )
    for folio in ReservationFolio.objects.using(database).only("pk", "reservation_id").iterator():
        agency = agencies.get(folio.reservation_id, "") or ""
        ReservationFolio.objects.using(database).filter(pk=folio.pk).update(agency=agency)


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0045_foliomovementtransfer"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservationfolio",
            name="agency",
            field=models.CharField(blank=True, max_length=100, verbose_name="Acente"),
        ),
        migrations.RunPython(
            copy_existing_reservation_agencies,
            migrations.RunPython.noop,
        ),
    ]
