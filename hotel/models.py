from django.conf import settings
from django.db import models


CURRENCY_CHOICES = [
    ("TRY", "TL"),
    ("USD", "USD"),
    ("EUR", "EUR"),
    ("GBP", "GBP"),
    ("CHF", "CHF"),
    ("AUD", "AUD"),
    ("CAD", "CAD"),
]


class Room(models.Model):
    class HousekeepingStatus(models.TextChoices):
        CLEAN = "clean", "Temiz"
        DIRTY = "dirty", "Kirli"
        DND = "dnd", "DND"

    number = models.CharField("Oda numarası", max_length=10, unique=True)
    room_type = models.CharField("Oda tipi", max_length=30)
    housekeeping_status = models.CharField(
        "Temizlik durumu",
        max_length=10,
        choices=HousekeepingStatus.choices,
        default=HousekeepingStatus.DIRTY,
    )
    housekeeping_updated_at = models.DateTimeField("Son temizlik güncellemesi", null=True, blank=True)

    class Meta:
        ordering = ["number"]
        verbose_name = "oda"
        verbose_name_plural = "odalar"

    def __str__(self):
        return f"{self.number} · {self.room_type}"


class Reservation(models.Model):
    class Status(models.TextChoices):
        RESERVED = "Rezervasyon", "Rezervasyon"
        CHECKED_IN = "Check-in", "Check-in"
        CHECKED_OUT = "Check-out", "Check-out"
        CANCELLED = "Iptal", "İptal"

    reservation_id = models.CharField("Rezervasyon numarası", max_length=30, unique=True)
    guest_first_name = models.CharField("Ad", max_length=100)
    guest_last_name = models.CharField("Soyad", max_length=100)
    agency = models.CharField("Acente", max_length=100, blank=True)
    phone = models.CharField("Telefon", max_length=40, blank=True)
    email = models.EmailField("E-posta", blank=True)
    room = models.ForeignKey(
        Room, on_delete=models.PROTECT, related_name="reservations", null=True, blank=True,
    )
    room_type = models.CharField("Rezervasyon oda tipi", max_length=30)
    room_count = models.PositiveSmallIntegerField("Oda sayısı", default=1)
    guest_count = models.PositiveSmallIntegerField("Kişi sayısı", default=1)
    children_count = models.PositiveSmallIntegerField("Çocuk sayısı", default=0)
    board = models.CharField("Pansiyon", max_length=40, blank=True)
    price = models.DecimalField("Fiyat", max_digits=10, decimal_places=2, default=0)
    currency = models.CharField("Para birimi", max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    exchange_rate = models.DecimalField("Rezervasyon kuru", max_digits=12, decimal_places=6, null=True, blank=True)
    exchange_rate_date = models.DateField("Rezervasyon kur tarihi", null=True, blank=True)
    needs_opening_balance = models.BooleanField(default=False)
    opening_balance = models.DecimalField("Başlangıç bakiyesi (TL)", max_digits=14, decimal_places=2, null=True, blank=True)
    opening_balance_at = models.DateTimeField(null=True, blank=True)
    check_in = models.DateField("Giriş tarihi")
    check_out = models.DateField("Çıkış tarihi")
    status = models.CharField(
        "Durum",
        max_length=20,
        choices=Status.choices,
        default=Status.RESERVED,
    )
    no_show = models.BooleanField("No-show", default=False)
    checked_in_on = models.DateField("Check-in işlem tarihi", null=True, blank=True)
    checked_out_at = models.DateTimeField("Çıkış zamanı", null=True, blank=True)
    created_at = models.DateTimeField("Oluşturulma zamanı", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["room", "status", "check_out"], name="hotel_room_status_idx"),
            models.Index(fields=["check_in", "check_out"], name="hotel_stay_dates_idx"),
        ]
        verbose_name = "rezervasyon"
        verbose_name_plural = "rezervasyonlar"

    def __str__(self):
        return f"{self.reservation_id} · {self.guest_first_name} {self.guest_last_name}"

    @property
    def guest_name(self):
        return f"{self.guest_first_name} {self.guest_last_name}".strip()


class RoomTypeRate(models.Model):
    room_type = models.CharField("Oda tipi", max_length=30)
    valid_from = models.DateField("Başlangıç tarihi")
    valid_to = models.DateField("Bitiş tarihi")
    nightly_rate = models.DecimalField("Gecelik tarife (TL)", max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["valid_from", "room_type"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valid_to__gte=models.F("valid_from")),
                name="room_type_rate_valid_dates",
            ),
            models.CheckConstraint(
                condition=models.Q(nightly_rate__gt=0),
                name="room_type_rate_positive",
            ),
        ]
        indexes = [models.Index(fields=["room_type", "valid_from", "valid_to"])]
        verbose_name = "tarif dönemi"
        verbose_name_plural = "tarif dönemleri"

    def __str__(self):
        return f"{self.room_type} · {self.valid_from:%d.%m.%Y}–{self.valid_to:%d.%m.%Y}"


class ReservationNightlyRate(models.Model):
    reservation = models.ForeignKey(
        Reservation, on_delete=models.CASCADE, related_name="nightly_rates",
    )
    service_date = models.DateField("Konaklama gecesi")
    amount = models.DecimalField("Gecelik ücret", max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["service_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["reservation", "service_date"],
                name="one_reservation_rate_per_night",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="reservation_nightly_rate_positive",
            ),
        ]


class Guest(models.Model):
    class Citizenship(models.TextChoices):
        TURKISH = "TR", "T.C. vatandaşı"
        FOREIGN = "OTHER", "Yabancı"

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="guests")
    citizenship = models.CharField("Vatandaşlık durumu", max_length=5, choices=Citizenship.choices)
    nationality = models.CharField("Uyruk", max_length=100)
    turkish_identity_number = models.CharField("T.C. kimlik numarası", max_length=11, blank=True)
    document_number = models.CharField("Kimlik / pasaport numarası", max_length=50)
    document_type = models.CharField("Kimlik tipi", max_length=50)
    title = models.CharField("Ünvan", max_length=50)
    last_name = models.CharField("Soyad", max_length=100)
    first_name = models.CharField("Ad", max_length=100)
    birth_date = models.DateField("Doğum tarihi")
    marital_status = models.CharField("Medeni hal", max_length=50)
    gender = models.CharField("Cinsiyet", max_length=50)
    residence_address = models.CharField("İkamet adresi", max_length=255, blank=True)
    birthplace = models.CharField("Doğum yeri", max_length=100, blank=True)
    registry_province = models.CharField("Nüfus ili", max_length=100, blank=True)
    registry_district = models.CharField("Nüfus ilçesi", max_length=100, blank=True)
    created_at = models.DateTimeField("Oluşturulma zamanı", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "misafir"
        verbose_name_plural = "misafirler"

    def __str__(self):
        return f"{self.first_name} {self.last_name}"


class RoomPayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Nakit"
        CARD = "card", "Kredi Kartı"
        BANK = "bank", "Banka Havale"

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="payments")
    business_date = models.DateField("İş günü")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="room_payments")
    document_number = models.CharField("Belge numarası", max_length=50, blank=True)
    method = models.CharField("Ödeme türü", max_length=10, choices=Method.choices)
    currency = models.CharField("Döviz", max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField("Birim fiyat", max_digits=12, decimal_places=2)
    exchange_rate = models.DecimalField("Kur", max_digits=12, decimal_places=6)
    exchange_rate_date = models.DateField("Kur tarihi", null=True, blank=True)
    discount_percent = models.DecimalField("İskonto oranı", max_digits=5, decimal_places=2, default=0)
    total_currency = models.DecimalField("Toplam döviz", max_digits=14, decimal_places=2)
    total_try = models.DecimalField("Toplam TL", max_digits=14, decimal_places=2)
    description = models.CharField("Açıklama", max_length=500, blank=True)
    created_at = models.DateTimeField("İşlem zamanı", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(amount__gt=0)
                    & models.Q(exchange_rate__gt=0)
                    & models.Q(discount_percent__gte=0)
                    & models.Q(discount_percent__lt=100)
                    & models.Q(total_currency__gt=0)
                    & models.Q(total_try__gt=0)
                ),
                name="room_payment_valid_amount_rate",
            ),
        ]
        verbose_name = "oda ödemesi"
        verbose_name_plural = "oda ödemeleri"

    def __str__(self):
        room = self.reservation.room.number if self.reservation.room else "Oda atanmamış"
        return f"{room} · {self.total_currency} {self.currency}"


class BusinessDay(models.Model):
    date = models.DateField("Açık gün sonu tarihi")


class NightAudit(models.Model):
    date = models.DateField("Gün sonu tarihi", unique=True)
    completed_at = models.DateTimeField(auto_now_add=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class NightAuditPosting(models.Model):
    audit = models.ForeignKey(NightAudit, on_delete=models.PROTECT, related_name="postings")
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="audit_postings")
    room_number = models.CharField(max_length=10)
    guest_name = models.CharField(max_length=201)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    exchange_rate = models.DecimalField(max_digits=12, decimal_places=6)
    exchange_rate_date = models.DateField(null=True, blank=True)
    total_try = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["audit", "reservation"], name="one_posting_per_audit_reservation"),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0, exchange_rate__gt=0, total_try__gt=0),
                name="audit_posting_positive_values",
            ),
        ]
