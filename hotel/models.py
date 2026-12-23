from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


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
        CLEAN = "clean", _("Temiz")
        DIRTY = "dirty", _("Kirli")
        DND = "dnd", "DND"

    number = models.CharField(_("Oda numarası"), max_length=10, unique=True)
    room_type = models.CharField(_("Oda tipi"), max_length=30)
    housekeeping_status = models.CharField(
        _("Temizlik durumu"),
        max_length=10,
        choices=HousekeepingStatus.choices,
        default=HousekeepingStatus.DIRTY,
    )
    housekeeping_updated_at = models.DateTimeField(_("Son temizlik güncellemesi"), null=True, blank=True)

    class Meta:
        ordering = ["number"]
        verbose_name = "oda"
        verbose_name_plural = "odalar"

    def __str__(self):
        return f"{self.number} · {self.room_type}"


class Reservation(models.Model):
    class Status(models.TextChoices):
        RESERVED = "Rezervasyon", _("Rezervasyon")
        CHECKED_IN = "Check-in", "Check-in"
        CHECKED_OUT = "Check-out", "Check-out"
        CANCELLED = "Iptal", _("İptal")

    class PaymentType(models.TextChoices):
        CITY_LEDGER = "city_ledger", "City Ledger"
        COMP = "comp", "Comp."
        SELF_PAYMENT = "self_payment", "Self Payment"

    class Source(models.TextChoices):
        AGENCY = "agency", _("Acente")
        INTERNET = "internet", _("İnternet")
        INDIVIDUAL = "individual", _("Münferit")
        BUSINESS = "business", _("Ticari İşletme")
        WALK_IN = "walk_in", "Walkin"

    class CreditType(models.TextChoices):
        BLACKLIST = "blacklist", _("Kara Liste")
        UNLIMITED = "unlimited", _("Sınırsız Kredi")
        STANDARD = "standard", _("Standart Müşteri Kredisi")

    class BookingStatus(models.TextChoices):
        GUARANTEED = "guaranteed", _("Garanti")
        CANCELLED = "cancelled", _("İptal")
        OPTIONAL = "optional", _("Opsiyonel")
        TEMP = "temp", "Temp"
        WAITLIST = "waitlist", "WaitList"

    class ReservationGroup(models.TextChoices):
        GROUP = "group", "GRUP"
        INTERNET = "internet", "INTERNET"
        WALKIN = "walkin", "WALKIN"
        NON_REFUNDABLE = "non_refundable", "NON REFUNDABLE"

    reservation_id = models.CharField(_("Rezervasyon numarası"), max_length=30, unique=True)
    guest_first_name = models.CharField(_("Ad"), max_length=100)
    guest_last_name = models.CharField(_("Soyad"), max_length=100)
    agency = models.CharField(_("Acente"), max_length=100, blank=True)
    agency_reference = models.CharField(_("Acente Ref No"), max_length=100, blank=True)
    phone = models.CharField(_("Telefon"), max_length=40, blank=True)
    email = models.EmailField(_("E-posta"), blank=True)
    room = models.ForeignKey(
        Room, on_delete=models.PROTECT, related_name="reservations", null=True, blank=True,
    )
    room_type = models.CharField(_("Rezervasyon oda tipi"), max_length=30)
    room_count = models.PositiveSmallIntegerField(_("Oda sayısı"), default=1)
    guest_count = models.PositiveSmallIntegerField(_("Kişi sayısı"), default=1)
    children_count = models.PositiveSmallIntegerField(_("Çocuk sayısı"), default=0)
    board = models.CharField(_("Pansiyon"), max_length=40, blank=True)
    payment_type = models.CharField(_("Ödeme Tip"), max_length=20, choices=PaymentType.choices, blank=True)
    source = models.CharField(_("Sob"), max_length=20, choices=Source.choices, blank=True)
    credit_type = models.CharField(_("Kredi Tip"), max_length=20, choices=CreditType.choices, blank=True)
    commission_type = models.CharField(_("Komisyon Tip"), max_length=2, blank=True)
    reservation_group = models.CharField(_("Rezervasyon Grup"), max_length=20, choices=ReservationGroup.choices, blank=True)
    booking_status = models.CharField(_("Rezervasyon Durum"), max_length=20, choices=BookingStatus.choices, blank=True)
    price = models.DecimalField(_("Fiyat"), max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(_("Para birimi"), max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    exchange_rate = models.DecimalField(_("Rezervasyon kuru"), max_digits=12, decimal_places=6, null=True, blank=True)
    exchange_rate_date = models.DateField(_("Rezervasyon kur tarihi"), null=True, blank=True)
    needs_opening_balance = models.BooleanField(default=False)
    opening_balance = models.DecimalField(_("Başlangıç bakiyesi (TL)"), max_digits=14, decimal_places=2, null=True, blank=True)
    opening_balance_at = models.DateTimeField(null=True, blank=True)
    check_in = models.DateField(_("Giriş tarihi"))
    check_out = models.DateField(_("Çıkış tarihi"))
    check_in_time = models.TimeField(_("Giriş saati"), null=True, blank=True)
    check_out_time = models.TimeField(_("Çıkış saati"), null=True, blank=True)
    status = models.CharField(
        _("Durum"),
        max_length=20,
        choices=Status.choices,
        default=Status.RESERVED,
    )
    no_show = models.BooleanField("No-show", default=False)
    checked_in_on = models.DateField(_("Check-in işlem tarihi"), null=True, blank=True)
    checked_out_at = models.DateTimeField(_("Çıkış zamanı"), null=True, blank=True)
    created_at = models.DateTimeField(_("Oluşturulma zamanı"), auto_now_add=True)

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


class FolioChangeLog(models.Model):
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="folio_change_logs")
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="folio_change_logs")
    field_name = models.CharField(max_length=40)
    old_value = models.CharField(max_length=255, blank=True)
    new_value = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class RoomTypeRate(models.Model):
    room_type = models.CharField(_("Oda tipi"), max_length=30)
    valid_from = models.DateField(_("Başlangıç tarihi"))
    valid_to = models.DateField(_("Bitiş tarihi"))
    nightly_rate = models.DecimalField(_("Gecelik tarife (TL)"), max_digits=10, decimal_places=2)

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
    service_date = models.DateField(_("Konaklama gecesi"))
    amount = models.DecimalField(_("Gecelik ücret"), max_digits=10, decimal_places=2)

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
        TURKISH = "TR", _("T.C. vatandaşı")
        FOREIGN = "OTHER", _("Yabancı")

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="guests")
    room_plan = models.ForeignKey(
        "ReservationRoomPlan", on_delete=models.PROTECT, null=True, blank=True,
        related_name="guests",
    )
    citizenship = models.CharField(_("Vatandaşlık durumu"), max_length=5, choices=Citizenship.choices)
    nationality = models.CharField(_("Uyruk"), max_length=100)
    turkish_identity_number = models.CharField(_("T.C. kimlik numarası"), max_length=11, blank=True)
    document_number = models.CharField(_("Kimlik / pasaport numarası"), max_length=50)
    document_type = models.CharField(_("Kimlik tipi"), max_length=50)
    title = models.CharField(_("Ünvan"), max_length=50)
    last_name = models.CharField(_("Soyad"), max_length=100)
    first_name = models.CharField(_("Ad"), max_length=100)
    birth_date = models.DateField(_("Doğum tarihi"))
    marital_status = models.CharField(_("Medeni hal"), max_length=50)
    gender = models.CharField(_("Cinsiyet"), max_length=50)
    residence_address = models.CharField(_("İkamet adresi"), max_length=255, blank=True)
    birthplace = models.CharField(_("Doğum yeri"), max_length=100, blank=True)
    registry_province = models.CharField(_("Nüfus ili"), max_length=100, blank=True)
    registry_district = models.CharField(_("Nüfus ilçesi"), max_length=100, blank=True)
    created_at = models.DateTimeField(_("Oluşturulma zamanı"), auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "misafir"
        verbose_name_plural = "misafirler"

    def __str__(self):
        return f"{self.first_name} {self.last_name}"


class RoomPayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", _("Nakit")
        CARD = "card", _("Kredi Kartı")
        BANK = "bank", _("Banka Havale")

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="payments")
    room_plan = models.ForeignKey("ReservationRoomPlan", on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    business_date = models.DateField(_("İş günü"))
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="room_payments")
    document_number = models.CharField(_("Belge numarası"), max_length=50, blank=True)
    method = models.CharField(_("Ödeme türü"), max_length=10, choices=Method.choices)
    currency = models.CharField(_("Döviz"), max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(_("Birim fiyat"), max_digits=12, decimal_places=2)
    exchange_rate = models.DecimalField(_("Kur"), max_digits=12, decimal_places=6)
    exchange_rate_date = models.DateField(_("Kur tarihi"), null=True, blank=True)
    discount_percent = models.DecimalField(_("İskonto oranı"), max_digits=5, decimal_places=2, default=0)
    total_currency = models.DecimalField(_("Toplam döviz"), max_digits=14, decimal_places=2)
    total_try = models.DecimalField(_("Toplam TL"), max_digits=14, decimal_places=2)
    description = models.CharField(_("Açıklama"), max_length=500, blank=True)
    created_at = models.DateTimeField(_("İşlem zamanı"), auto_now_add=True)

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
    date = models.DateField(_("Açık gün sonu tarihi"))


class NightAudit(models.Model):
    date = models.DateField(_("Gün sonu tarihi"), unique=True)
    completed_at = models.DateTimeField(auto_now_add=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class NightAuditPosting(models.Model):
    audit = models.ForeignKey(NightAudit, on_delete=models.PROTECT, related_name="postings")
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="audit_postings")
    room_plan = models.ForeignKey("ReservationRoomPlan", on_delete=models.PROTECT, null=True, blank=True, related_name="audit_postings")
    room_number = models.CharField(max_length=10)
    guest_name = models.CharField(max_length=201)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    exchange_rate = models.DecimalField(max_digits=12, decimal_places=6)
    exchange_rate_date = models.DateField(null=True, blank=True)
    total_try = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["audit", "reservation"], condition=models.Q(room_plan__isnull=True), name="one_legacy_posting_per_audit_reservation"),
            models.UniqueConstraint(fields=["audit", "room_plan"], condition=models.Q(room_plan__isnull=False), name="one_posting_per_audit_room_plan"),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0, exchange_rate__gt=0, total_try__gt=0),
                name="audit_posting_positive_values",
            ),
        ]


class ReservationRoomPlan(models.Model):
    """Independent room allocation and lifecycle inside a reservation."""
    class Status(models.TextChoices):
        RESERVED = "reserved", _("Rezervasyon")
        CHECKED_IN = "checked_in", _("Check-in")
        CHECKED_OUT = "checked_out", _("Check-out")
        CANCELLED = "cancelled", _("İptal")

    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name="room_plans")
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="reservation_room_plans", null=True, blank=True)
    room_type = models.CharField(_("Oda tipi"), max_length=30)
    room_order = models.PositiveSmallIntegerField(default=1)
    guest_count = models.PositiveSmallIntegerField(default=1)
    children_count = models.PositiveSmallIntegerField(default=0)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RESERVED)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    checkin_cancelled = models.BooleanField(default=False)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="cancelled_reservation_room_plans")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["room_order", "pk"]
        constraints = [models.UniqueConstraint(fields=["reservation", "room_order"], name="one_room_plan_order_per_reservation")]
        indexes = [models.Index(fields=["room", "status"], name="room_plan_room_status_idx")]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        RoomFolio.objects.get_or_create(room_plan=self)

    @property
    def is_cancelled(self):
        return self.status == self.Status.CANCELLED

 

def generate_folio_number():
    import secrets
    for _ in range(1000):
        candidate = str(secrets.randbelow(90000) + 10000)
        if not RoomFolio.objects.filter(folio_number=candidate).exists() and not MasterFolio.objects.filter(folio_number=candidate).exists():
            return candidate
    raise RuntimeError('Unique five-digit folio number could not be allocated.')


class RoomFolio(models.Model):
    """A permanent, independently numbered folio for one reservation room plan."""
    room_plan = models.OneToOneField(
        ReservationRoomPlan, on_delete=models.PROTECT, related_name="folio",
    )
    folio_number = models.CharField(max_length=5, unique=True, default=generate_folio_number)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["folio_number"]

    def save(self, *args, **kwargs):
        if self._state.adding:
            for _ in range(100):
                candidate = generate_folio_number()
                if not RoomFolio.objects.filter(folio_number=candidate).exists():
                    self.folio_number = candidate
                    break
            else:
                raise RuntimeError("Unique folio number could not be allocated.")
        super().save(*args, **kwargs)

    def __str__(self):
        return self.folio_number


class MasterFolio(models.Model):
    """Independent reservation-level MASTER account; never auto-populated from legacy room records."""
    class Status(models.TextChoices):
        OPEN = "open", _("Açık")
        CLOSED = "closed", _("Kapalı")
        INVOICED = "invoiced", _("Faturalandı")

    reservation = models.OneToOneField(Reservation, on_delete=models.PROTECT, related_name="master_folio")
    folio_number = models.CharField(max_length=40, unique=True)
    agency = models.CharField(max_length=100, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    invoiced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["folio_number"]

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.folio_number = generate_folio_number()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.folio_number


class MasterFolioMovement(models.Model):
    """Explicit MASTER-only ledger entries; legacy payment/audit rows are never copied here."""
    class Kind(models.TextChoices):
        DEBIT = "debit", _("Borç")
        CREDIT = "credit", _("Alacak")
        TRANSFER_IN = "transfer_in", _("Manuel transfer giriş")
        TRANSFER_OUT = "transfer_out", _("Manuel transfer çıkış")
        ADJUSTMENT = "adjustment", _("Düzeltme")

    folio = models.ForeignKey(MasterFolio, on_delete=models.PROTECT, related_name="movements")
    business_date = models.DateField(_("İş günü"))
    kind = models.CharField(max_length=20, choices=Kind.choices)
    description = models.CharField(max_length=500, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    exchange_rate = models.DecimalField(max_digits=12, decimal_places=6, default=1)
    total_try = models.DecimalField(max_digits=14, decimal_places=2)
    reference = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["business_date", "created_at", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="master_movement_positive_amount"),
            models.CheckConstraint(condition=models.Q(exchange_rate__gt=0), name="master_movement_positive_rate"),
            models.CheckConstraint(condition=models.Q(total_try__gt=0), name="master_movement_positive_try"),
        ]
