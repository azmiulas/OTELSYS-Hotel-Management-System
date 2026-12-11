from django.conf import settings
from django.db import models
from django.utils import timezone


class Hotel(models.Model):
    class Status(models.TextChoices):
        SETUP = "setup", "Kurulum Bekliyor"
        TRIAL = "trial", "Deneme"
        ACTIVE = "active", "Aktif"
        SUSPENDED = "suspended", "Askıda"
        CLOSED = "closed", "Kapalı"

    name = models.CharField("Otel adı", max_length=180)
    slug = models.SlugField("Otel kodu", max_length=80, unique=True)
    status = models.CharField("Durum", max_length=16, choices=Status.choices, default=Status.SETUP)
    timezone = models.CharField("Saat dilimi", max_length=64, default="Europe/Istanbul")
    contact_email = models.EmailField("İletişim e-postası", blank=True)
    contact_phone = models.CharField("Telefon", max_length=40, blank=True)
    created_at = models.DateTimeField("Oluşturulma", auto_now_add=True)
    updated_at = models.DateTimeField("Güncelleme", auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "otel"
        verbose_name_plural = "oteller"

    def __str__(self):
        return self.name


class HotelMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Otel Sahibi"
        ADMIN = "admin", "Otel Yöneticisi"
        STAFF = "staff", "Personel"
        READONLY = "readonly", "Salt Okunur"

    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hotel_memberships")
    role = models.CharField("Yetki", max_length=16, choices=Role.choices, default=Role.STAFF)
    is_active = models.BooleanField("Aktif", default=True)
    created_at = models.DateTimeField("Eklenme", auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hotel", "user"], name="uniq_hotel_user_membership"),
        ]
        verbose_name = "otel kullanıcı üyeliği"
        verbose_name_plural = "otel kullanıcı üyelikleri"

    def __str__(self):
        return f"{self.user} · {self.hotel} ({self.get_role_display()})"


class TenantDomain(models.Model):
    hotel = models.ForeignKey(Hotel, on_delete=models.CASCADE, related_name="domains")
    hostname = models.CharField("Alan adı", max_length=253, unique=True)
    is_primary = models.BooleanField("Birincil adres", default=False)
    is_verified = models.BooleanField("Doğrulandı", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "otel alan adı"
        verbose_name_plural = "otel alan adları"

    def __str__(self):
        return self.hostname


class SubscriptionPlan(models.Model):
    code = models.SlugField("Paket kodu", max_length=40, unique=True)
    name = models.CharField("Paket adı", max_length=100)
    annual_price = models.DecimalField("Yıllık ücret", max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField("Para birimi", max_length=3, default="TRY")
    is_active = models.BooleanField("Satışta", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "abonelik paketi"
        verbose_name_plural = "abonelik paketleri"

    def __str__(self):
        return self.name


class Subscription(models.Model):
    class Status(models.TextChoices):
        TRIAL = "trial", "Deneme"
        PENDING_PAYMENT = "pending_payment", "Ödeme Bekliyor"
        ACTIVE = "active", "Aktif"
        EXPIRED = "expired", "Süresi Doldu"
        SUSPENDED = "suspended", "Askıda"
        CANCELLED = "cancelled", "İptal"

    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="subscriptions")
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField("Abonelik durumu", max_length=20, choices=Status.choices, default=Status.TRIAL)
    trial_starts_at = models.DateTimeField("Deneme başlangıcı", null=True, blank=True)
    trial_ends_at = models.DateTimeField("Deneme bitişi", null=True, blank=True)
    period_starts_at = models.DateTimeField("Dönem başlangıcı", null=True, blank=True)
    period_ends_at = models.DateTimeField("Dönem bitişi", null=True, blank=True)
    activated_at = models.DateTimeField("Lisans aktivasyonu", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "abonelik"
        verbose_name_plural = "abonelikler"

    @property
    def trial_is_current(self):
        now = timezone.now()
        return bool(self.trial_starts_at and self.trial_ends_at and self.trial_starts_at <= now < self.trial_ends_at)

    def __str__(self):
        return f"{self.hotel} · {self.get_status_display()}"
