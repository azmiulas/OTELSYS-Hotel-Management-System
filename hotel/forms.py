import gettext
import json
from datetime import time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pycountry
from PIL import Image, UnidentifiedImageError
from django import forms
from django.contrib.auth import get_user_model
from django.core import signing
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import format_lazy
from django.utils.translation import get_language, gettext_lazy as _

from .models import (
    CURRENCY_CHOICES, CashVoucher, Customer, Guest, ManualPosting, Reservation, Room, RoomDateLock, RoomPayment, RoomTypeRate,
)
from .night_audit import current_business_day
from .room_inventory import tariff_total


class CashDateForm(forms.Form):
    date = forms.DateField(
        label=_("Tarih"),
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": _("Tarih seçin."), "invalid": _("Geçerli bir tarih seçin.")},
    )
    user = forms.ModelChoiceField(
        label=_("Kullanıcı"),
        queryset=get_user_model().objects.none(),
        required=False,
        empty_label=_("Tüm kullanıcılar"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = get_user_model().objects.filter(
            room_payments__isnull=False
        ).distinct().order_by("username")


class HousekeepingReportForm(forms.Form):
    date = forms.DateField(
        label=_("Tarih"),
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": _("Tarih seçin."), "invalid": _("Geçerli bir tarih seçin.")},
    )
    room_type = forms.ChoiceField(label=_("Oda Tipi"), required=False)
    block = forms.ChoiceField(label=_("Oda Blok"), required=False)
    floor = forms.ChoiceField(label=_("Oda Kat"), required=False)
    room_status = forms.ChoiceField(
        label=_("Oda Durum"),
        required=False,
        choices=[("", _("Tümü")), *Room.HousekeepingStatus.choices],
    )
    occupancy = forms.ChoiceField(
        label=_("Dolu/Boş"),
        required=False,
        choices=[
            ("", _("Tümü")),
            ("occupied", _("Dolu")),
            ("vacant", _("Boş")),
        ],
    )
    checkout_status = forms.ChoiceField(
        label=_("Çıkış Durum"),
        required=False,
        choices=[
            ("", _("Tümü")),
            ("arrivals", _("Giriş yapacaklar")),
            ("departures", _("Çıkış yapacaklar")),
            ("in_house", _("Konaklayanlar")),
        ],
    )
    reservation_status = forms.ChoiceField(
        label=_("Durum"),
        required=False,
        choices=[("", _("Tümü")), *Reservation.Status.choices],
    )

    def __init__(self, *args, room_types=(), blocks=(), floors=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["room_type"].choices = [("", _("Tümü")), *((value, value) for value in room_types)]
        self.fields["block"].choices = [("", _("Tümü")), *((value, value) for value in blocks)]
        self.fields["floor"].choices = [("", _("Tümü")), *((value, value) for value in floors)]


class ReservationPlanDateForm(forms.Form):
    start = forms.DateField(
        label=_("Başlama Tarihi"),
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": _("Tarih seçin."), "invalid": _("Geçerli bir tarih seçin.")},
    )
    end = forms.DateField(
        label=_("Bitiş Tarihi"),
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": _("Tarih seçin."), "invalid": _("Geçerli bir tarih seçin.")},
    )

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if start and end:
            if end < start:
                raise forms.ValidationError(_("Bitiş tarihi başlangıç tarihinden önce olamaz."))
            if (end - start).days > 92:
                raise forms.ValidationError(_("En fazla 93 günlük tarih aralığı seçin."))
        return data


class AuditReservationForm(forms.Form):
    check_out = forms.DateField(
        label=_("Çıkış tarihi"),
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def __init__(self, *args, reservation, **kwargs):
        super().__init__(*args, **kwargs)
        self.reservation = reservation

    def clean_check_out(self):
        check_out = self.cleaned_data["check_out"]
        if check_out <= self.reservation.check_in:
            raise forms.ValidationError(_("Çıkış tarihi giriş tarihinden sonra olmalıdır."))
        if check_out < self.reservation.check_out:
            raise forms.ValidationError(_("Bu ekranda çıkış tarihi yalnızca uzatılabilir."))
        room_ids = [room.pk for room in self.reservation.assigned_rooms]
        if Reservation.objects.filter(
            Q(room_id__in=room_ids) | Q(additional_room_assignments__room_id__in=room_ids),
            check_in__lt=check_out,
            check_out__gte=self.reservation.check_in,
        ).exclude(pk=self.reservation.pk).exclude(
            status__in=[Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED]
        ).distinct().exists():
            raise forms.ValidationError(_("Bu tarihlerde oda için başka bir aktif rezervasyon var."))
        return check_out


class FolioExtendStayForm(AuditReservationForm):
    def __init__(self, *args, business_date, **kwargs):
        super().__init__(*args, **kwargs)
        self.business_date = business_date
        earliest = max(self.reservation.check_out, business_date) + timedelta(days=1)
        self.fields["check_out"].widget.attrs["min"] = earliest.isoformat()

    def clean_check_out(self):
        # MASTER stay dates are independent of room-plan status and room availability.
        check_out = self.cleaned_data["check_out"]
        if check_out <= self.reservation.check_in:
            raise forms.ValidationError(_("Çıkış tarihi giriş tarihinden sonra olmalıdır."))
        if check_out <= max(self.reservation.check_out, self.business_date):
            raise forms.ValidationError(
                _("Yeni çıkış tarihi mevcut çıkış tarihinden ve iş gününden sonra olmalıdır.")
            )
        return check_out


class OpeningBalanceForm(forms.Form):
    balance = forms.DecimalField(
        label=_("Başlangıç bakiyesi (TL)"), max_digits=14, decimal_places=2,
        help_text=_("İlk günün ücreti eklenmeden önceki bakiye; geçmiş ödemeler dahil."),
        widget=forms.NumberInput(attrs={"step": "0.01"}),
    )


class FolioManualPriceForm(forms.Form):
    price = forms.DecimalField(
        label=_("Geçerli Fiyat"), max_digits=10, decimal_places=2,
        min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
    )
    currency = forms.ChoiceField(label=_("Döviz"), choices=CURRENCY_CHOICES)
    exchange_rate_type = forms.ChoiceField(
        label=_("Kur Tipi"), choices=Reservation.ExchangeRateType.choices,
        initial=Reservation.ExchangeRateType.ARRIVAL,
    )
    fixed_rate = forms.DecimalField(
        label=_("Sabit Kur Değer"), max_digits=12, decimal_places=6,
        min_value=Decimal("0.000001"), required=False,
        widget=forms.NumberInput(attrs={"min": "0.000001", "step": "0.000001"}),
    )

    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get("exchange_rate_type") == Reservation.ExchangeRateType.FIXED
            and not cleaned_data.get("fixed_rate")
        ):
            self.add_error("fixed_rate", _("Sabit kur için kur değeri girin."))
        return cleaned_data


class FolioInvoiceForm(forms.Form):
    class Layout(models.TextChoices):
        CUMULATIVE = "cumulative", _("Kümülatif")
        INCOME_CUMULATIVE = "income_cumulative", _("Gelir Kümülatif")
        VAT_EXEMPT = "vat_exempt", _("KDV Hariç")
        ACCOMMODATION_SEPARATE = "accommodation_separate", _("Konaklama Ayrı")
        AGENCY = "agency", _("Acente")
        BREAKDOWN = "breakdown", _("Breakdown")
        ALL_INCLUSIVE = "all_inclusive", _("Herşey Dahil")

    bill_to_guest = forms.ChoiceField(label=_("Misafir"), required=False)
    invoice_date = forms.DateField(
        label=_("Tarih"),
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    agency = forms.CharField(label=_("Acente"), required=False, max_length=100)
    customer_name = forms.CharField(label=_("Müşteri"), max_length=201)
    tax_office = forms.CharField(label=_("Vergi Dairesi"), required=False, max_length=100)
    tax_number = forms.CharField(label=_("Vergi No"), required=False, max_length=50)
    address = forms.CharField(
        label=_("Adres"), required=False, max_length=255,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    postal_address = forms.CharField(
        label=_("Fatura Posta Adresi"), required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    description = forms.CharField(
        label=_("Açıklama"), required=False, max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    email = forms.EmailField(label=_("Email"), required=False)
    layout = forms.ChoiceField(
        label=_("Fatura düzeni"), choices=Layout.choices,
        initial=Layout.INCOME_CUMULATIVE,
        widget=forms.RadioSelect,
    )

    def __init__(self, *args, guests=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.guests = {str(guest.pk): guest for guest in guests}
        self.fields["bill_to_guest"].choices = [("", _("Rezervasyon sahibi"))] + [
            (str(guest.pk), f"{guest.first_name} {guest.last_name}".strip())
            for guest in guests
        ]


class RoomPaymentForm(forms.Form):
    zero_total_message = _("İskonto sonrası tahsilat tutarı sıfır olamaz.")
    missing_rate_message = _("Güncel TCMB döviz alış kuru alınamadı; ödeme kaydedilmedi.")
    allow_zero_total = False
    document_number = forms.CharField(label=_("Belge No"), max_length=50, required=False)
    method = forms.ChoiceField(label=_("Hesap Adı"), choices=RoomPayment.Method.choices)
    amount = forms.DecimalField(
        label=_("Birim Fiyat"), max_digits=20, decimal_places=8,
        widget=forms.NumberInput(attrs={"step": "any", "inputmode": "decimal"}),
    )
    currency = forms.ChoiceField(label=_("Döviz"), choices=CURRENCY_CHOICES)
    exchange_rate = forms.DecimalField(
        label=_("Kur"), max_digits=12, decimal_places=6, min_value=Decimal("0.000001"),
        required=False, disabled=True,
        widget=forms.NumberInput(attrs={"min": "0.000001", "step": "0.000001"}),
        error_messages={"min_value": _("Kur sıfırdan büyük olmalıdır.")},
    )
    discount_percent = forms.DecimalField(
        label=_("İskonto Oranı"), max_digits=5, decimal_places=2,
        min_value=0, max_value=100, initial=0,
        widget=forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01"}),
    )
    description = forms.CharField(
        label=_("Açıklama"), max_length=500, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, reservation=None, room_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        if reservation and reservation.room_count > 1:
            plans = reservation.room_plans.select_related("room").order_by("position")
            self.room_plan_snapshot = {
                "reservation": reservation.pk,
                "rooms": list(plans.values_list("pk", "room_id", "position")),
            }
            self.fields["room_plan"] = forms.ModelChoiceField(
                label=_("Oda"), queryset=plans, required=True,
                empty_label=_("Oda seçin"),
            )
            self.fields["room_plan_snapshot"] = forms.CharField(
                widget=forms.HiddenInput(),
                initial=signing.dumps(self.room_plan_snapshot, salt="hotel.financial-room"),
            )
            if room_id:
                self.fields["room_plan"].initial = plans.filter(room_id=room_id).first()

    def clean(self):
        cleaned_data = super().clean()
        if "room_plan_snapshot" in self.errors:
            self.add_error(None, _("Oda bilgisi eksik; sayfayı yenileyip tekrar deneyin."))
        if "room_plan" in self.fields and cleaned_data.get("room_plan_snapshot"):
            try:
                submitted = signing.loads(
                    cleaned_data["room_plan_snapshot"], salt="hotel.financial-room", max_age=3600,
                )
            except signing.BadSignature:
                submitted = None
            expected = {
                "reservation": self.room_plan_snapshot["reservation"],
                "rooms": [list(row) for row in self.room_plan_snapshot["rooms"]],
            }
            if submitted != expected:
                self.add_error("room_plan", _("Oda atamaları değişti; sayfayı yenileyip tekrar deneyin."))
        amount = cleaned_data.get("amount")
        currency = cleaned_data.get("currency")
        exchange_rate = cleaned_data.get("exchange_rate")
        discount_percent = cleaned_data.get("discount_percent")
        if currency == "TRY" and exchange_rate not in (None, 1):
            self.add_error("exchange_rate", _("TL işlemlerinde kur 1 olmalıdır."))
        elif currency and currency != "TRY" and not exchange_rate:
            self.add_error("exchange_rate", self.missing_rate_message)
        if amount and discount_percent is not None:
            net = (amount * (100 - discount_percent) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if net == 0 and not self.allow_zero_total:
                self.add_error("discount_percent", self.zero_total_message)
        else:
            net = None
        if net is not None and exchange_rate:
            total_try = (net * exchange_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if abs(total_try) >= 1_000_000_000_000:
                self.add_error("exchange_rate", _("Hesaplanan TL tutarı izin verilen üst sınırı aşıyor."))
            elif net and total_try == 0:
                self.add_error("exchange_rate", _("Hesaplanan TL tutarı 0,01 TL'den az olamaz."))
        return cleaned_data


class ManualPostingForm(RoomPaymentForm):
    missing_rate_message = _("Güncel TCMB döviz alış kuru alınamadı; posting kaydedilmedi.")
    allow_zero_total = True
    account = forms.ChoiceField(
        label=_("Hesap Ad"),
        choices=[("", "---------")] + [
            (code, format_lazy("{} · {}", code, label)) for code, label in ManualPosting.Account.choices
        ],
    )
    method = None


class ReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = [
            "guest_first_name",
            "guest_last_name",
            "agency",
            "phone",
            "email",
            "parking_used",
            "room",
            "room_type",
            "room_count",
            "guest_count",
            "children_count",
            "board",
            "reservation_group",
            "price",
            "currency",
            "check_in",
            "check_out",
        ]
        widgets = {
            "check_in": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "check_out": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "phone": forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel"}),
            "price": forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
            "room_count": forms.NumberInput(attrs={"min": "1"}),
            "guest_count": forms.NumberInput(attrs={"min": "1"}),
            "children_count": forms.NumberInput(attrs={"min": "0"}),
        }

    def __init__(self, *args, business_date=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business_date = business_date or current_business_day().date
        self.fields["room"].label = _("Oda")
        if self.data.get("room"):
            self.fields["room"].initial = self.data["room"]
        self.fields["room"].queryset = self.fields["room"].queryset.order_by("number")
        # Walk-in uses the same standard agency list as reservation entry.
        # Keep the field a select so users can choose an existing agency instead
        # of typing a free-form value.
        agency_names = [
            "Agoda", "Airbnb", "Booking.com", "Expedia", "Hotelbeds",
            "Hotels.com", "Jolly Tur", "Kayak", "Mr & Mrs Smith", "My Travel",
            "Odamax (ETS)", "Otelz.com", "Tablet Hotels", "Tatilbudur",
            "Tatilsepeti", "Trip.com", "Webbeds", "Walkin", "TripAdvisor",
            "Trivago",
        ]
        agency_names.sort(key=str.casefold)
        self.fields["agency"] = forms.ChoiceField(
            label=_("Acente"), required=False,
            choices=[("", "") , *[(name, name) for name in agency_names]],
        )

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")
        stay_days = cleaned_data.get("stay_days")
        if check_in and stay_days is not None:
            check_out = check_in + timedelta(days=stay_days)
            cleaned_data["check_out"] = check_out
        room = cleaned_data.get("room")
        room_count = cleaned_data.get("room_count")

        if check_in and check_out and check_out < check_in:
            self.add_error("check_out", _("Çıkış tarihi giriş tarihinden önce olamaz."))

        if check_in and check_out and room and check_out > check_in and cleaned_data.get("booking_status") != Reservation.BookingStatus.CANCELLED:
            if RoomDateLock.objects.filter(room=room, date__gte=check_in, date__lt=check_out).exists():
                self.add_error("room", _("Bu tarihlerde oda kilitli."))
            overlaps = Reservation.objects.filter(
                Q(room=room) | Q(additional_room_assignments__room=room),
                check_in__lt=check_out,
                check_out__gte=check_in,
            ).exclude(status__in=[Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED]).distinct()
            if self.instance.pk:
                overlaps = overlaps.exclude(pk=self.instance.pk)
            overlaps = overlaps.prefetch_related("room_plans")
            def conflicts(reservation):
                plan = next((p for p in reservation.room_plans.all() if p.room_id == room.pk), None)
                if plan is None or (
                    plan.check_in is None and plan.check_out is None and plan.status is None
                ):
                    return True
                if plan.effective_status in (Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED):
                    return False
                return plan.effective_check_in < check_out and plan.effective_check_out > check_in
            if any(conflicts(reservation) for reservation in overlaps):
                self.add_error("room", _("Seçilen tarihlerde bu oda için aktif bir rezervasyon var."))

        if self.instance.pk:
            has_room_dates = self.instance.room_plans.filter(
                Q(check_in__isnull=False) | Q(check_out__isnull=False)
            ).exists()
            has_room_statuses = self.instance.room_plans.filter(status__isnull=False).exists()
            if (
                self.instance.status == Reservation.Status.CHECKED_IN
                and check_in != self.instance.check_in
            ):
                self.add_error("check_in", _("Check-in yapılmış misafirin giriş tarihi değiştirilemez."))
            can_add_reserved_rooms = (
                self.instance.status == Reservation.Status.RESERVED
                and not has_room_statuses and room_count is not None
                and room_count > self.instance.room_count
            )
            if (
                self.instance.status != Reservation.Status.RESERVED
                and (has_room_dates or has_room_statuses)
                and (
                    room != self.instance.room
                    or (room_count != self.instance.room_count and not can_add_reserved_rooms)
                )
            ):
                self.add_error(None, _("Oda bazlı konaklamada oda sayısı veya ana oda bu ekrandan değiştirilemez."))
            locked_room_ids = RoomDateLock.objects.filter(
                reservation=self.instance,
            ).values_list("room_id", flat=True).distinct()
            if locked_room_ids.exists() and room != self.instance.room:
                self.add_error("room", _("Kilitli oda ataması değiştirilemez."))

        if self.instance.pk and room_count:
            extra_room_count = self.instance.additional_room_assignments.count()
            assigned_count = extra_room_count + int(room is not None)
            if assigned_count > room_count:
                self.add_error(
                    "room_count",
                    _("Atanmış oda sayısı rezervasyondaki oda adedinden fazla olamaz."),
                )
            elif (
                self.instance.status == Reservation.Status.CHECKED_IN
                and assigned_count != room_count
            ):
                self.add_error(
                    "room_count",
                    _("Check-in yapılmış konaklamada oda sayısı atanmış oda sayısıyla aynı olmalıdır."),
                )
            if room_count < self.instance.room_count:
                surplus_plans = self.instance.room_plans.filter(position__gt=room_count)
                if any(
                    plan.room_id is not None
                    or plan.guests.exists()
                    or plan.guest_drafts.exists()
                    or plan.payments.exists()
                    or plan.manual_postings.exists()
                    or plan.audit_postings.exists()
                    or (
                        not self.instance.room_type_plans.exists()
                        and (
                            plan.planned_guest_count is None
                            or plan.planned_guest_count > 0
                        )
                    )
                    for plan in surplus_plans
                ):
                    self.add_error(
                        "room_count",
                        _("Oda sayısı azaltılmadan önce fazla oda planı boş, atanmamış ve hareketsiz olmalıdır."),
                    )

        if (
            check_in and check_in < self.business_date
            and not (self.instance.pk and self.instance.status == Reservation.Status.CHECKED_IN)
            and not (self.instance.pk and check_in == self.instance.check_in)
        ):
            self.add_error("check_in", _("Giriş tarihi geçmiş bir tarih olamaz."))
        if (
            check_in and check_in > self.business_date
            and self.instance.pk and self.instance.status == Reservation.Status.CHECKED_IN
        ):
            self.add_error("check_in", _("Check-in yapılmış konaklamanın giriş tarihi ileri bir tarih olamaz."))

        # Partial edits must not erase information already stored on a reservation.
        # Empty form controls mean "not supplied" in this workflow; users can
        # update a value by entering a replacement, while an omitted/blank field
        # leaves the previously saved value intact.
        if self.instance.pk:
            preserve_when_empty = (
                "guest_first_name", "guest_last_name", "agency", "agency_reference",
                "phone", "email", "board", "payment_type", "source", "credit_type",
                "reservation_group", "booking_status", "commission_type",
                "discount_description", "origin_country", "reservation_description",
            )
            for field_name in preserve_when_empty:
                if field_name in cleaned_data and not cleaned_data[field_name]:
                    existing_value = getattr(self.instance, field_name, "")
                    if existing_value:
                        cleaned_data[field_name] = existing_value
        return cleaned_data


class ReservationEntryForm(ReservationForm):
    booking_status = forms.ChoiceField(
        label=_("Rezervasyon Durum"),
        choices=Reservation.BookingStatus.choices,
        required=True,
        widget=forms.Select(),
    )
    stay_days = forms.IntegerField(label=_("Kaç Gün"), min_value=0, max_value=365, required=True, widget=forms.TextInput(attrs={"inputmode": "numeric", "pattern": "[0-9]*", "min": "0", "max": "365", "data-stay-days": "1", "autocomplete": "off"}))
    commission_type = forms.ChoiceField(
        label=_("Komisyon Tip"), required=False,
        choices=[("", "")] + [(str(value), f"%{value}") for value in (10, 15, 20, 25, 30, 5)],
    )
    early_discount_percent = forms.DecimalField(
        label=_("Erken İndirim Yüzde"), required=False, max_digits=5, decimal_places=2,
        min_value=0, max_value=100,
        widget=forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01"}),
    )
    discount_percent = forms.DecimalField(
        label=_("İndirim Yüzde"), required=False, max_digits=5, decimal_places=2,
        min_value=0, max_value=100,
        widget=forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01"}),
    )
    discount_amount = forms.DecimalField(
        label=_("İndirim Tutar"), initial=Decimal("0.000"), required=False,
        max_digits=12, decimal_places=3,
        min_value=0, widget=forms.NumberInput(attrs={"min": "0", "step": "0.001"}),
    )
    origin_country = forms.ChoiceField(label=_("Geldiği Yer"), required=False)
    reservation_description = forms.CharField(
        label=_("Rezervasyon Açıklama"), required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    class Meta(ReservationForm.Meta):
        fields = ReservationForm.Meta.fields + [
            "agency_reference", "payment_type", "source", "credit_type",
            "check_in_time", "check_out_time", "commission_type",
            "booking_status", "quota", "free_apply", "early_discount_enabled",
            "early_discount_percent", "discount_enabled", "discount_percent",
            "discount_amount", "discount_description", "origin_country",
            "reservation_description",
        ]
        widgets = {
            **ReservationForm.Meta.widgets,
            "check_in_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "check_out_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "quota": forms.CheckboxInput(),
            "free_apply": forms.CheckboxInput(),
            "early_discount_enabled": forms.CheckboxInput(),
            "discount_enabled": forms.CheckboxInput(),
            "discount_description": forms.TextInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["room"].widget = forms.HiddenInput()
        self.fields["children_count"].widget = forms.HiddenInput()
        room_types = list(
            Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type")
        )
        if self.instance.pk and self.instance.room_type not in room_types:
            room_types.append(self.instance.room_type)
        self.fields["room_type"] = forms.ChoiceField(
            label=_("Oda Tip"), initial="ECO",
            choices=[(room_type, room_type) for room_type in room_types],
        )
        self.fields["room_count"].label = _("O.Adet")
        self.fields["guest_count"].label = _("K.Adet")
        self.fields["currency"].label = _("Döviz")
        self.fields["origin_country"].choices = country_choices()
        agency = self.instance.agency if self.instance.pk else ""
        agency_names = [
            "Agoda",
            "Airbnb",
            "Booking.com",
            "Expedia",
            "Hotelbeds",
            "Hotels.com",
            "Jolly Tur",
            "Kayak",
            "Mr & Mrs Smith",
            "My Travel",
            "Odamax (ETS)",
            "Otelz.com",
            "Tablet Hotels",
            "Tatilbudur",
            "Tatilsepeti",
            "Trip.com",
            "Webbeds",
            "Walkin",
            "TripAdvisor",
            "Trivago",
        ]
        # Keep an older reservation's existing agency selectable without
        # adding obsolete values to the standard list for new reservations.
        if agency and agency not in agency_names:
            agency_names.append(agency)
        agency_names.sort(key=str.casefold)
        self.fields["agency"] = forms.ChoiceField(
            label=_("Acente"), required=False,
            choices=[("", ""), *[(name, name) for name in agency_names]],
        )
        self.fields["board"] = forms.ChoiceField(
            label=_("Pansiyon Tip"), required=False,
            choices=[("", ""), ("RO", "RO"), ("BB", "BB")],
        )
        self.fields["reservation_group"].choices = [
            ("", ""), *Reservation.ReservationGroup.choices,
        ]
        if self.instance.pk and self.instance.board not in ("RO", "BB"):
            choices = [("", "—"), ("RO", "RO"), ("BB", "BB")]
            if self.instance.board:
                choices.insert(1, (self.instance.board, self.instance.board))
            self.fields["board"].choices = choices
        # Keep every original option available; only set the preferred
        # starting values for a brand-new reservation.
        optional_choice_fields = {
            "payment_type": Reservation.PaymentType.choices,
            "source": Reservation.Source.choices,
            "credit_type": Reservation.CreditType.choices,
        }
        for field, choices in optional_choice_fields.items():
            self.fields[field].required = False
            self.fields[field].choices = [("", ""), *choices]
        for field, default_time in (
            ("check_in_time", time(12, 0)),
            ("check_out_time", time(14, 0)),
        ):
            self.fields[field].required = False
            self.fields[field].initial = default_time
            if self.instance.pk and not getattr(self.instance, field):
                self.initial[field] = default_time
        self.fields["booking_status"].initial = Reservation.BookingStatus.GUARANTEED
        self.fields["booking_status"].required = True
        self.fields["price"].required = False

        # Restore the complete booking-status list; Garanti is only
        # the initial selection for a new reservation.
        self.fields["booking_status"].choices = Reservation.BookingStatus.choices
        if self.instance.pk and not self.instance.booking_status:
            self.fields["booking_status"].choices = [("", "—"), *self.fields["booking_status"].choices]
            if self.instance.status == Reservation.Status.CANCELLED:
                self.initial["booking_status"] = Reservation.BookingStatus.CANCELLED
        if self.instance.pk:
            # Completed stays display actual occupied dates, not originally booked dates.
            # A same-day stay is zero nights.
            if self.instance.status == Reservation.Status.CHECKED_OUT:
                actual_check_in = self.instance.checked_in_on or self.instance.check_in
                actual_check_out = self.instance.checked_out_on or self.instance.check_out
                self.initial["check_in"] = actual_check_in
                self.initial["check_out"] = actual_check_out
                self.fields["stay_days"].initial = max(0, (actual_check_out - actual_check_in).days)
            else:
                self.fields["stay_days"].initial = max(1, (self.instance.check_out - self.instance.check_in).days)
        else:
            self.fields["stay_days"].initial = 1
        if not self.is_bound and not self.instance.pk:
            self.fields["guest_first_name"].widget.attrs["autofocus"] = True
            self.fields["check_in"].initial = self.business_date
            self.fields["check_out"].initial = self.business_date + timedelta(days=1)

    def clean_discount_amount(self):
        return self.cleaned_data.get("discount_amount") or Decimal("0.000")


class ReservationStatusForm(forms.Form):
    booking_status = forms.ChoiceField(
        label=_("Rezervasyon Durum"), choices=Reservation.BookingStatus.choices,
    )


class ArrivalSearchForm(forms.Form):
    start = forms.DateField(label=_("Başlangıç Tarih"), widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    end = forms.DateField(label=_("Bitiş Tarih"), widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    show_guests = forms.BooleanField(label=_("Müşterileri Göster"), required=False)
    all_reservations = forms.BooleanField(label=_("Tüm Rezervasyonlar"), required=False)

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            self.add_error("end", _("Bitiş tarihi başlangıç tarihinden önce olamaz."))
        return data


class DepartureSearchForm(forms.Form):
    date = forms.DateField(
        label=_("Çıkış tarihi"), widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )


class DepartedSearchForm(forms.Form):
    date = forms.DateField(
        label=_("Gidenler tarihi"), widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )


class RoomBlockDateForm(forms.Form):
    date = forms.DateField(
        label=_("Tarih"), widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )


class RoomTypeRateForm(forms.ModelForm):
    class Meta:
        model = RoomTypeRate
        fields = ["room_type", "valid_from", "valid_to", "nightly_rate"]
        widgets = {
            "valid_from": forms.DateInput(attrs={"type": "date"}),
            "valid_to": forms.DateInput(attrs={"type": "date"}),
            "nightly_rate": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        room_types = Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type")
        self.fields["room_type"] = forms.ChoiceField(
            label=self.fields["room_type"].label,
            choices=[(room_type, room_type) for room_type in room_types],
        )

    def clean(self):
        cleaned_data = super().clean()
        room_type = cleaned_data.get("room_type")
        valid_from = cleaned_data.get("valid_from")
        valid_to = cleaned_data.get("valid_to")
        if valid_from and valid_to and valid_to < valid_from:
            self.add_error("valid_to", _("Bitiş tarihi başlangıç tarihinden önce olamaz."))
        if room_type and valid_from and valid_to:
            overlapping = RoomTypeRate.objects.filter(
                room_type__iexact=room_type,
                valid_from__lte=valid_to,
                valid_to__gte=valid_from,
            )
            if self.instance.pk:
                overlapping = overlapping.exclude(pk=self.instance.pk)
            if overlapping.exists():
                self.add_error("valid_from", _("Aynı oda tipi için tarif dönemleri çakışamaz."))
        return cleaned_data


class AssistantAvailabilityForm(forms.Form):
    room_type = forms.ChoiceField(label=_("Oda tipi / genel kontrol"), initial="ALL")
    check_in = forms.DateField(
        label=_("Giriş tarihi"), widget=forms.DateInput(attrs={"type": "date"}),
    )
    check_out = forms.DateField(
        label=_("Çıkış tarihi"), widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        room_types = Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type")
        self.fields["room_type"].choices = [("ALL", _("Tüm oda tipleri / otel kısa durumu"))] + [
            (room_type, room_type) for room_type in room_types
        ]

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")
        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", _("Çıkış tarihi giriş tarihinden sonra olmalıdır."))
        if check_in and check_out and (check_out - check_in).days > 365:
            self.add_error("check_out", _("Müsaitlik kontrolü en fazla 365 gece olabilir."))
        return cleaned_data


class AssistantOnlineRateForm(forms.Form):
    check_in = forms.DateField(
        label=_("Giriş tarihi"), widget=forms.DateInput(attrs={"type": "date"}),
    )
    check_out = forms.DateField(
        label=_("Çıkış tarihi"), widget=forms.DateInput(attrs={"type": "date"}),
    )
    adults = forms.IntegerField(
        label=_("Yetişkin sayısı"), min_value=1, max_value=16, initial=2,
    )

    def __init__(self, *args, business_date=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business_date = business_date or current_business_day().date

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")
        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", _("Çıkış tarihi giriş tarihinden sonra olmalıdır."))
        if check_in and check_in < self.business_date:
            self.add_error("check_in", _("Geçmiş tarih için çevrimiçi fiyat sorgulanamaz."))
        if check_in and check_out and (check_out - check_in).days > 30:
            self.add_error("check_out", _("Fiyat sorgusu en fazla 30 gece olabilir."))
        return cleaned_data


class AssistantPreReservationForm(forms.Form):
    guest_first_name = forms.CharField(label=_("Ad"), max_length=100)
    guest_last_name = forms.CharField(label=_("Soyad"), max_length=100)
    phone = forms.CharField(label=_("Telefon"), max_length=40, required=False)
    email = forms.EmailField(label=_("E-posta"), required=False)
    room_type = forms.ChoiceField(label=_("İstenen oda tipi"))
    guest_count = forms.IntegerField(label=_("Kişi sayısı"), min_value=1, max_value=50, initial=1)
    children_count = forms.IntegerField(label=_("Çocuk sayısı"), min_value=0, max_value=20, initial=0)
    board = forms.CharField(label=_("Pansiyon"), max_length=40, required=False)
    check_in = forms.DateField(
        label=_("Giriş tarihi"), widget=forms.DateInput(attrs={"type": "date"}),
    )
    check_out = forms.DateField(
        label=_("Çıkış tarihi"), widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, business_date=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business_date = business_date or current_business_day().date
        room_types = Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type")
        self.fields["room_type"].choices = [(room_type, room_type) for room_type in room_types]

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")
        room_type = cleaned_data.get("room_type")
        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", _("Çıkış tarihi giriş tarihinden sonra olmalıdır."))
        if check_in and check_out and (check_out - check_in).days > 365:
            self.add_error("check_out", _("Ön rezervasyon en fazla 365 gece olabilir."))
        if check_in and check_in < self.business_date:
            self.add_error("check_in", _("Giriş tarihi geçmiş bir iş gününden önce olamaz."))
        if room_type and check_in and check_out and check_out > check_in:
            if tariff_total(room_type, check_in, check_out) is None:
                self.add_error(
                    "room_type",
                    _("Bu tarih aralığında tüm geceler için tarife tanımlı değil. "
                      "Önce tarifeleri otel yönetiminde ekleyin."),
                )
        return cleaned_data


country_names = gettext.translation("iso3166-1", pycountry.LOCALES_DIR, languages=["tr"], fallback=True)
with (Path(__file__).parent / "static" / "hotel" / "turkey_districts.json").open(encoding="utf-8") as locations_file:
    TURKEY_DISTRICTS = json.load(locations_file)


def country_choices():
    english = (get_language() or "").startswith("en")
    countries = [
        (country.alpha_2, f"{country.alpha_2} — {country.name if english else country_names.gettext(country.name)}")
        for country in pycountry.countries
    ]
    return [("", "")] + sorted(countries, key=lambda choice: choice[1].casefold())


class CustomerForm(forms.ModelForm):
    photo_upload = forms.FileField(
        label=_("Misafir fotoğrafı"), required=False,
        widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png", "capture": "user", "data-photo-input": ""}),
    )

    class Meta:
        model = Customer
        fields = "__all__"
        widgets = {
            "credit_description": forms.Textarea(attrs={"rows": 3}),
            "birth_date": forms.DateInput(format="%d.%m.%Y", attrs={"type": "text", "data-customer-date": "", "autocomplete": "off", "inputmode": "numeric"}),
            "wedding_date": forms.DateInput(format="%d.%m.%Y", attrs={"type": "text", "data-customer-date": "", "autocomplete": "off", "inputmode": "numeric"}),
            "issued_date": forms.DateInput(format="%d.%m.%Y", attrs={"type": "text", "data-customer-date": "", "autocomplete": "off", "inputmode": "numeric"}),
        }

    def __init__(self, *args, **kwargs):
        reservation = kwargs.pop("reservation", None)
        super().__init__(*args, **kwargs)
        # Customer dates are entered and displayed consistently as DD.MM.YYYY.
        # Accept ISO values as well for records submitted by older browser widgets.
        for date_name in ("birth_date", "wedding_date", "issued_date"):
            if date_name in self.fields:
                self.fields[date_name].input_formats = ["%d.%m.%Y", "%Y-%m-%d"]
                self.fields[date_name].widget.input_type = "text"
        english = (get_language() or "").startswith("en")
        countries = [("", ""), ("TC", _("TC — Türkiye"))] + sorted(
            ((country.alpha_3, f"{country.alpha_3} — {country.name if english else country_names.gettext(country.name)}")
             for country in pycountry.countries if country.alpha_2 != "TR"),
            key=lambda choice: choice[1],
        )
        selections = {
            "nationality": countries,
            "residence_country": countries,
            "document_type": [("", "")] + [(v, v) for v in (
                "Avrupa Birliği Kimliği", "Diğer", "Ehliyet", "Nüfus Hüviyet Cüzdanı", "Pasaport",
            )],
            "language": [("", "")] + [(v, v) for v in (
                "Almanca", "Arapça", "İngilizce", "İspanyolca", "Rusça", "Türkçe",
            )],
            "title": [("", "")] + [(v, v) for v in ("Bay", "Bayan", "Mr.", "Mrs.")],
            "vip": [("", "")] + [(str(v), str(v)) for v in range(1, 6)],
            "currency": [("", ""), ("EUR", "EUR"), ("GBP", "GBP"), ("TRY", "TL"), ("USD", "USD")],
            "notification_type": [("", "")] + [(v, v) for v in ("Email", "Faks", "Posta", "Sms", "Telefon")],
            "gender": [("", ""), ("Erkek", _("Erkek")), ("Kadın", _("Kadın"))],
            "marital_status": [("", ""), ("Bekar", _("Bekar")), ("Evli", _("Evli"))],
            "blood_type": [("", "")] + [(v, v) for v in (
                "0 rh-", "0 rh+", "A rh-", "A rh+", "AB rh-", "AB rh+", "B rh-", "B rh+",
            )],
            "registry_province": [("", "")] + [(name, name) for name in TURKEY_DISTRICTS],
        }
        old_province = self.initial.get("registry_province", self.instance.registry_province)
        old_district = self.initial.get("registry_district", self.instance.registry_district)
        if old_province and old_province not in TURKEY_DISTRICTS:
            selections["registry_province"].append((old_province, old_province))
        province = self.data.get("registry_province", "") if self.is_bound else old_province
        districts = list(TURKEY_DISTRICTS.get(province, ()))
        if province == old_province and old_district and old_district not in districts:
            districts.append(old_district)
        selections["registry_district"] = [("", "")] + [(name, name) for name in districts]
        for field, choices in selections.items():
            original = self.fields[field]
            self.fields[field] = forms.ChoiceField(
                label=original.label, required=original.required, choices=choices, initial=original.initial,
            )
        # Required identity fields depend on citizenship. Inactive fields are
        # preserved by the form's hidden mirrors, but must not block saving.
        nationality = (
            self.data.get("nationality", "") if self.is_bound
            else self.initial.get("nationality", self.instance.nationality)
        )
        is_turkish = nationality == "TC"
        self.fields["nationality"].required = True
        self.fields["document_type"].required = True
        self.fields["document_number"].required = not is_turkish
        # New customer profiles start with today's date selected. Existing
        # customer/guest records keep their stored birth date unchanged.
        if not self.is_bound and not self.instance.pk and not self.initial.get("birth_date"):
            self.initial["birth_date"] = timezone.localdate()
        self.fields["birth_date"].required = True
        self.fields["gender"].required = not is_turkish
        self.fields["title"].required = False
        self.fields["marital_status"].required = False
        for field in ("birth_date", "wedding_date", "issued_date"):
            self.fields[field].input_formats = ["%d.%m.%Y", "%Y-%m-%d"]
        self.fields["last_name"].widget.attrs.update({"autofocus": True, "data-initial-focus": True})

    def clean_discount_percent(self):
        discount = self.cleaned_data["discount_percent"]
        if not Decimal("0") <= discount <= Decimal("100"):
            raise forms.ValidationError(_("İndirim yüzdesi 0 ile 100 arasında olmalıdır."))
        return discount

    def clean_photo_upload(self):
        uploaded = self.cleaned_data.get("photo_upload")
        if not uploaded:
            return None
        if uploaded.size > 10 * 1024 * 1024:
            raise forms.ValidationError(_("Fotoğraf en fazla 10 MB olabilir."))
        try:
            with Image.open(uploaded) as image:
                if image.format not in ("JPEG", "PNG"):
                    raise forms.ValidationError(_("JPEG veya PNG fotoğraf seçin."))
                if image.width * image.height > 25_000_000:
                    raise forms.ValidationError(_("Fotoğrafın çözünürlüğü çok yüksek."))
                content_type = "image/png" if image.format == "PNG" else "image/jpeg"
                image.verify()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            raise forms.ValidationError(_("Geçerli bir fotoğraf seçin."))
        uploaded.seek(0)
        return uploaded.read(), content_type

    def clean_birth_date(self):
        birth_date = self.cleaned_data.get("birth_date")
        # Birth date is optional; an empty value must not be compared with a date.
        if birth_date and birth_date > timezone.localdate():
            raise forms.ValidationError(_("Doğum tarihi gelecekte olamaz."))
        return birth_date

    def clean(self):
        cleaned_data = super().clean()
        identity_number = (cleaned_data.get("turkish_identity_number") or "").strip()
        if cleaned_data.get("nationality") == "TC" and (
            len(identity_number) != 11 or not identity_number.isascii() or not identity_number.isdigit()
        ):
            self.add_error("turkish_identity_number", _("11 haneli T.C. kimlik numarası girin."))
        elif identity_number and Customer.objects.filter(
            turkish_identity_number=identity_number,
        ).exclude(pk=self.instance.pk).exists():
            self.add_error("turkish_identity_number", _("Bu T.C. kimlik numarası başka bir müşteri kaydında zaten mevcut. Mevcut kaydı açın."))
        document_number = (cleaned_data.get("document_number") or "").strip()
        if document_number:
            duplicate = Customer.objects.filter(
                document_number__iexact=document_number,
                document_type=cleaned_data.get("document_type", ""),
                nationality=cleaned_data.get("nationality", ""),
            ).exclude(pk=self.instance.pk).exists()
            if duplicate:
                self.add_error("document_number", _("Bu kimlik / seri numarası bu kimlik türüyle zaten kayıtlı. Mevcut kaydı açın."))
        return cleaned_data


class GuestForm(forms.ModelForm):
    nationality = forms.ChoiceField(
        label=_("Uyruk"),
        choices=[],
    )
    document_type = forms.ChoiceField(
        label=_("Kimlik tipi"),
        choices=[
            ("", _("Seçiniz")),
            ("Avrupa Birliği Kimliği", _("Avrupa Birliği Kimliği")),
            ("Diğer", _("Diğer")),
            ("Ehliyet", _("Ehliyet")),
            ("Nüfus Hüviyet Cüzdanı", _("Nüfus Hüviyet Cüzdanı")),
            ("Pasaport", _("Pasaport")),
        ],
    )
    title = forms.ChoiceField(
        label=_("Ünvan"),
        choices=[("", _("Seçiniz")), ("Bay", _("Bay")), ("Bayan", _("Bayan")), ("Mr.", "Mr."), ("Mrs.", "Mrs.")],
    )
    marital_status = forms.ChoiceField(
        label=_("Medeni hal"),
        choices=[("", _("Seçiniz")), ("Bekar", _("Bekar")), ("Evli", _("Evli"))],
    )
    gender = forms.ChoiceField(
        label=_("Cinsiyet"),
        choices=[("", _("Seçiniz")), ("Erkek", _("Erkek")), ("Kadın", _("Kadın"))],
    )

    class Meta:
        model = Guest
        fields = [
            "nationality", "turkish_identity_number", "document_number",
            "document_type", "title", "last_name", "first_name", "birth_date",
            "marital_status", "gender", "residence_address", "birthplace",
            "registry_province", "registry_district",
        ]
        widgets = {
            "birth_date": forms.DateInput(attrs={"type": "date"}),
            "turkish_identity_number": forms.TextInput(attrs={"inputmode": "numeric"}),
        }

    def __init__(self, *args, **kwargs):
        allow_partial = kwargs.pop("allow_partial", False)
        super().__init__(*args, **kwargs)
        english = (get_language() or "").startswith("en")
        self.fields["nationality"].choices = [("", _("Seçiniz")), ("TC", _("TC — Türkiye"))] + sorted(
            (
                (country.alpha_3, f"{country.alpha_3} — {country.name if english else country_names.gettext(country.name)}")
                for country in pycountry.countries if country.alpha_2 != "TR"
            ),
            key=lambda choice: choice[1],
        )

        # Identity fields follow the Walk-in nationality mode. Fields disabled
        # in the browser must not remain required during server-side validation.
        nationality = (
            self.data.get(self.add_prefix("nationality"), "") if self.is_bound
            else self.initial.get("nationality", self.instance.nationality)
        )
        is_turkish = nationality == "TC"
        self.allow_partial = allow_partial
        if allow_partial:
            # Walk-in accepts any subset of guest details. Missing identity and
            # profile fields remain empty for completion on the guest/folio screens.
            for field in self.fields.values():
                field.required = False
        else:
            self.fields["nationality"].required = True
            self.fields["turkish_identity_number"].required = is_turkish
            self.fields["document_number"].required = not is_turkish
            self.fields["document_type"].required = True
            self.fields["birth_date"].required = True
            self.fields["gender"].required = True
            for field in ("title", "last_name", "first_name", "marital_status",
                          "residence_address", "birthplace", "registry_province",
                          "registry_district"):
                self.fields[field].required = is_turkish

    def clean_birth_date(self):
        birth_date = self.cleaned_data.get("birth_date")
        if birth_date and birth_date > timezone.localdate():
            raise forms.ValidationError(_("Doğum tarihi gelecekte olamaz."))
        return birth_date

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("nationality") == "TC":
            identity_number = cleaned_data.get("turkish_identity_number", "")
            if identity_number and (
                len(identity_number) != 11 or not identity_number.isascii() or not identity_number.isdigit()
            ):
                self.add_error("turkish_identity_number", _("11 haneli T.C. kimlik numarası girin."))
        return cleaned_data

    def save(self, commit=True):
        guest = super().save(commit=False)
        nationality = self.cleaned_data.get("nationality")
        if nationality:
            guest.citizenship = (
                Guest.Citizenship.TURKISH if nationality == "TC"
                else Guest.Citizenship.FOREIGN
            )
        if commit:
            guest.save()
            self.save_m2m()
        return guest


MAX_GUESTS_PER_CHECK_IN = 50


class OptionalPrefilledGuestForm(GuestForm):
    def has_changed(self):
        names = ("first_name", "last_name")
        if all(
            (self[name].data or "").strip() in ("", self.initial.get(name, ""))
            for name in names
        ) and all(
            not (self[name].data or "").strip()
            for name in self.fields if name not in names
        ):
            return False
        return super().has_changed()


def guest_formset(
    reservation, data=None, prefix="form", allow_empty=False, prefill_reservation_holder=False,
):
    remaining = reservation.guest_count
    if reservation.status == Reservation.Status.CHECKED_IN:
        remaining -= reservation.guests.count()
    form_count = max(1, remaining)
    formset_class = forms.formset_factory(
        OptionalPrefilledGuestForm if allow_empty else GuestForm,
        extra=form_count - 1, min_num=0 if allow_empty else 1, validate_min=True,
        max_num=MAX_GUESTS_PER_CHECK_IN, validate_max=True,
    )
    initial = None
    if reservation.status == Reservation.Status.RESERVED or prefill_reservation_holder:
        initial = [{
            "first_name": reservation.guest_first_name,
            "last_name": reservation.guest_last_name,
        }]
    formset = formset_class(data=data, initial=initial, prefix=prefix)
    if allow_empty and formset.forms:
        formset.forms[0].empty_permitted = True
    return formset


class FolioSaveForm(forms.Form):
    check_out = forms.DateField(
        label=_("Çıkış tarihi"), input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    room = forms.ModelChoiceField(
        label=_("Oda"), queryset=Room.objects.all().order_by("number"),
        required=False, empty_label=_("Oda seçin"),
    )

    def __init__(self, *args, reservation, business_date, **kwargs):
        super().__init__(*args, **kwargs)
        self.reservation = reservation
        self.business_date = business_date
        self.fields["check_out"].widget.attrs["min"] = (
            reservation.check_in + timedelta(days=1)
        ).isoformat()
        self.fields["room"].required = (
            reservation.status == Reservation.Status.CHECKED_IN or reservation.room_id is not None
        )
        self.initial.setdefault("check_out", reservation.check_out)
        self.initial.setdefault("room", reservation.room_id)

    def clean(self):
        data = super().clean()
        checkout, room = data.get("check_out"), data.get("room")
        if checkout and checkout <= self.reservation.check_in:
            self.add_error("check_out", _("Çıkış tarihi giriş tarihinden sonra olmalıdır."))
        # Checkout may be moved backward or forward, but never before
        # the current hotel business date. The business date itself is allowed.
        if checkout and checkout < self.business_date:
            self.add_error("check_out", _("Çıkış tarihi otel iş gününden önce olamaz."))
        if checkout and room:
            conflicts = Reservation.objects.filter(
                Q(room=room) | Q(additional_room_assignments__room=room),
                check_in__lt=checkout, check_out__gt=self.reservation.check_in,
            ).exclude(pk=self.reservation.pk).exclude(
                status__in=[Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED]
            ).distinct()
            if conflicts.exists():
                self.add_error("room", _("Seçilen oda bu tarihler için müsait değil."))
        return data


class CashVoucherForm(forms.ModelForm):
    class Meta:
        model = CashVoucher
        fields = (
            "business_date", "direction", "currency", "amount", "exchange_rate",
            "document_number", "description", "group_name", "account_name",
        )
        widgets = {
            "business_date": forms.DateInput(attrs={"type": "date"}),
            "amount": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
            "exchange_rate": forms.NumberInput(attrs={"step": "0.000001", "min": "0.000001"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        cleaned = super().clean()
        currency = cleaned.get("currency")
        rate = cleaned.get("exchange_rate")
        if currency == "TRY" and rate is not None and rate != Decimal("1"):
            cleaned["exchange_rate"] = Decimal("1")
        return cleaned
