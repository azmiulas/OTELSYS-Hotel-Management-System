import secrets

from django.db import migrations


def random_number(used):
    for _ in range(1000):
        number = str(secrets.randbelow(90000) + 10000)
        if number not in used:
            used.add(number)
            return number
    raise RuntimeError("Could not allocate unique five-digit folio number.")


def renumber_master_folios(apps, schema_editor):
    RoomFolio = apps.get_model("hotel", "RoomFolio")
    MasterFolio = apps.get_model("hotel", "MasterFolio")
    used = set(RoomFolio.objects.values_list("folio_number", flat=True))
    for folio in MasterFolio.objects.order_by("pk").iterator():
        folio.folio_number = random_number(used)
        folio.save(update_fields=["folio_number"])


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0020_room_folio_identity"),
    ]

    operations = [
        migrations.RunPython(renumber_master_folios, migrations.RunPython.noop),
    ]
