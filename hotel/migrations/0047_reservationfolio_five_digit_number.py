import secrets

from django.db import migrations, models


def assign_five_digit_numbers(apps, schema_editor):
    Folio = apps.get_model("hotel", "ReservationFolio")
    database = schema_editor.connection.alias
    used = set(Folio.objects.using(database).exclude(folio_number__isnull=True).exclude(folio_number="").values_list("folio_number", flat=True))
    for folio in Folio.objects.using(database).filter(folio_number__isnull=True).iterator():
        pass
    for folio in Folio.objects.using(database).filter(models.Q(folio_number__isnull=True) | models.Q(folio_number="")).order_by("pk").iterator():
        for _ in range(1000):
            number = str(secrets.randbelow(90000) + 10000)
            if number not in used:
                used.add(number)
                folio.folio_number = number
                folio.save(update_fields=["folio_number"], using=database)
                break
        else:
            raise RuntimeError("Five-digit folio number space exhausted.")


class Migration(migrations.Migration):
    dependencies = [("hotel", "0046_reservationfolio_agency")]

    operations = [
        migrations.AddField(
            model_name="reservationfolio",
            name="folio_number",
            field=models.CharField(max_length=5, unique=True, null=True, blank=True),
        ),
        migrations.RunPython(assign_five_digit_numbers, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="reservationfolio",
            name="folio_number",
            field=models.CharField(max_length=5, unique=True, blank=True),
        ),
    ]
