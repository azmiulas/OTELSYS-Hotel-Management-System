from django.db import migrations, models
import re


def add_default_folio_suffix(apps, schema_editor):
    ReservationFolio = apps.get_model("hotel", "ReservationFolio")
    db = schema_editor.connection.alias
    for folio in ReservationFolio.objects.using(db).all().iterator():
        number = folio.folio_number or ""
        if re.fullmatch(r"\d{5}", number):
            folio.folio_number = f"{number}-01"
            folio.save(update_fields=["folio_number"], using=db)


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0021_random_master_folio_numbers"),
    ]

    operations = [
        migrations.AlterField(
            model_name="reservationfolio",
            name="folio_number",
            field=models.CharField(blank=True, max_length=8, unique=True),
        ),
        migrations.RunPython(add_default_folio_suffix, migrations.RunPython.noop),
    ]
