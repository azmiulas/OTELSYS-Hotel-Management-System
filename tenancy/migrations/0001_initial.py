# Initial tenant and subscription foundation. No existing hotel data is reassigned here.
import datetime
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="Hotel",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=180, verbose_name="Otel adı")),
                ("slug", models.SlugField(max_length=80, unique=True, verbose_name="Otel kodu")),
                ("status", models.CharField(choices=[("setup", "Kurulum Bekliyor"), ("trial", "Deneme"), ("active", "Aktif"), ("suspended", "Askıda"), ("closed", "Kapalı")], default="setup", max_length=16, verbose_name="Durum")),
                ("timezone", models.CharField(default="Europe/Istanbul", max_length=64, verbose_name="Saat dilimi")),
                ("contact_email", models.EmailField(blank=True, max_length=254, verbose_name="İletişim e-postası")),
                ("contact_phone", models.CharField(blank=True, max_length=40, verbose_name="Telefon")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Oluşturulma")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Güncelleme")),
            ],
            options={"verbose_name": "otel", "verbose_name_plural": "oteller", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="SubscriptionPlan",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.SlugField(max_length=40, unique=True, verbose_name="Paket kodu")),
                ("name", models.CharField(max_length=100, verbose_name="Paket adı")),
                ("annual_price", models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, verbose_name="Yıllık ücret")),
                ("currency", models.CharField(default="TRY", max_length=3, verbose_name="Para birimi")),
                ("is_active", models.BooleanField(default=True, verbose_name="Satışta")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"verbose_name": "abonelik paketi", "verbose_name_plural": "abonelik paketleri", "ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="HotelMembership",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("owner", "Otel Sahibi"), ("admin", "Otel Yöneticisi"), ("staff", "Personel"), ("readonly", "Salt Okunur")], default="staff", max_length=16, verbose_name="Yetki")),
                ("is_active", models.BooleanField(default=True, verbose_name="Aktif")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Eklenme")),
                ("hotel", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="memberships", to="tenancy.hotel")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hotel_memberships", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "otel kullanıcı üyeliği", "verbose_name_plural": "otel kullanıcı üyelikleri"},
        ),
        migrations.AddConstraint(
            model_name="hotelm embership".replace(" ", ""),
            constraint=models.UniqueConstraint(fields=("hotel", "user"), name="uniq_hotel_user_membership"),
        ),
        migrations.CreateModel(
            name="TenantDomain",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("hostname", models.CharField(max_length=253, unique=True, verbose_name="Alan adı")),
                ("is_primary", models.BooleanField(default=False, verbose_name="Birincil adres")),
                ("is_verified", models.BooleanField(default=False, verbose_name="Doğrulandı")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("hotel", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="domains", to="tenancy.hotel")),
            ],
            options={"verbose_name": "otel alan adı", "verbose_name_plural": "otel alan adları"},
        ),
        migrations.CreateModel(
            name="Subscription",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("trial", "Deneme"), ("pending_payment", "Ödeme Bekliyor"), ("active", "Aktif"), ("expired", "Süresi Doldu"), ("suspended", "Askıda"), ("cancelled", "İptal")], default="trial", max_length=20, verbose_name="Abonelik durumu")),
                ("trial_starts_at", models.DateTimeField(blank=True, null=True, verbose_name="Deneme başlangıcı")),
                ("trial_ends_at", models.DateTimeField(blank=True, null=True, verbose_name="Deneme bitişi")),
                ("period_starts_at", models.DateTimeField(blank=True, null=True, verbose_name="Dönem başlangıcı")),
                ("period_ends_at", models.DateTimeField(blank=True, null=True, verbose_name="Dönem bitişi")),
                ("activated_at", models.DateTimeField(blank=True, null=True, verbose_name="Lisans aktivasyonu")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("hotel", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="subscriptions", to="tenancy.hotel")),
                ("plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="subscriptions", to="tenancy.subscriptionplan")),
            ],
            options={"verbose_name": "abonelik", "verbose_name_plural": "abonelikler", "ordering": ["-created_at"]},
        ),
        migrations.RunPython(
            code=lambda apps, schema_editor: apps.get_model("tenancy", "Hotel").objects.using(schema_editor.connection.alias).get_or_create(
                slug="aston-residence-taksim",
                defaults={"name": "Aston Residence Taksim", "status": "setup"},
            ),
            reverse_code=migrations.RunPython.noop,
        ),
    ]
