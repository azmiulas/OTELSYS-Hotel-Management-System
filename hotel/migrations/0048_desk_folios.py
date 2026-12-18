# Generated for daily independent desk folios.
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0047_reservationfolio_five_digit_number"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DeskFolio",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("business_date", models.DateField(verbose_name="İş günü")),
                ("kind", models.CharField(choices=[("cash", "Peşin Folyo"), ("telephone", "Telefon Folyo")], max_length=12)),
                ("number", models.CharField(max_length=4)),
                ("description", models.CharField(max_length=100)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["kind"],
                "constraints": [models.UniqueConstraint(fields=("business_date", "kind"), name="one_desk_folio_per_day_kind")],
            },
        ),
        migrations.CreateModel(
            name="DeskFolioMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("direction", models.CharField(choices=[("debit", "Borç"), ("credit", "Alacak")], max_length=6)),
                ("account", models.CharField(blank=True, max_length=100)),
                ("description", models.CharField(blank=True, max_length=500)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("folio", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="hotel.deskfolio")),
            ],
            options={
                "ordering": ["created_at", "pk"],
                "constraints": [models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="desk_folio_movement_positive_amount")],
            },
        ),
    ]
