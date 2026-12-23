from django.db import migrations, models


def copy_current_guest_count_to_original(apps, schema_editor):
    Reservation = apps.get_model("hotel", "Reservation")
    database = schema_editor.connection.alias
    for reservation in Reservation.objects.using(database).only("pk", "guest_count").iterator():
        reservation.original_guest_count = reservation.guest_count
        reservation.save(using=database, update_fields=["original_guest_count"])


class Migration(migrations.Migration):

    dependencies = [
        ("hotel", "0057_allow_partial_guest_profile"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservation",
            name="original_guest_count",
            field=models.PositiveSmallIntegerField(
                default=1,
                editable=False,
                verbose_name="İlk rezervasyon kişi sayısı",
            ),
        ),
        migrations.RunPython(
            copy_current_guest_count_to_original,
            migrations.RunPython.noop,
        ),
    ]
