# Generated for OTELSYS cash voucher ledger.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hotel", "0042_workorder"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CashVoucher",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("business_date", models.DateField(verbose_name="İş günü")),
                ("direction", models.CharField(choices=[("in", "Giriş"), ("out", "Çıkış")], max_length=3, verbose_name="Giriş / Çıkış")),
                ("currency", models.CharField(choices=[("TRY", "TL"), ("USD", "USD"), ("EUR", "EUR"), ("GBP", "GBP"), ("CHF", "CHF"), ("AUD", "AUD"), ("CAD", "CAD")], default="TRY", max_length=3, verbose_name="Döviz")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, verbose_name="Tutar")),
                ("exchange_rate", models.DecimalField(decimal_places=6, default=1, max_digits=12, verbose_name="Kur")),
                ("total_try", models.DecimalField(decimal_places=2, max_digits=14, verbose_name="TL tutarı")),
                ("document_number", models.CharField(blank=True, max_length=50, verbose_name="Belge No")),
                ("description", models.CharField(blank=True, max_length=500, verbose_name="Açıklama")),
                ("group_name", models.CharField(blank=True, max_length=100, verbose_name="Grup")),
                ("account_name", models.CharField(blank=True, max_length=150, verbose_name="Hesap Adı")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Kayıt zamanı")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cash_vouchers", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-business_date", "-created_at", "-pk"]},
        ),
        migrations.AddConstraint(
            model_name="cashvoucher",
            constraint=models.CheckConstraint(
                condition=models.Q(("amount__gt", 0), ("exchange_rate__gt", 0), ("total_try__gt", 0)),
                name="cash_voucher_positive_amount_rate",
            ),
        ),
    ]
