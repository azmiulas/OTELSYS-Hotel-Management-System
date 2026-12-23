from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models
import os


class Hotel(models.Model):
    """Central registry only; operational records live in the hotel's own DB."""
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=60, unique=True)
    database_alias = models.CharField(max_length=64, unique=True)
    connection_env = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def resolve_database(self):
        from django.db import connections
        from django.db.utils import ConnectionDoesNotExist

        # A hotel must never resolve to the legacy/default (Cheya) or central
        # management connection, even if a registry row is misconfigured.
        if self.database_alias in {"default", "management"}:
            raise ImproperlyConfigured(
                "Hotel operational databases cannot use default or management."
            )
        expected_env = f"DATABASE_URL_{self.database_alias.upper()}"
        if self.connection_env != expected_env:
            raise ImproperlyConfigured(
                f"Hotel database alias '{self.database_alias}' must use '{expected_env}'."
            )
        if not os.environ.get(self.connection_env):
            raise ImproperlyConfigured(
                f"Hotel database environment variable '{self.connection_env}' is not set."
            )

        try:
            config = settings.DATABASES[self.database_alias]
        except KeyError as exc:
            raise ImproperlyConfigured(
                f"Hotel database alias '{self.database_alias}' is not configured."
            ) from exc
        if not config.get("NAME"):
            raise ImproperlyConfigured(
                f"Hotel database '{self.database_alias}' has no NAME."
            )
        try:
            connections[self.database_alias]
        except ConnectionDoesNotExist as exc:
            raise ImproperlyConfigured(
                f"Hotel database '{self.database_alias}' is unavailable."
            ) from exc
        return self.database_alias


class HotelUserAccess(models.Model):
    """Central access grant; user_id refers to the Django account without a cross-DB FK."""
    hotel = models.ForeignKey(Hotel, on_delete=models.CASCADE, related_name="user_access")
    user_id = models.PositiveBigIntegerField(db_index=True)
    role = models.CharField(
        max_length=24,
        choices=[("manager", "Otel Yöneticisi"), ("front_office", "Ön Büro"),
                 ("accounting", "Muhasebe"), ("staff", "Personel")],
        default="staff",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["hotel", "user_id"], name="unique_hotel_user_access")
        ]


class SubscriptionPlan(models.Model):
    name = models.CharField(max_length=80, unique=True)
    code = models.SlugField(max_length=40, unique=True)
    annual_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="TRY")
    trial_days = models.PositiveSmallIntegerField(default=15)
    is_active = models.BooleanField(default=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["annual_price", "name"]

    def __str__(self):
        return self.name


class HotelSubscription(models.Model):
    class Status(models.TextChoices):
        TRIAL = "trial", "Deneme"
        ACTIVE = "active", "Aktif"
        PAST_DUE = "past_due", "Ödeme Bekliyor"
        EXPIRED = "expired", "Süresi Doldu"
        SUSPENDED = "suspended", "Askıya Alındı"

    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="subscriptions")
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.TRIAL)
    starts_at = models.DateField()
    ends_at = models.DateField()
    trial_ends_at = models.DateField(null=True, blank=True)
    auto_renew = models.BooleanField(default=False)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-starts_at"]


class HotelPayment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Onay Bekliyor"
        APPROVED = "approved", "Onaylandı"
        REJECTED = "rejected", "Reddedildi"

    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="payments")
    subscription = models.ForeignKey(
        HotelSubscription, on_delete=models.PROTECT, related_name="payments",
        null=True, blank=True,
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="TRY")
    payment_date = models.DateField()
    method = models.CharField(max_length=24, default="bank_transfer")
    reference = models.CharField(max_length=120, blank=True)
    receipt_file = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    reviewed_by_user_id = models.PositiveBigIntegerField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-created_at"]
