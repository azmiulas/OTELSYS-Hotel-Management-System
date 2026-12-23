from django.db import migrations, models


def populate_guest_dates(apps, schema_editor):
    Guest = apps.get_model("hotel", "Guest")
    database = schema_editor.connection.alias
    for guest in Guest.objects.using(database).select_related("reservation", "room_plan").iterator():
        plan = guest.room_plan
        guest.check_in_date = plan.check_in if plan and plan.check_in else guest.reservation.check_in
        guest.check_out_date = plan.check_out if plan and plan.check_out else guest.reservation.check_out
        guest.save(using=database, update_fields=["check_in_date", "check_out_date"])


class Migration(migrations.Migration):
    dependencies = [("hotel", "0053_folio_number_suffix")]

    operations = [
        migrations.AddField(
            model_name="guest",
            name="check_in_date",
            field=models.DateField(blank=True, null=True, verbose_name="Kişisel Check-in tarihi"),
        ),
        migrations.AddField(
            model_name="guest",
            name="check_out_date",
            field=models.DateField(blank=True, null=True, verbose_name="Kişisel Check-out tarihi"),
        ),
        migrations.RunPython(populate_guest_dates, migrations.RunPython.noop),
    ]
