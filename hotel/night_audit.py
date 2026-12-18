from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext_noop

from .models import BusinessDay, Reservation, ReservationRoomPlan


def current_business_day():
    day, _ = BusinessDay.objects.get_or_create(
        pk=1, defaults={"date": timezone.localdate() - timedelta(days=1)}
    )
    return day


def lock_business_day():
    day = current_business_day()
    return BusinessDay.objects.select_for_update().get(pk=day.pk)


def reservation_balance(reservation, room_plan=None):
    if room_plan is not None:
        payments = room_plan.payments.all()
        postings = room_plan.audit_postings.all()
        return (
            (postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
            - (payments.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
        )
    if reservation.needs_opening_balance and reservation.opening_balance is None:
        return None
    payments = reservation.payments.filter(room_plan__isnull=True)
    postings = reservation.audit_postings.filter(room_plan__isnull=True)
    balance = reservation.opening_balance or Decimal("0")
    if reservation.opening_balance_at:
        payments = payments.filter(created_at__gt=reservation.opening_balance_at)
        postings = postings.filter(audit__completed_at__gt=reservation.opening_balance_at)
    return balance + (postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0")) - (
        payments.aggregate(total=Sum("total_try"))["total"] or Decimal("0")
    )


def _posting_for_plan(day, reservation, plan):
    if plan.status == ReservationRoomPlan.Status.RESERVED:
        return "missing", (plan, gettext_noop("Check-in yapılmadı"))
    if plan.status == ReservationRoomPlan.Status.CANCELLED:
        return None, None
    if plan.status == ReservationRoomPlan.Status.CHECKED_OUT:
        return None, None
    if plan.status != ReservationRoomPlan.Status.CHECKED_IN:
        return None, None
    if reservation.check_out <= day.date:
        return "departure", (plan, gettext_noop("Çıkış tarihi gelen oda"))
    amount = plan.price
    currency = plan.currency
    rate = Decimal("1") if currency == "TRY" else reservation.exchange_rate
    if amount <= 0:
        return "problem", (plan, gettext_noop("Gecelik oda fiyatı girilmemiş."))
    if currency != "TRY" and not rate:
        return "problem", (plan, gettext_noop("Rezervasyon kuru sabitlenmemiş."))
    balance = reservation_balance(reservation, plan)
    total = (amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if rate else Decimal("0")
    if total <= 0 or total >= Decimal("1000000000000"):
        return "problem", (plan, gettext_noop("Hesaplanan TL tutarı geçersiz."))
    return "posting", {
        "reservation": reservation, "room_plan": plan, "room": plan.room,
        "rate": rate, "amount": amount, "currency": currency,
        "total": total, "balance": balance,
    }


def audit_snapshot(day):
    reservations = Reservation.objects.filter(
        check_in__lte=day.date,
        status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT],
    ).select_related("room").prefetch_related(
        "nightly_rates", "room_plans__room", "room_plans__payments",
        "room_plans__audit_postings",
    ).order_by("room__number", "pk")
    missing, departures, problems, postings = [], [], [], []
    for reservation in reservations:
        plans = list(reservation.room_plans.all())
        if plans:
            for plan in plans:
                if plan.status == ReservationRoomPlan.Status.CANCELLED:
                    continue
                if plan.room_id is None:
                    if plan.status == ReservationRoomPlan.Status.RESERVED:
                        missing.append((plan, gettext_noop("Ön rezervasyona oda atanmamış")))
                    else:
                        problems.append((plan, gettext_noop("Check-in/check-out kaydında oda atanmamış.")))
                    continue
                kind, result = _posting_for_plan(day, reservation, plan)
                if kind == "missing":
                    missing.append(result)
                elif kind == "departure":
                    departures.append(result[0])
                elif kind == "problem":
                    problems.append(result)
                elif kind == "posting":
                    postings.append(result)
            continue

        # Legacy reservations without room-plan rows retain their original accounting path.
        if reservation.room_id is None:
            if reservation.status == Reservation.Status.RESERVED:
                missing.append((reservation, gettext_noop("Ön rezervasyona oda atanmamış")))
            else:
                problems.append((reservation, gettext_noop("Check-in/check-out kaydında oda atanmamış.")))
            continue
        if reservation.status == Reservation.Status.RESERVED:
            missing.append((reservation, gettext_noop("Check-in yapılmadı")))
            continue
        if reservation.status == Reservation.Status.CHECKED_OUT:
            if not reservation.checked_out_at:
                problems.append((reservation, gettext_noop("Check-out zamanı bilinmiyor.")))
                continue
            if timezone.localdate(reservation.checked_out_at) <= day.date:
                continue
        if reservation.status == Reservation.Status.CHECKED_IN and reservation.check_out <= day.date:
            departures.append(reservation)
            continue
        nightly_rates = {rate.service_date: rate.amount for rate in reservation.nightly_rates.all()}
        charge_amount = nightly_rates.get(day.date, reservation.price)
        if charge_amount <= 0:
            problems.append((reservation, gettext_noop("Gecelik oda fiyatı girilmemiş.")))
        if reservation.currency != "TRY" and not reservation.exchange_rate:
            problems.append((reservation, gettext_noop("Rezervasyon kuru sabitlenmemiş.")))
        balance = reservation_balance(reservation)
        if balance is None:
            problems.append((reservation, gettext_noop("Başlangıç bakiyesi girilmemiş.")))
        rate = Decimal("1") if reservation.currency == "TRY" else reservation.exchange_rate
        if charge_amount > 0 and rate:
            total = (charge_amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if total <= 0 or total >= Decimal("1000000000000"):
                problems.append((reservation, gettext_noop("Hesaplanan TL tutarı geçersiz.")))
            else:
                postings.append({
                    "reservation": reservation, "room_plan": None, "room": reservation.room,
                    "rate": rate, "amount": charge_amount, "currency": reservation.currency,
                    "total": total, "balance": balance,
                })
    return {"missing": missing, "departures": departures, "problems": problems, "postings": postings}


def audit_signature_data(day, snapshot):
    return {
        "date": day.date.isoformat(),
        "postings": [
            [
                row["reservation"].pk,
                row["room_plan"].pk if row["room_plan"] else None,
                row["room"].number,
                row["reservation"].guest_name,
                row["currency"],
                str(row["amount"]),
                row["reservation"].check_in.isoformat(),
                row["reservation"].check_out.isoformat(),
                row["room_plan"].status if row["room_plan"] else row["reservation"].status,
                str(row["reservation"].no_show),
                str(row["rate"]),
                str(row["reservation"].exchange_rate_date or ""),
                str(row["total"]),
                str(row["balance"]),
            ]
            for row in snapshot["postings"]
        ],
    }
