from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext_noop

from .exchange_rates import TCMBRateUnavailable, get_tcmb_rate_for_date
from .models import BusinessDay, Reservation


def current_business_day():
    day, _ = BusinessDay.objects.get_or_create(
        pk=1, defaults={"date": timezone.localdate() - timedelta(days=1)}
    )
    return day


def lock_business_day():
    day = current_business_day()
    return BusinessDay.objects.select_for_update().get(pk=day.pk)


def reservation_balance(reservation):
    if reservation.needs_opening_balance and reservation.opening_balance is None:
        return None
    payments = reservation.payments.all()
    postings = reservation.audit_postings.all()
    manual_postings = reservation.manual_postings.all()
    balance = reservation.opening_balance or Decimal("0")
    if reservation.opening_balance_at:
        payments = payments.filter(created_at__gt=reservation.opening_balance_at)
        postings = postings.filter(audit__completed_at__gt=reservation.opening_balance_at)
        manual_postings = manual_postings.filter(created_at__gt=reservation.opening_balance_at)
    return balance + (postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0")) + (
        manual_postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0")
    ) - (
        payments.aggregate(total=Sum("total_try"))["total"] or Decimal("0")
    )


def audit_snapshot(day):
    reservations = Reservation.objects.filter(
        check_in__lte=day.date,
        status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT],
    ).select_related("room").prefetch_related(
        "nightly_rates", "additional_room_assignments__room", "guests",
    ).order_by("room__number", "pk")
    missing, departures, problems, postings = [], [], [], []
    for reservation in reservations:
        if len(reservation.assigned_rooms) < max(1, reservation.room_count):
            if reservation.status == Reservation.Status.RESERVED:
                missing.append((reservation, gettext_noop("Ön rezervasyona tüm odalar atanmamış")))
            else:
                problems.append((reservation, gettext_noop("Check-in/check-out kaydında tüm odalar atanmamış.")))
            continue
        if reservation.status == Reservation.Status.RESERVED:
            missing.append((reservation, gettext_noop("Check-in yapılmadı")))
            continue
        if (
            reservation.status == Reservation.Status.CHECKED_IN
            and not reservation.no_show
            and len(reservation.guests.all()) < reservation.guest_count
        ):
            missing.append((reservation, gettext_noop("Müşteri kaydı eksik")))
        if reservation.status == Reservation.Status.CHECKED_OUT:
            if not reservation.checked_out_at:
                problems.append((reservation, gettext_noop("Check-out zamanı bilinmiyor.")))
                continue
            if timezone.localdate(reservation.checked_out_at) <= day.date:
                continue
        if reservation.status == Reservation.Status.CHECKED_IN and reservation.check_out <= day.date:
            departures.append(reservation)
            continue
        nightly_rates = {
            rate.service_date: rate.amount for rate in reservation.nightly_rates.all()
        }
        charge_amount = nightly_rates.get(day.date, reservation.price)
        if charge_amount <= 0 and not reservation.free_apply:
            problems.append((reservation, gettext_noop("Gecelik oda fiyatı girilmemiş.")))
        rate = Decimal("1") if reservation.currency == "TRY" else reservation.exchange_rate
        rate_date = reservation.exchange_rate_date
        if (
            reservation.currency != "TRY"
            and reservation.exchange_rate_type == Reservation.ExchangeRateType.DAILY
        ):
            try:
                rate, rate_date = get_tcmb_rate_for_date(reservation.currency, day.date)
            except TCMBRateUnavailable:
                rate = None
                problems.append((reservation, gettext_noop("Günlük TCMB kuru alınamadı.")))
        if (
            reservation.currency != "TRY" and not rate
            and reservation.exchange_rate_type != Reservation.ExchangeRateType.DAILY
        ):
            problems.append((reservation, gettext_noop("Rezervasyon kuru sabitlenmemiş.")))
        balance = reservation_balance(reservation)
        if balance is None:
            problems.append((reservation, gettext_noop("Başlangıç bakiyesi girilmemiş.")))
        if charge_amount > 0 and rate:
            total = (
                charge_amount * rate * max(1, reservation.room_count)
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if total <= 0 or total >= Decimal("1000000000000"):
                problems.append((reservation, gettext_noop("Hesaplanan TL tutarı geçersiz.")))
            else:
                postings.append({
                    "reservation": reservation,
                    "rate": rate,
                    "rate_date": rate_date,
                    "amount": charge_amount,
                    "total": total,
                    "balance": balance,
                })
    return {"missing": missing, "departures": departures, "problems": problems, "postings": postings}


def audit_signature_data(day, snapshot):
    return {
        "date": day.date.isoformat(),
        "postings": [
            [
                row["reservation"].pk,
                row["reservation"].assigned_room_numbers,
                row["reservation"].room_count,
                row["reservation"].guest_name,
                row["reservation"].currency,
                str(row["amount"]),
                row["reservation"].check_in.isoformat(),
                row["reservation"].check_out.isoformat(),
                row["reservation"].status,
                str(row["reservation"].no_show),
                str(row["rate"]),
                str(row["rate_date"] or ""),
                str(row["total"]),
                str(row["balance"]),
            ]
            for row in snapshot["postings"]
        ],
    }
