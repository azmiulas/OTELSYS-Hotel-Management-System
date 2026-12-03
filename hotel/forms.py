import gettext

import pycountry
from django import forms
from django.utils import timezone

from .models import Guest, Reservation


class CashDateForm(forms.Form):
    date = forms.DateField(
        label="Tarih",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        error_messages={"required": "Tarih seçin.", "invalid": "Geçerli bir tarih seçin."},
    )


class ReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = [
            "guest_first_name",
            "guest_last_name",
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
            "check_in": forms.DateInput(attrs={"type": "date"}),
            "check_out": forms.DateInput(attrs={"type": "date"}),
            "price": forms.NumberInput(attrs={"min": "0", "step": "0.01"}),
            "room_count": forms.NumberInput(attrs={"min": "1"}),
            "guest_count": forms.NumberInput(attrs={"min": "1"}),
            "children_count": forms.NumberInput(attrs={"min": "0"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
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
            ).exclude(status=Reservation.Status.CHECKED_OUT)
            if self.instance.pk:
                overlaps = overlaps.exclude(pk=self.instance.pk)
            if overlaps.exists():
                self.add_error("room", "Seçilen tarihlerde bu oda için aktif bir rezervasyon var.")

        if check_in and check_in < timezone.localdate():
            self.add_error("check_in", "Giriş tarihi geçmiş bir tarih olamaz.")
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


def guest_formset(reservation, data=None, prefix="form"):
    remaining = reservation.guest_count
    if reservation.status == Reservation.Status.CHECKED_IN:
        remaining -= reservation.guests.count()
    form_count = max(1, remaining)
    formset_class = forms.formset_factory(
        GuestForm, extra=form_count - 1, min_num=1, validate_min=True,
        max_num=MAX_GUESTS_PER_CHECK_IN, validate_max=True,
    )
    initial = None
    if reservation.status == Reservation.Status.RESERVED:
        initial = [{"first_name": reservation.guest_first_name, "last_name": reservation.guest_last_name}]
    return formset_class(data=data, initial=initial, prefix=prefix)
