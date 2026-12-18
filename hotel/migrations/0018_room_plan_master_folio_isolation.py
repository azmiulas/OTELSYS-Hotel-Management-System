import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


CURRENCY_CHOICES = [
    ("TRY", "TL"), ("USD", "USD"), ("EUR", "EUR"), ("GBP", "GBP"),
    ("CHF", "CHF"), ("AUD", "AUD"), ("CAD", "CAD"),
]


def create_empty_master_folios(apps, schema_editor):
    Reservation = apps.get_model("hotel", "Reservation")
    MasterFolio = apps.get_model("hotel", "MasterFolio")
    for reservation in Reservation.objects.all().iterator():
        MasterFolio.objects.get_or_create(
            reservation_id=reservation.pk,
            defaults={
                "folio_number": f"{reservation.reservation_id}-02",
                "agency": reservation.agency,
                "price": 0,
                "currency": reservation.currency,
                "status": "open",
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0017_seed_reservation_room_plans"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="roompayment", name="room_plan",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="payments", to="hotel.reservationroomplan",
            ),
        ),
        migrations.AddField(
            model_name="nightauditposting", name="room_plan",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="audit_postings", to="hotel.reservationroomplan",
            ),
        ),
        migrations.CreateModel(
            name="MasterFolio",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("folio_number", models.CharField(max_length=40, unique=True)),
                ("agency", models.CharField(blank=True, max_length=100)),
                ("price", models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ("currency", models.CharField(choices=CURRENCY_CHOICES, default="TRY", max_length=3)),
                ("status", models.CharField(choices=[("open", "Açık"), ("closed", "Kapalı"), ("invoiced", "Faturalandı")], default="open", max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                ("invoiced_at", models.DateTimeField(blank=True, null=True)),
                ("reservation", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="master_folio", to="hotel.reservation")),
            ],
            options={"ordering": ["folio_number"]},
        ),
        migrations.CreateModel(
            name="MasterFolioMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("business_date", models.DateField(verbose_name="İş günü")),
                ("kind", models.CharField(choices=[("debit", "Borç"), ("credit", "Alacak"), ("transfer_in", "Manuel transfer giriş"), ("transfer_out", "Manuel transfer çıkış"), ("adjustment", "Düzeltme")], max_length=20)),
                ("description", models.CharField(blank=True, max_length=500)),
                ("currency", models.CharField(choices=CURRENCY_CHOICES, default="TRY", max_length=3)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14)),
                ("exchange_rate", models.DecimalField(decimal_places=6, default=1, max_digits=12)),
                ("total_try", models.DecimalField(decimal_places=2, max_digits=14)),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("folio", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="hotel.masterfolio")),
            ],
            options={"ordering": ["business_date", "created_at", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="masterfoliomovement",
            constraint=models.CheckConstraint(condition=models.Q(amount__gt=0), name="master_movement_positive_amount"),
        ),
        migrations.AddConstraint(
            model_name="masterfoliomovement",
            constraint=models.CheckConstraint(condition=models.Q(exchange_rate__gt=0), name="master_movement_positive_rate"),
        ),
        migrations.AddConstraint(
            model_name="masterfoliomovement",
            constraint=models.CheckConstraint(condition=models.Q(total_try__gt=0), name="master_movement_positive_try"),
        ),
        migrations.RunPython(create_empty_master_folios, migrations.RunPython.noop),
    ]
