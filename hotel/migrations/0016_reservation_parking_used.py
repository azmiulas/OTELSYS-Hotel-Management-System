from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hotel", "0015_reservation_booking_status_and_more")]
    operations = [migrations.AddField(model_name="reservation", name="parking_used", field=models.BooleanField(default=False, verbose_name="Otopark kullanıyor"))]
