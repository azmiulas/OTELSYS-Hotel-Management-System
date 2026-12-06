import gettext
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

import pycountry
from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import (
    CURRENCY_CHOICES, Guest, Reservation, Room, RoomPayment, RoomTypeRate,
)
from .night_audit import current_business_day
from .room_inventory import tariff_total


class CashDateForm(forms.Form):
    date = forms.DateField(
        label="Tarih",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": "Tarih seçin.", "invalid": "Geçerli bir tarih seçin."},
    )
    user = forms.ModelChoiceField(
        label="Kullanıcı",
        queryset=get_user_model().objects.none(),
        required=False,
        empty_label="Tüm kullanıcılar",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = get_user_model().objects.filter(
            room_payments__isnull=False
        ).distinct().order_by("username")


class AuditReservationForm(forms.Form):
    check_out = forms.DateField(
        label="Çıkış tarihi",
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def __init__(self, *args, reservation, **kwargs):
        super().__init__(*args, **kwargs)
        self.reservation = reservation

    def clean_check_out(self):
        check_out = self.cleaned_data["check_out"]
        if check_out <= self.reservation.check_in:
            raise forms.ValidationError("Çıkış tarihi giriş tarihinden sonra olmalıdır.")
        if check_out < self.reservation.check_out:
            raise forms.ValidationError("Bu ekranda çıkış tarihi yalnızca uzatılabilir.")
        if Reservation.objects.filter(
            room_id=self.reservation.room_id,
            check_in__lt=check_out,
            check_out__gte=self.reservation.check_in,
        ).exclude(pk=self.reservation.pk).exclude(
            status__in=[Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED]
        ).exists():
            raise forms.ValidationError("Bu tarihlerde oda için başka bir aktif rezervasyon var.")
        return check_out


class FolioExtendStayForm(AuditReservationForm):
    def __init__(self, *args, business_date, **kwargs):
        super().__init__(*args, **kwargs)
        self.business_date = business_date
        earliest = max(self.reservation.check_out, business_date) + timedelta(days=1)
        self.fields["check_out"].widget.attrs["min"] = earliest.isoformat()

    def clean_check_out(self):
        check_out = super().clean_check_out()
        if check_out <= max(self.reservation.check_out, self.business_date):
            raise forms.ValidationError(
                "Yeni çıkış tarihi mevcut çıkış tarihinden ve iş gününden sonra olmalıdır."
            )
        return check_out


class OpeningBalanceForm(forms.Form):
    balance = forms.DecimalField(
        label="Başlangıç bakiyesi (TL)", max_digits=14, decimal_places=2,
        help_text="İlk günün ücreti eklenmeden önceki bakiye; geçmiş ödemeler dahil.",
        widget=forms.NumberInput(attrs={"step": "0.01"}),
    )


class NightAuditPriceForm(forms.Form):
    price = forms.DecimalField(
        label="Gecelik oda fiyatı", max_digits=10, decimal_places=2, min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
    )


class RoomPaymentForm(forms.Form):
    document_number = forms.CharField(label="Belge No", max_length=50, required=False)
    method = forms.ChoiceField(label="Hesap Adı", choices=RoomPayment.Method.choices)
    amount = forms.DecimalField(
        label="Birim Fiyat", max_digits=12, decimal_places=2, min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
        error_messages={"min_value": "Tutar en az 0,01 olmalıdır."},
    )
    currency = forms.ChoiceField(label="Döviz", choices=CURRENCY_CHOICES)
    exchange_rate = forms.DecimalField(
        label="Kur", max_digits=12, decimal_places=6, min_value=Decimal("0.000001"),
        required=False, disabled=True,
        widget=forms.NumberInput(attrs={"min": "0.000001", "step": "0.000001"}),
        error_messages={"min_value": "Kur sıfırdan büyük olmalıdır."},
    )
    discount_percent = forms.DecimalField(
        label="İskonto Oranı", max_digits=5, decimal_places=2,
        min_value=0, max_value=100, initial=0,
        widget=forms.NumberInput(attrs={"min": "0", "max": "100", "step": "0.01"}),
    )
    description = forms.CharField(
        label="Açıklama", max_length=500, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean(self):
        cleaned_data = super().clean()
        amount = cleaned_data.get("amount")
        currency = cleaned_data.get("currency")
        exchange_rate = cleaned_data.get("exchange_rate")
        discount_percent = cleaned_data.get("discount_percent")
        if currency == "TRY" and exchange_rate not in (None, 1):
            self.add_error("exchange_rate", "TL işlemlerinde kur 1 olmalıdır.")
        elif currency and currency != "TRY" and not exchange_rate:
            self.add_error("exchange_rate", "Güncel TCMB döviz alış kuru alınamadı; ödeme kaydedilmedi.")
        if amount and discount_percent is not None and discount_percent == 100:
            self.add_error("discount_percent", "İskonto sonrası tahsilat tutarı sıfır olamaz.")
        if amount and discount_percent is not None and exchange_rate:
            total_try = amount * (100 - discount_percent) / 100 * exchange_rate
            if total_try >= 1_000_000_000_000:
                self.add_error("exchange_rate", "Hesaplanan TL tutarı izin verilen üst sınırı aşıyor.")
            elif total_try.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) == 0:
                self.add_error("exchange_rate", "Hesaplanan TL tutarı 0,01 TL'den az olamaz.")
        return cleaned_data


class ReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = [
            "guest_first_name",
            "guest_last_name",
            "agency",
            "phone",
            "email",
            "room",
            "room_type",
            "room_count",
            "guest_count",
            "children_count",
            "board",
            "price",
            "currency",
            "check_in",
            "check_out",
        ]
        widgets = {
            "check_in": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "check_out": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "price": forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
            "room_count": forms.NumberInput(attrs={"min": "1"}),
            "guest_count": forms.NumberInput(attrs={"min": "1"}),
            "children_count": forms.NumberInput(attrs={"min": "0"}),
        }

    def __init__(self, *args, business_date=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business_date = business_date or current_business_day().date
        self.fields["room"].label = "Oda"
        if self.data.get("room"):
            self.fields["room"].initial = self.data["room"]
        self.fields["room"].queryset = self.fields["room"].queryset.order_by("number")

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")
        room = cleaned_data.get("room")

        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", "Çıkış tarihi giriş tarihinden sonra olmalıdır.")

        if check_in and check_out and room and check_out > check_in:
            overlaps = Reservation.objects.filter(
                room=room,
                check_in__lt=check_out,
                check_out__gte=check_in,
            ).exclude(status__in=[Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED])
            if self.instance.pk:
                overlaps = overlaps.exclude(pk=self.instance.pk)
            if overlaps.exists():
                self.add_error("room", "Seçilen tarihlerde bu oda için aktif bir rezervasyon var.")

        if check_in and check_in < self.business_date:
            self.add_error("check_in", "Giriş tarihi geçmiş bir tarih olamaz.")
        return cleaned_data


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
            self.add_error("valid_to", "Bitiş tarihi başlangıç tarihinden önce olamaz.")
        if room_type and valid_from and valid_to:
            overlapping = RoomTypeRate.objects.filter(
                room_type__iexact=room_type,
                valid_from__lte=valid_to,
                valid_to__gte=valid_from,
            )
            if self.instance.pk:
                overlapping = overlapping.exclude(pk=self.instance.pk)
            if overlapping.exists():
                self.add_error("valid_from", "Aynı oda tipi için tarif dönemleri çakışamaz.")
        return cleaned_data


class AssistantAvailabilityForm(forms.Form):
    room_type = forms.ChoiceField(label="Oda tipi / genel kontrol", initial="ALL")
    check_in = forms.DateField(
        label="Giriş tarihi", widget=forms.DateInput(attrs={"type": "date"}),
    )
    check_out = forms.DateField(
        label="Çıkış tarihi", widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        room_types = Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type")
        self.fields["room_type"].choices = [("ALL", "Tüm oda tipleri / otel kısa durumu")] + [
            (room_type, room_type) for room_type in room_types
        ]

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")
        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", "Çıkış tarihi giriş tarihinden sonra olmalıdır.")
        if check_in and check_out and (check_out - check_in).days > 365:
            self.add_error("check_out", "Müsaitlik kontrolü en fazla 365 gece olabilir.")
        return cleaned_data


class AssistantOnlineRateForm(forms.Form):
    check_in = forms.DateField(
        label="Giriş tarihi", widget=forms.DateInput(attrs={"type": "date"}),
    )
    check_out = forms.DateField(
        label="Çıkış tarihi", widget=forms.DateInput(attrs={"type": "date"}),
    )
    adults = forms.IntegerField(
        label="Yetişkin sayısı", min_value=1, max_value=16, initial=2,
    )

    def __init__(self, *args, business_date=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.business_date = business_date or current_business_day().date

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")
        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", "Çıkış tarihi giriş tarihinden sonra olmalıdır.")
        if check_in and check_in < self.business_date:
            self.add_error("check_in", "Geçmiş tarih için çevrimiçi fiyat sorgulanamaz.")
        if check_in and check_out and (check_out - check_in).days > 30:
            self.add_error("check_out", "Fiyat sorgusu en fazla 30 gece olabilir.")
        return cleaned_data


class AssistantPreReservationForm(forms.Form):
    guest_first_name = forms.CharField(label="Ad", max_length=100)
    guest_last_name = forms.CharField(label="Soyad", max_length=100)
    phone = forms.CharField(label="Telefon", max_length=40, required=False)
    email = forms.EmailField(label="E-posta", required=False)
    room_type = forms.ChoiceField(label="İstenen oda tipi")
    guest_count = forms.IntegerField(label="Kişi sayısı", min_value=1, max_value=50, initial=1)
    children_count = forms.IntegerField(label="Çocuk sayısı", min_value=0, max_value=20, initial=0)
    board = forms.CharField(label="Pansiyon", max_length=40, required=False)
    check_in = forms.DateField(
        label="Giriş tarihi", widget=forms.DateInput(attrs={"type": "date"}),
    )
    check_out = forms.DateField(
        label="Çıkış tarihi", widget=forms.DateInput(attrs={"type": "date"}),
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
            self.add_error("check_out", "Çıkış tarihi giriş tarihinden sonra olmalıdır.")
        if check_in and check_out and (check_out - check_in).days > 365:
            self.add_error("check_out", "Ön rezervasyon en fazla 365 gece olabilir.")
        if check_in and check_in < self.business_date:
            self.add_error("check_in", "Giriş tarihi geçmiş bir iş gününden önce olamaz.")
        if room_type and check_in and check_out and check_out > check_in:
            if tariff_total(room_type, check_in, check_out) is None:
                self.add_error(
                    "room_type",
                    "Bu tarih aralığında tüm geceler için tarife tanımlı değil. "
                    "Önce tarifeleri otel yönetiminde ekleyin.",
                )
        return cleaned_data


country_names = gettext.translation("iso3166-1", pycountry.LOCALES_DIR, languages=["tr"], fallback=True)


class GuestForm(forms.ModelForm):
    nationality = forms.ChoiceField(
        label="Uyruk",
        choices=[("", "Seçiniz"), ("TC", "TC — Türkiye")] + sorted(
            (
                (country.alpha_3, f"{country.alpha_3} — {country_names.gettext(country.name)}")
                for country in pycountry.countries if country.alpha_2 != "TR"
            ),
            key=lambda choice: choice[1],
        ),
    )
    document_type = forms.ChoiceField(
        label="Kimlik tipi",
        choices=[("", "Seçiniz")] + [
            (value, value) for value in (
                "Avrupa Birliği Kimliği", "Diğer", "Ehliyet", "Nüfus Hüviyet Cüzdanı", "Pasaport",
            )
        ],
    )
    title = forms.ChoiceField(
        label="Ünvan",
        choices=[("", "Seçiniz")] + [(value, value) for value in ("Bay", "Bayan", "Mr.", "Mrs.")],
    )
    marital_status = forms.ChoiceField(
        label="Medeni hal",
        choices=[("", "Seçiniz"), ("Bekar", "Bekar"), ("Evli", "Evli")],
    )
    gender = forms.ChoiceField(
        label="Cinsiyet",
        choices=[("", "Seçiniz"), ("Erkek", "Erkek"), ("Kadın", "Kadın")],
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

    def clean_birth_date(self):
        birth_date = self.cleaned_data["birth_date"]
        if birth_date > timezone.localdate():
            raise forms.ValidationError("Doğum tarihi gelecekte olamaz.")
        return birth_date

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("nationality") == "TC":
            identity_number = cleaned_data.get("turkish_identity_number", "")
            if len(identity_number) != 11 or not identity_number.isascii() or not identity_number.isdigit():
                self.add_error("turkish_identity_number", "11 haneli T.C. kimlik numarası girin.")
        return cleaned_data

    def save(self, commit=True):
        guest = super().save(commit=False)
        guest.citizenship = (
            Guest.Citizenship.TURKISH if self.cleaned_data["nationality"] == "TC"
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


def guest_formset(reservation, data=None, prefix="form", allow_empty=False):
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
    if reservation.status == Reservation.Status.RESERVED:
        initial = [{"first_name": reservation.guest_first_name, "last_name": reservation.guest_last_name}]
    formset = formset_class(data=data, initial=initial, prefix=prefix)
    if allow_empty and formset.forms:
        formset.forms[0].empty_permitted = True
    return formset
