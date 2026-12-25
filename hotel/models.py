from decimal import Decimal
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone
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


class AstonRoomMetadata(models.Model):
    """Aston-only inventory and licensing data; never migrated into Cheya."""

    room = models.OneToOneField(
        Room, on_delete=models.CASCADE, related_name="aston_inventory",
    )
    licensed = models.BooleanField(default=True)
    online_channel_enabled = models.BooleanField(default=True)
    bed_configuration = models.CharField(max_length=120, blank=True)
    balcony = models.BooleanField(default=False)
    terrace = models.BooleanField(default=False)
    smoking_area = models.BooleanField(default=False)
    extra_bed_allowed = models.BooleanField(default=False)
    max_occupancy = models.PositiveSmallIntegerField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Aston oda envanteri"
        verbose_name_plural = "Aston oda envanteri"

    def __str__(self):
        return f"{self.room.number} · {'Lisanslı' if self.licensed else 'Lisanssız'}"


class RoomDateLock(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="date_locks")
    reservation = models.ForeignKey(
        "Reservation", on_delete=models.CASCADE, related_name="room_date_locks",
    )
    date = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "date"], name="unique_room_date_lock"),
        ]


class Reservation(models.Model):
    class ExchangeRateType(models.TextChoices):
        MONTH_START = "month_start", _("Ay Başı Kuru")
        ARRIVAL = "arrival", _("Giriş Tarihi Kuru")
        DAILY = "daily", _("Günlük Kur")
        FIXED = "fixed", _("Sabit Kur")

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
    guest_first_name = models.CharField(_("Ad"), max_length=100, blank=True)
    guest_last_name = models.CharField(_("Soyad"), max_length=100, blank=True)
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
    original_guest_count = models.PositiveSmallIntegerField(_("İlk rezervasyon kişi sayısı"), default=1, editable=False)
    children_count = models.PositiveSmallIntegerField(_("Çocuk sayısı"), default=0)
    board = models.CharField(_("Pansiyon"), max_length=40, blank=True)
    payment_type = models.CharField(_("Ödeme Tip"), max_length=20, choices=PaymentType.choices, blank=True)
    source = models.CharField(_("Sob"), max_length=20, choices=Source.choices, blank=True)
    credit_type = models.CharField(_("Kredi Tip"), max_length=20, choices=CreditType.choices, blank=True)
    commission_type = models.CharField(_("Komisyon Tip"), max_length=2, blank=True)
    reservation_group = models.CharField(_("Rezervasyon Grup"), max_length=20, choices=ReservationGroup.choices, blank=True)
    booking_status = models.CharField(_("Rezervasyon Durum"), max_length=20, choices=BookingStatus.choices, blank=True)
    quota = models.BooleanField(_("Kontenjan"), default=False)
    free_apply = models.BooleanField(_("Ücretsiz Uygula"), default=False)
    parking_used = models.BooleanField(_("Otopark kullanıyor"), default=False)
    early_discount_enabled = models.BooleanField(_("Erken indirim uygula"), default=False)
    early_discount_percent = models.DecimalField(
        _("Erken indirim yüzdesi"), max_digits=5, decimal_places=2, null=True, blank=True,
    )
    discount_enabled = models.BooleanField(_("İndirim uygula"), default=False)
    discount_percent = models.DecimalField(
        _("İndirim yüzdesi"), max_digits=5, decimal_places=2, null=True, blank=True,
    )
    discount_amount = models.DecimalField(
        _("İndirim tutarı"), max_digits=12, decimal_places=3, default=Decimal("0.000"),
    )
    discount_description = models.CharField(_("İndirim açıklaması"), max_length=255, blank=True)
    origin_country = models.CharField(_("Geldiği Yer"), max_length=2, blank=True)
    reservation_description = models.TextField(_("Rezervasyon Açıklama"), blank=True)
    ota_guest_note = models.TextField(_("OTA Misafir Notu"), blank=True)
    price = models.DecimalField(_("Fiyat"), max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(_("Para birimi"), max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    exchange_rate_type = models.CharField(
        _("Kur tipi"), max_length=20, choices=ExchangeRateType.choices,
        default=ExchangeRateType.ARRIVAL,
    )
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
    checked_out_on = models.DateField(_("Check-out iş günü"), null=True, blank=True)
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

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.original_guest_count = self.guest_count
        for field in ("guest_first_name", "guest_last_name"):
            value = getattr(self, field, "")
            setattr(self, field, value.upper() if value else value)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reservation_id} · {self.guest_first_name} {self.guest_last_name}"

    @property
    def guest_name(self):
        return f"{self.guest_first_name} {self.guest_last_name}".strip()

    @property
    def assigned_rooms(self):
        rooms = [self.room] if self.room_id else []
        rooms.extend(
            assignment.room for assignment in self.additional_room_assignments.all()
        )
        return rooms

    @property
    def assigned_room_count(self):
        return int(self.room_id is not None) + self.additional_room_assignments.count()

    @property
    def assigned_room_numbers(self):
        return ", ".join(room.number for room in self.assigned_rooms)

    @property
    def assigned_room_types(self):
        return ", ".join(room.room_type for room in self.assigned_rooms)

    @property
    def has_all_rooms_assigned(self):
        return self.assigned_room_count >= max(1, self.room_count)

    @property
    def has_complete_room_guest_distribution(self):
        plans = list(self.room_plans.all())
        return (
            len(plans) == max(1, self.room_count)
            and all(plan.planned_guest_count is not None for plan in plans)
            and sum(plan.planned_guest_count for plan in plans) == self.guest_count
        )


class ReservationAdditionalRoom(models.Model):
    reservation = models.ForeignKey(
        Reservation, on_delete=models.CASCADE, related_name="additional_room_assignments",
    )
    room = models.ForeignKey(
        Room, on_delete=models.PROTECT, related_name="additional_reservations",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["reservation", "room"], name="one_additional_room_per_reservation",
            ),
        ]

    def __str__(self):
        return f"{self.reservation.reservation_id} · {self.room.number}"


class ReservationRoomPlan(models.Model):
    reservation = models.ForeignKey(
        Reservation, on_delete=models.CASCADE, related_name="room_plans",
    )
    room = models.ForeignKey(
        Room, on_delete=models.PROTECT, related_name="reservation_room_plans",
        null=True, blank=True,
    )
    room_type_plan = models.ForeignKey(
        "ReservationRoomTypePlan", on_delete=models.SET_NULL,
        related_name="room_plans", null=True, blank=True,
    )
    position = models.PositiveSmallIntegerField()
    planned_guest_count = models.PositiveSmallIntegerField(null=True, blank=True)
    board = models.CharField(_("Pansiyon"), max_length=40, null=True, blank=True)
    credit_type = models.CharField(
        _("Kredi Tip"), max_length=20, choices=Reservation.CreditType.choices, null=True, blank=True,
    )
    payment_type = models.CharField(
        _("Ödeme Tip"), max_length=20, choices=Reservation.PaymentType.choices, null=True, blank=True,
    )
    check_in = models.DateField(_("Giriş tarihi"), null=True, blank=True)
    check_out = models.DateField(_("Çıkış tarihi"), null=True, blank=True)
    status = models.CharField(_("Durum"), max_length=20, choices=Reservation.Status.choices, null=True, blank=True)
    checked_in_on = models.DateField(_("Check-in işlem tarihi"), null=True, blank=True)
    checked_out_on = models.DateField(_("Check-out iş günü"), null=True, blank=True)
    checked_out_at = models.DateTimeField(_("Çıkış zamanı"), null=True, blank=True)

    @property
    def effective_check_in(self):
        return self.check_in or self.reservation.check_in

    @property
    def effective_check_out(self):
        return self.check_out or self.reservation.check_out

    @property
    def effective_status(self):
        if self.status is not None:
            return self.status
        # Once any room in a multi-room reservation has an explicit individual
        # status, an unset sibling is still waiting; it must not inherit the
        # parent reservation's aggregate CHECKED_IN status.
        if (
            self.reservation.room_count > 1
            and self.reservation.room_plans.exclude(pk=self.pk).filter(status__isnull=False).exists()
        ):
            return Reservation.Status.RESERVED
        return self.reservation.status

    @property
    def effective_board(self):
        return self.reservation.board if self.board is None else self.board

    @property
    def effective_credit_type(self):
        return self.reservation.credit_type if self.credit_type is None else self.credit_type

    @property
    def effective_payment_type(self):
        return self.reservation.payment_type if self.payment_type is None else self.payment_type

    @property
    def effective_credit_type_display(self):
        return dict(Reservation.CreditType.choices).get(self.effective_credit_type, "")

    @property
    def effective_payment_type_display(self):
        return dict(Reservation.PaymentType.choices).get(self.effective_payment_type, "")

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["reservation", "position"],
                name="one_reservation_room_plan_position",
            ),
            models.UniqueConstraint(
                fields=["reservation", "room"],
                condition=models.Q(room__isnull=False),
                name="one_reservation_room_plan_per_room",
            ),
            models.CheckConstraint(
                condition=models.Q(position__gte=1),
                name="reservation_room_plan_position_positive",
            ),
        ]

    def __str__(self):
        return f"{self.reservation.reservation_id} · {self.room or self.position}"


class ReservationFolio(models.Model):
    """Financial folio attached either to one room plan or to a reservation master."""

    class Kind(models.TextChoices):
        ROOM = "room", _("ODA")
        MASTER = "master", _("MASTER")

    reservation = models.ForeignKey(
        Reservation, on_delete=models.PROTECT, related_name="folios",
    )
    room_plan = models.ForeignKey(
        ReservationRoomPlan, on_delete=models.PROTECT,
        related_name="folios", null=True, blank=True,
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    agency = models.CharField(_("Acente"), max_length=100, blank=True)
    folio_number = models.CharField(max_length=8, unique=True, blank=True)
    is_open = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["reservation_id", "kind", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["reservation"],
                condition=models.Q(kind="master"),
                name="one_master_folio_per_reservation",
            ),
            models.UniqueConstraint(
                fields=["room_plan"],
                condition=models.Q(kind="room", room_plan__isnull=False),
                name="one_room_folio_per_room_plan",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind="room", room_plan__isnull=False)
                    | models.Q(kind="master", room_plan__isnull=True)
                ),
                name="reservation_folio_kind_room_plan",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.folio_number:
            for _ in range(200):
                candidate = f"{secrets.randbelow(90000) + 10000:05d}-01"
                if not type(self).objects.filter(folio_number=candidate).exists():
                    self.folio_number = candidate
                    break
            else:
                raise RuntimeError("Unique folio number could not be allocated.")
        super().save(*args, **kwargs)

    def __str__(self):
        suffix = "MASTER" if self.kind == self.Kind.MASTER else f"ODA {self.room_plan_id}"
        return f"{self.folio_number} · {self.reservation.reservation_id} · {suffix}"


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


class ReservationGuestDraft(models.Model):
    room_plan = models.ForeignKey(
        ReservationRoomPlan, on_delete=models.CASCADE, related_name="guest_drafts",
    )
    slot_number = models.PositiveSmallIntegerField()
    first_name = models.CharField(_("Ad"), max_length=100, blank=True)
    last_name = models.CharField(_("Soyad"), max_length=100, blank=True)
    vehicle_plate = models.CharField(_("Araç Plaka"), max_length=30, blank=True)
    check_in_date = models.DateField(_("Kişisel Check-in tarihi"), null=True, blank=True)
    check_out_date = models.DateField(_("Planlanan kişisel Check-out tarihi"), null=True, blank=True)

    def save(self, *args, **kwargs):
        self.first_name = self.first_name.upper()
        self.last_name = self.last_name.upper()
        super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room_plan", "slot_number"], name="one_room_guest_draft_slot"),
            models.CheckConstraint(condition=models.Q(slot_number__gte=1), name="room_guest_draft_slot_positive"),
        ]


class ReservationRoomTypePlan(models.Model):
    reservation = models.ForeignKey(
        Reservation, on_delete=models.CASCADE, related_name="room_type_plans",
    )
    position = models.PositiveSmallIntegerField()
    room_type = models.CharField(_("Oda tipi"), max_length=30)
    room_count = models.PositiveSmallIntegerField(_("Oda adedi"), default=1)
    guest_count = models.PositiveSmallIntegerField(_("Kişi adedi"), default=1)
    price = models.DecimalField(_("Gecelik fiyat"), max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(_("Para birimi"), max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    channel_room_type = models.CharField(_("Kanal oda tipi"), max_length=30, blank=True)
    daily_rate_enabled = models.BooleanField(_("Günlük fiyat var"), default=False)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["reservation", "position"],
                name="one_reservation_room_type_plan_position",
            ),
            models.CheckConstraint(
                condition=models.Q(position__gte=1),
                name="reservation_room_type_plan_position_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(room_count__gte=1),
                name="reservation_room_type_plan_room_count_positive",
            ),
        ]


class ReservationNightlyRate(models.Model):
    reservation = models.ForeignKey(
        Reservation, on_delete=models.CASCADE, related_name="nightly_rates",
    )
    room_type_plan = models.ForeignKey(
        ReservationRoomTypePlan, on_delete=models.CASCADE,
        related_name="nightly_rates", null=True, blank=True,
    )
    service_date = models.DateField(_("Konaklama gecesi"))
    amount = models.DecimalField(_("Gecelik ücret"), max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(_("Para birimi"), max_length=3, choices=CURRENCY_CHOICES, blank=True)
    is_free = models.BooleanField(_("Ücretsiz"), default=False)

    class Meta:
        ordering = ["service_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["reservation", "service_date"],
                condition=models.Q(room_type_plan__isnull=True),
                name="one_reservation_rate_per_night",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0) | models.Q(is_free=True, amount=0),
                name="reservation_nightly_rate_positive",
            ),
            models.UniqueConstraint(
                fields=["room_type_plan", "service_date"],
                condition=models.Q(room_type_plan__isnull=False),
                name="one_room_type_plan_rate_per_night",
            ),
        ]


class Customer(models.Model):
    first_name = models.CharField(_("Müşteri Adı"), max_length=100)
    last_name = models.CharField(_("Müşteri Soyadı"), max_length=100)
    credit_type = models.CharField(_("Kredi Tipi"), max_length=20, choices=Reservation.CreditType.choices, blank=True, default=Reservation.CreditType.STANDARD)
    credit_description = models.TextField(_("Kredi Tip Açıklama"), blank=True)
    document_type = models.CharField(_("Kimlik Tipi"), max_length=50, default="Pasaport")
    nationality = models.CharField(_("Ülkesi"), max_length=100, blank=True)
    document_number = models.CharField(_("Kimlik Numarası"), max_length=50, blank=True)
    language = models.CharField(_("Dili"), max_length=30, blank=True)
    title = models.CharField(_("Ünvanı"), max_length=50, blank=True)
    vip = models.CharField(_("Vip Sıralaması"), max_length=1, blank=True)
    currency = models.CharField(_("Döviz Tipi"), max_length=3, blank=True)
    wedding_date = models.DateField(_("Evlilik Tarihi"), null=True, blank=True)
    notification_type = models.CharField(_("Bilgilendirme Tipi"), max_length=30, blank=True)
    accepts_email = models.BooleanField(_("Email Kabul Ediyor"), default=False)
    email = models.EmailField(_("Email Adres"), blank=True)
    phone = models.CharField(_("Tel"), max_length=40, blank=True)
    tax_office = models.CharField(_("Vergi Dairesi"), max_length=100, blank=True)
    tax_number = models.CharField(_("Vergi No"), max_length=50, blank=True)
    vehicle_plate = models.CharField(_("Araç Plaka"), max_length=30, blank=True)
    occupation = models.CharField(_("Meslek"), max_length=100, blank=True)
    integration_code = models.CharField(_("Entegrasyon Kod"), max_length=100, blank=True)
    turkish_identity_number = models.CharField(_("TC Kimlik No"), max_length=11, blank=True)
    gender = models.CharField(_("Cinsiyeti"), max_length=50, default="Erkek")
    father_name = models.CharField(_("Baba Adı"), max_length=100, blank=True)
    mother_name = models.CharField(_("Anne Adı"), max_length=100, blank=True)
    birthplace = models.CharField(_("Doğum Yeri"), max_length=100, blank=True)
    birth_date = models.DateField(_("Doğum Tarihi"), null=True, blank=True)
    marital_status = models.CharField(_("Medeni Hali"), max_length=50, default="Bekar")
    blood_type = models.CharField(_("Kan Grubu"), max_length=10, blank=True)
    registry_province = models.CharField(_("Nüfus Kayıt İl"), max_length=100, blank=True)
    registry_district = models.CharField(_("Nüfus Kayıt İlçe"), max_length=100, blank=True)
    registry_village = models.CharField(_("Nüfus Mahalle/Köy"), max_length=100, blank=True)
    volume_number = models.CharField(_("Cilt No"), max_length=50, blank=True)
    family_number = models.CharField(_("Aile Sıra No"), max_length=50, blank=True)
    sequence_number = models.CharField(_("Sıra No"), max_length=50, blank=True)
    issued_date = models.DateField(_("Veriliş Tarihi"), null=True, blank=True)
    issued_place = models.CharField(_("Verildiği Yer"), max_length=100, blank=True)
    residence_address = models.CharField(_("İkamet Adresi"), max_length=255, blank=True)
    city = models.CharField(_("İl"), max_length=100, blank=True)
    district = models.CharField(_("İlçe"), max_length=100, blank=True)
    residence_country = models.CharField(_("Ülke"), max_length=100, blank=True)
    source = models.CharField(_("Müşteri Sob"), max_length=100, blank=True)
    description = models.CharField(_("Açıklama"), max_length=255, blank=True)
    discount_percent = models.DecimalField(_("İndirim Yüzde"), max_digits=5, decimal_places=2, default=Decimal("0"))
    is_member = models.BooleanField(_("Üyelik Var Mı"), default=False)
    kvkk = models.BooleanField(_("KVKK"), default=False)
    is_regular = models.BooleanField(_("Sürekli Müşteri"), default=False)
    accepts_phone = models.BooleanField(_("Telefon Kabul"), default=False)
    accepts_promotions = models.BooleanField(_("Promosyon Kabul"), default=False)

    class Meta:
        ordering = ["last_name", "first_name", "pk"]

    def save(self, *args, **kwargs):
        self.first_name = self.first_name.upper()
        self.last_name = self.last_name.upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.first_name} {self.last_name}"


class CustomerPhoto(models.Model):
    customer = models.OneToOneField(Customer, on_delete=models.CASCADE, related_name="photo")
    image = models.BinaryField()
    content_type = models.CharField(max_length=20)


class Guest(models.Model):
    class Citizenship(models.TextChoices):
        TURKISH = "TR", _("T.C. vatandaşı")
        FOREIGN = "OTHER", _("Yabancı")

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="guests")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="stays", null=True, blank=True)
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="guest_stays", null=True, blank=True)
    room_plan = models.ForeignKey(
        ReservationRoomPlan, on_delete=models.SET_NULL, related_name="guests",
        null=True, blank=True,
    )
    citizenship = models.CharField(_("Vatandaşlık durumu"), max_length=5, choices=Citizenship.choices, blank=True)
    nationality = models.CharField(_("Uyruk"), max_length=100, blank=True)
    turkish_identity_number = models.CharField(_("T.C. kimlik numarası"), max_length=11, blank=True)
    document_number = models.CharField(_("Kimlik / pasaport numarası"), max_length=50, blank=True)
    document_type = models.CharField(_("Kimlik tipi"), max_length=50, blank=True)
    title = models.CharField(_("Ünvan"), max_length=50, blank=True)
    last_name = models.CharField(_("Soyad"), max_length=100)
    first_name = models.CharField(_("Ad"), max_length=100)
    birth_date = models.DateField(_("Doğum tarihi"), null=True, blank=True)
    marital_status = models.CharField(_("Medeni hal"), max_length=50, blank=True)
    gender = models.CharField(_("Cinsiyet"), max_length=50, blank=True)
    residence_address = models.CharField(_("İkamet adresi"), max_length=255, blank=True)
    birthplace = models.CharField(_("Doğum yeri"), max_length=100, blank=True)
    check_in_date = models.DateField(_("Kişisel Check-in tarihi"), null=True, blank=True)
    check_out_date = models.DateField(_("Kişisel Check-out tarihi"), null=True, blank=True)
    checked_out_at = models.DateTimeField(_("Kişisel çıkış işlem zamanı"), null=True, blank=True)
    vehicle_plate = models.CharField(_("Araç Plaka"), max_length=30, blank=True, null=True)
    registry_province = models.CharField(_("Nüfus ili"), max_length=100, blank=True)
    registry_district = models.CharField(_("Nüfus ilçesi"), max_length=100, blank=True)
    created_at = models.DateTimeField(_("Oluşturulma zamanı"), auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name = "misafir"
        verbose_name_plural = "misafirler"

    def save(self, *args, **kwargs):
        self.first_name = self.first_name.upper()
        self.last_name = self.last_name.upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.first_name} {self.last_name}"


class RoomPayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", _("Nakit")
        CARD = "card", _("Kredi Kartı")
        BANK = "bank", _("Banka Havale")

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="payments")
    room_plan = models.ForeignKey(
        ReservationRoomPlan, on_delete=models.PROTECT, related_name="payments",
        null=True, blank=True,
    )
    business_date = models.DateField(_("İş günü"))
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="room_payments")
    document_number = models.CharField(_("Belge numarası"), max_length=50, blank=True)
    method = models.CharField(_("Ödeme türü"), max_length=10, choices=Method.choices)
    currency = models.CharField(_("Döviz"), max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(_("Birim fiyat"), max_digits=20, decimal_places=8)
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
                    models.Q(exchange_rate__gt=0)
                    & models.Q(discount_percent__gte=0)
                    & models.Q(discount_percent__lt=100)
                    & (
                        models.Q(amount__gt=0, total_currency__gt=0, total_try__gt=0)
                        | models.Q(amount__lt=0, total_currency__lt=0, total_try__lt=0)
                    )
                ),
                name="room_payment_valid_amount_rate",
            ),
        ]
        verbose_name = "oda ödemesi"
        verbose_name_plural = "oda ödemeleri"

    def __str__(self):
        room = self.reservation.room.number if self.reservation.room else "Oda atanmamış"
        return f"{room} · {self.total_currency} {self.currency}"


class ManualPosting(models.Model):
    class Account(models.TextChoices):
        ACCOMMODATION = "001", _("Konaklama Bedeli / Accommodation")
        EXTRA_ROOM = "002", _("Extra Room / Ekstra Oda")
        NO_SHOW = "003", "No Show"
        DAY_USE = "005", _("Day Use / Günlük Kullanım")
        ROOM_FREE = "008", _("Room Free / Ücretsiz Oda")
        ROOM_DISCOUNT = "009", _("Room Discount / Oda İskonto")
        CURRENCY_DIFFERENCE = "010", _("Currency Differences / Kur Farkı")
        TELEPHONE = "011", _("Telephone / Telefon")
        MISCELLANEOUS = "035", _("Miscellaneous / Muhtelif")
        BREAKFAST = "040", _("Breakfast / Kahvaltı")
        LUNCH = "041", _("Lunch / Öğle Yemeği")
        DINNER = "042", _("Dinner / Akşam Yemeği")
        RESTAURANT = "051", _("Restaurant / Restorant")
        RESTAURANT_ALCOHOL = "052", _("Restaurant Alk. İçecek")
        RESTAURANT_DRINK = "053", _("Restaurant İçecek")
        LAMP = "055", "OSRAM 5W GU 10 LED SPOT"
        TRANSFER = "079", "Transfer"
        MINIBAR = "081", "Minibar"
        MINIBAR_ALCOHOL = "082", _("Minibar Alk. İçecek")
        MINIBAR_FOOD = "083", _("Minibar Yiyecek")
        PAID_OUT = "099", "Paid Out"

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="manual_postings")
    room_plan = models.ForeignKey(
        ReservationRoomPlan, on_delete=models.PROTECT, related_name="manual_postings",
        null=True, blank=True,
    )
    business_date = models.DateField(_("İş günü"))
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="manual_postings")
    document_number = models.CharField(_("Belge numarası"), max_length=50, blank=True)
    account = models.CharField(_("Hesap Ad"), max_length=3, choices=Account.choices)
    currency = models.CharField(_("Döviz"), max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(_("Birim fiyat"), max_digits=20, decimal_places=8)
    exchange_rate = models.DecimalField(_("Kur"), max_digits=12, decimal_places=6)
    exchange_rate_date = models.DateField(_("Kur tarihi"), null=True, blank=True)
    discount_percent = models.DecimalField(_("İskonto oranı"), max_digits=5, decimal_places=2, default=0)
    total_currency = models.DecimalField(_("Toplam döviz"), max_digits=14, decimal_places=2)
    total_try = models.DecimalField(_("Posting tutarı"), max_digits=14, decimal_places=2)
    description = models.CharField(_("Açıklama"), max_length=500, blank=True)
    created_at = models.DateTimeField(_("İşlem zamanı"), auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(exchange_rate__gt=0)
                    & models.Q(discount_percent__gte=0) & models.Q(discount_percent__lte=100)
                    & (
                        models.Q(amount__gt=0, total_currency__gte=0, total_try__gte=0)
                        | models.Q(amount__lt=0, total_currency__lte=0, total_try__lte=0)
                    )
                ),
                name="manual_posting_valid_amount_rate",
            ),
        ]


class DeskFolio(models.Model):
    class Kind(models.TextChoices):
        CASH = "cash", _("Peşin Folyo")
        TELEPHONE = "telephone", _("Telefon Folyo")
        CUSTOM = "custom", _("Desk Folyo")

    business_date = models.DateField(_("İş günü"))
    kind = models.CharField(max_length=12, choices=Kind.choices)
    number = models.CharField(max_length=4)
    description = models.CharField(max_length=100)
    opening_date = models.DateField(null=True, blank=True)
    closing_date = models.DateField(null=True, blank=True)
    agency = models.CharField(max_length=100, blank=True)
    customer = models.ForeignKey("Customer", on_delete=models.SET_NULL, null=True, blank=True, related_name="desk_folios")
    branch = models.CharField(max_length=30, blank=True)
    payment_type = models.CharField(max_length=20, blank=True)
    credit_type = models.CharField(max_length=20, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    notes = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["kind", "number"]
        constraints = [
            models.UniqueConstraint(fields=["business_date", "number"], name="one_desk_folio_number_per_day"),
        ]


class DeskFolioMovement(models.Model):
    class Direction(models.TextChoices):
        DEBIT = "debit", _("Borç")
        CREDIT = "credit", _("Alacak")

    folio = models.ForeignKey(DeskFolio, on_delete=models.PROTECT, related_name="movements")
    direction = models.CharField(max_length=6, choices=Direction.choices)
    account = models.CharField(max_length=100, blank=True)
    description = models.CharField(max_length=500, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="desk_folio_movement_positive_amount"),
        ]


class BusinessDay(models.Model):
    date = models.DateField(_("Açık gün sonu tarihi"))


class NightAudit(models.Model):
    date = models.DateField(_("Gün sonu tarihi"), unique=True)
    completed_at = models.DateTimeField(auto_now_add=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class NightAuditPosting(models.Model):
    audit = models.ForeignKey(NightAudit, on_delete=models.PROTECT, related_name="postings")
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="audit_postings")
    room_type_plan = models.ForeignKey(
        ReservationRoomTypePlan, on_delete=models.PROTECT,
        related_name="audit_postings", null=True, blank=True,
    )
    room_plan = models.ForeignKey(
        ReservationRoomPlan, on_delete=models.PROTECT, related_name="audit_postings",
        null=True, blank=True,
    )
    room_count = models.PositiveSmallIntegerField(default=1)
    room_number = models.CharField(max_length=10)
    guest_name = models.CharField(max_length=201)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    exchange_rate = models.DecimalField(max_digits=12, decimal_places=6)
    exchange_rate_date = models.DateField(null=True, blank=True)
    total_try = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["audit", "reservation"],
                condition=models.Q(room_type_plan__isnull=True, room_plan__isnull=True),
                name="one_posting_per_audit_reservation",
            ),
            models.UniqueConstraint(
                fields=["audit", "room_type_plan"],
                condition=models.Q(room_type_plan__isnull=False, room_plan__isnull=True),
                name="one_posting_per_audit_room_type_plan",
            ),
            models.UniqueConstraint(
                fields=["audit", "room_plan"],
                condition=models.Q(room_plan__isnull=False),
                name="one_posting_per_audit_room_plan",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0, exchange_rate__gt=0, total_try__gt=0),
                name="audit_posting_positive_values",
            ),
        ]


class FolioMovementTransfer(models.Model):
    """Append-only allocation of an original room movement to a reservation MASTER."""

    master_folio = models.ForeignKey(
        ReservationFolio, on_delete=models.PROTECT, related_name="transfers",
    )
    source_room_plan = models.ForeignKey(
        ReservationRoomPlan, on_delete=models.PROTECT, related_name="folio_transfers",
    )
    payment = models.ForeignKey(
        RoomPayment, on_delete=models.PROTECT, null=True, blank=True,
        related_name="folio_transfers",
    )
    manual_posting = models.ForeignKey(
        ManualPosting, on_delete=models.PROTECT, null=True, blank=True,
        related_name="folio_transfers",
    )
    audit_posting = models.ForeignKey(
        NightAuditPosting, on_delete=models.PROTECT, null=True, blank=True,
        related_name="folio_transfers",
    )
    # Positive postings are debits; payments are stored as negative allocations.
    amount_try = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="folio_movement_transfers",
    )

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["payment"], condition=models.Q(payment__isnull=False),
                name="one_master_transfer_per_payment",
            ),
            models.UniqueConstraint(
                fields=["manual_posting"], condition=models.Q(manual_posting__isnull=False),
                name="one_master_transfer_per_manual_posting",
            ),
            models.UniqueConstraint(
                fields=["audit_posting"], condition=models.Q(audit_posting__isnull=False),
                name="one_master_transfer_per_audit_posting",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(payment__isnull=False, manual_posting__isnull=True, audit_posting__isnull=True)
                    | models.Q(payment__isnull=True, manual_posting__isnull=False, audit_posting__isnull=True)
                    | models.Q(payment__isnull=True, manual_posting__isnull=True, audit_posting__isnull=False)
                ),
                name="folio_transfer_exactly_one_source",
            ),
        ]


class ReservationActivityLog(models.Model):
    """Append-only operational history for reservation and room activity."""

    reservation = models.ForeignKey(
        Reservation, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="activity_logs",
    )
    reservation_number = models.CharField(max_length=30, blank=True, db_index=True)
    room = models.ForeignKey(
        Room, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="activity_logs",
    )
    room_number = models.CharField(max_length=10, blank=True, db_index=True)
    activity_code = models.CharField(max_length=60, db_index=True)
    description = models.TextField(blank=True)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    reason = models.TextField(blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="reservation_activity_logs",
    )
    username = models.CharField(max_length=150, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["reservation_number", "created_at"], name="activity_res_date_idx"),
            models.Index(fields=["room_number", "created_at"], name="activity_room_date_idx"),
            models.Index(fields=["activity_code", "created_at"], name="activity_code_date_idx"),
        ]
        verbose_name = "rezervasyon işlem kaydı"
        verbose_name_plural = "rezervasyon işlem kayıtları"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("İşlem kayıtları değiştirilemez; yeni kayıt oluşturun.")
        if self.user_id and not self.username:
            self.username = self.user.get_username()
        if self.reservation_id and not self.reservation_number:
            self.reservation_number = self.reservation.reservation_id
        if self.room_id and not self.room_number:
            self.room_number = self.room.number
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("İşlem kayıtları silinemez.")


class WorkOrder(models.Model):
    class ServiceStatus(models.TextChoices):
        OOO = "O.O.O", "O.O.O"
        OOS = "O.O.S", "O.O.S"

    class WorkType(models.TextChoices):
        REPAIR = "Oda Tamirat", "Oda Tamirat"
        CLEANING = "Oda Temizlik", "Oda Temizlik"
        FOOD_SERVICE = "Yemek Servis", "Yemek Servis"

    class Priority(models.TextChoices):
        LOW = "Düşük", "Düşük"
        NORMAL = "Normal", "Normal"
        IMPORTANT = "Önemli", "Önemli"
        URGENT = "Acil", "Acil"

    class Department(models.TextChoices):
        HOUSEKEEPING = "Housekeeping", "Housekeeping"
        TECHNICAL = "Teknik Servis", "Teknik Servis"

    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="work_orders")
    service_status = models.CharField(max_length=10, choices=ServiceStatus.choices, default=ServiceStatus.OOO)
    work_type = models.CharField(max_length=40, choices=WorkType.choices, blank=True)
    priority = models.CharField(max_length=20, choices=Priority.choices, default=Priority.NORMAL)
    department = models.CharField(max_length=30, choices=Department.choices, blank=True)
    document_number = models.CharField(max_length=40, blank=True, db_index=True)
    description = models.TextField(blank=True)
    reported_by = models.CharField(max_length=150, blank=True)
    reported_at = models.DateField(default=timezone.localdate)
    technician = models.CharField(max_length=150, blank=True)
    action_taken = models.TextField(blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "iş emri"
        verbose_name_plural = "iş emirleri"

    def __str__(self):
        return f"#{self.pk} · {self.room.number} · {self.service_status}"


class WorkOrderAttachment(models.Model):
    work_order = models.ForeignKey(WorkOrder, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="work-orders/%Y/%m/")
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.file and not self.original_name:
            self.original_name = self.file.name.rsplit("/", 1)[-1]
        super().save(*args, **kwargs)


class CashVoucher(models.Model):
    class OperationType(models.TextChoices):
        CASH = "cash", _("Kasa İşlemi")
        EXCHANGE_BUY = "exchange_buy", _("Döviz Alış")
        EXCHANGE_SELL = "exchange_sell", _("Döviz Satış")

    class Direction(models.TextChoices):
        IN = "in", _("Giriş")
        OUT = "out", _("Çıkış")

    business_date = models.DateField(_("İş günü"))
    operation_type = models.CharField(
        _("İşlem tipi"), max_length=16, choices=OperationType.choices, default=OperationType.CASH,
    )
    direction = models.CharField(_("Giriş / Çıkış"), max_length=3, choices=Direction.choices)
    currency = models.CharField(_("Döviz"), max_length=3, choices=CURRENCY_CHOICES, default="TRY")
    amount = models.DecimalField(_("Tutar"), max_digits=14, decimal_places=2)
    exchange_rate = models.DecimalField(_("Kur"), max_digits=12, decimal_places=6, default=1)
    total_try = models.DecimalField(_("TL tutarı"), max_digits=14, decimal_places=2)
    document_number = models.CharField(_("Belge No"), max_length=50, blank=True)
    description = models.CharField(_("Açıklama"), max_length=500, blank=True)
    group_name = models.CharField(_("Grup"), max_length=100, blank=True)
    account_name = models.CharField(_("Hesap Adı"), max_length=150, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_vouchers")
    created_at = models.DateTimeField(_("Kayıt zamanı"), auto_now_add=True)

    class Meta:
        ordering = ["-business_date", "-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0) & models.Q(exchange_rate__gt=0) & models.Q(total_try__gt=0),
                name="cash_voucher_positive_amount_rate",
            ),
        ]

    def __str__(self):
        return f"{self.business_date} · {self.direction} · {self.amount} {self.currency}"


class BackupConfiguration(models.Model):
    """Persistent, non-secret backup policy and destination configuration."""
    class Destination(models.TextChoices):
        DATABASE_STAGING = "database_staging", _("Mevcut PostgreSQL alanı (geçici)")
        PRIVATE_OBJECT_STORAGE = "private_object_storage", _("Özel bulut depolama")
        COMPANY_SFTP = "company_sftp", _("Firma sunucusu (SFTP)")
        BOTH_EXTERNAL = "both_external", _("Bulut ve firma sunucusu")

    enabled = models.BooleanField(_("Yedekleme etkin"), default=False)
    destination = models.CharField(
        _("Yedek hedefi"), max_length=32, choices=Destination.choices,
        default=Destination.DATABASE_STAGING,
    )
    retention_days = models.PositiveSmallIntegerField(_("Saklama süresi (gün)"), default=30)
    schedule = models.CharField(_("Plan"), max_length=80, default="Günlük")
    destination_label = models.CharField(_("Hedef açıklaması"), max_length=160, blank=True)
    company_server_host = models.CharField(_("Firma sunucusu adresi"), max_length=255, blank=True)
    company_server_username = models.CharField(_("SFTP kullanıcı adı"), max_length=128, blank=True)
    secret_reference = models.CharField(
        _("Gizli anahtar referansı"), max_length=160, blank=True,
        help_text=_("Parola veya anahtarın kendisi değil; sunucu ortamındaki secret değişkeninin adı."),
    )
    updated_at = models.DateTimeField(_("Son güncelleme"), auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="updated_backup_configurations",
    )

    class Meta:
        verbose_name = _("Yedekleme yapılandırması")
        verbose_name_plural = _("Yedekleme yapılandırması")

    def __str__(self):
        return f"{self.get_destination_display()} · {'Etkin' if self.enabled else 'Hazırlanıyor'}"


class BackupRecord(models.Model):
    """Durable audit metadata for backup jobs; archive bytes are stored separately."""
    class Status(models.TextChoices):
        RUNNING = "running", _("Devam ediyor")
        SUCCEEDED = "succeeded", _("Başarılı")
        FAILED = "failed", _("Başarısız")
        RESTORE_TESTED = "restore_tested", _("Geri yükleme test edildi")

    created_at = models.DateTimeField(_("Başlangıç"), default=timezone.now, db_index=True)
    completed_at = models.DateTimeField(_("Tamamlanma"), null=True, blank=True)
    status = models.CharField(_("Durum"), max_length=20, choices=Status.choices, default=Status.RUNNING, db_index=True)
    destination_label = models.CharField(_("Hedef"), max_length=160, blank=True)
    archive_name = models.CharField(_("Arşiv dosyası"), max_length=255, blank=True)
    archive_size_bytes = models.PositiveBigIntegerField(_("Boyut (bayt)"), null=True, blank=True)
    sha256 = models.CharField(_("SHA-256"), max_length=64, blank=True)
    encrypted = models.BooleanField(_("Şifreli"), default=False)
    storage_object_key = models.CharField(_("Depolama nesne anahtarı"), max_length=512, blank=True)
    restore_tested_at = models.DateTimeField(_("Son geri yükleme testi"), null=True, blank=True)
    error_code = models.CharField(_("Hata kodu"), max_length=80, blank=True)
    error_summary = models.TextField(_("Hata özeti"), blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="created_backup_records",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("Veritabanı yedeği")
        verbose_name_plural = _("Veritabanı yedekleri")

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} · {self.get_status_display()}"


class UserLayoutPreference(models.Model):
    """Per-user layout settings stored in the currently selected hotel database."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hotel_layout_preferences",
    )
    screen = models.CharField(max_length=80)
    layout = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "screen"],
                name="unique_user_hotel_screen_layout",
            ),
        ]
