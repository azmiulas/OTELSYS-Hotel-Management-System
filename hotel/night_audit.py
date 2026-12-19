from collections import Counter
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext_noop

from .exchange_rates import TCMBRateUnavailable, get_tcmb_rate_for_date
from .models import BusinessDay, FolioMovementTransfer, Reservation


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


def room_plan_balance(room_plan):
    reservation = room_plan.reservation
    payments = reservation.payments.filter(room_plan=room_plan)
    postings = reservation.audit_postings.filter(room_plan=room_plan)
    manual_postings = reservation.manual_postings.filter(room_plan=room_plan)
    if reservation.opening_balance_at:
        payments = payments.filter(created_at__gt=reservation.opening_balance_at)
        postings = postings.filter(audit__completed_at__gt=reservation.opening_balance_at)
        manual_postings = manual_postings.filter(created_at__gt=reservation.opening_balance_at)
    gross_balance = (
        (postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
        + (manual_postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
        - (payments.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
    )
    transfers = FolioMovementTransfer.objects.filter(source_room_plan=room_plan)
    if reservation.opening_balance_at:
        from django.db.models import Q
        transfers = transfers.filter(
            Q(payment__created_at__gt=reservation.opening_balance_at)
            | Q(manual_posting__created_at__gt=reservation.opening_balance_at)
            | Q(audit_posting__audit__completed_at__gt=reservation.opening_balance_at)
        )
    transferred = transfers.aggregate(total=Sum("amount_try"))["total"] or Decimal("0")
    return gross_balance - transferred


def unassigned_reservation_balance(reservation):
    if reservation.needs_opening_balance and reservation.opening_balance is None:
        return None
    payments = reservation.payments.filter(room_plan__isnull=True)
    postings = reservation.audit_postings.filter(room_plan__isnull=True)
    manual_postings = reservation.manual_postings.filter(room_plan__isnull=True)
    balance = reservation.opening_balance or Decimal("0")
    if reservation.opening_balance_at:
        payments = payments.filter(created_at__gt=reservation.opening_balance_at)
        postings = postings.filter(audit__completed_at__gt=reservation.opening_balance_at)
        manual_postings = manual_postings.filter(created_at__gt=reservation.opening_balance_at)
    return (
        balance
        + (postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
        + (manual_postings.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
        - (payments.aggregate(total=Sum("total_try"))["total"] or Decimal("0"))
    )


def audit_snapshot(day):
    reservations = Reservation.objects.filter(
        check_in__lte=day.date,
        status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN],
    ).select_related("room").prefetch_related(
        "nightly_rates", "room_type_plans__nightly_rates",
        "additional_room_assignments__room", "room_plans__room", "guests",
    ).order_by("room__number", "pk")
    missing, departures, problems, postings, unpriced_rates = [], [], [], [], []
    for reservation in reservations:
        # Room-plan rows can outlive a room change in legacy reservations.
        # Only plans for rooms that are still assigned to this reservation
        # participate in the current business day's audit; stale former-room
        # rows must not block Start Audit or create extra room charges.
        assigned_room_ids = {room.pk for room in reservation.assigned_rooms}
        room_plans = [
            plan for plan in reservation.room_plans.all()
            if plan.room_id in assigned_room_ids
        ]
        individual_stays = any(
            plan.check_in is not None or plan.check_out is not None or plan.status is not None
            for plan in room_plans
        )
        if len(reservation.assigned_rooms) < max(1, reservation.room_count):
            if reservation.status == Reservation.Status.RESERVED:
                missing.append((reservation, gettext_noop("Ön rezervasyona tüm odalar atanmamış")))
            else:
                problems.append((reservation, gettext_noop("Check-in/check-out kaydında tüm odalar atanmamış.")))
            continue
        if not individual_stays and reservation.status == Reservation.Status.RESERVED:
            missing.append((reservation, gettext_noop("Check-in yapılmadı")))
            continue
        if individual_stays:
            if any(
                plan.effective_status == Reservation.Status.RESERVED
                and plan.effective_check_in <= day.date
                for plan in room_plans
            ):
                missing.append((reservation, gettext_noop("Check-in yapılmadı")))
            due_rooms = [
                plan for plan in room_plans
                if plan.effective_status == Reservation.Status.CHECKED_IN
                and plan.effective_check_out <= day.date
            ]
            departures.extend(due_rooms)
        # Yeni girişte oda Check-in yapılmış olsa bile planlanan kişi
        # sayısına ait Guest kayıtları eksik olabilir. Bu, odanın gelmediği
        # anlamına gelmez; yalnızca kişi kayıtlarının tamamlanmadığını gösterir.
        # Kontrol sadece bugünkü yeni Check-in için yapılır; içerideki odanın
        # konaklama uzatımında checked_in_on değişmediği için uyarı oluşmaz.
        newly_checked_in_plans = [
            plan for plan in room_plans
            if plan.effective_status == Reservation.Status.CHECKED_IN
            and (plan.checked_in_on or reservation.checked_in_on) == day.date
        ]
        guest_registration_missing = False
        if newly_checked_in_plans:
            for room_plan in newly_checked_in_plans:
                expected_guests = room_plan.planned_guest_count
                if expected_guests is None and reservation.room_count == 1:
                    expected_guests = reservation.guest_count
                if expected_guests is None:
                    continue
                registered_guests = room_plan.guests.count()
                if reservation.room_count == 1 and registered_guests == 0:
                    registered_guests = reservation.guests.count()
                # A persisted blank draft represents a later-added guest slot.
                # Recheck it on subsequent audit days until completed or removed.
                has_incomplete_added_slot = room_plan.guest_drafts.filter(
                    first_name="", last_name="",
                ).exists()
                if has_incomplete_added_slot or registered_guests < expected_guests:
                    guest_registration_missing = True
                    break
        elif (
            not individual_stays
            and reservation.status == Reservation.Status.CHECKED_IN
            and reservation.checked_in_on == day.date
            and reservation.guests.count() < reservation.guest_count
        ):
            guest_registration_missing = True
        # Later-added blank guest slots must be checked even when the
        # reservation's original check-in happened on an earlier business day.
        if not guest_registration_missing:
            guest_registration_missing = any(
                plan.effective_status == Reservation.Status.CHECKED_IN
                and (
                    plan.guest_drafts.filter(first_name="").exists()
                    or plan.guest_drafts.filter(last_name="").exists()
                )
                for plan in room_plans
            )
        if guest_registration_missing and not any(
            item[0].pk == reservation.pk and str(item[1]) == "Müşteri kaydı eksik"
            for item in missing
        ):
            missing.append((reservation, gettext_noop("Müşteri kaydı eksik")))

        # İçeride konaklayan odanın tarih uzatımı Gelmeyenler uyarısı üretmez.
        if not individual_stays and reservation.status == Reservation.Status.CHECKED_OUT:
            if not reservation.checked_out_at:
                problems.append((reservation, gettext_noop("Check-out zamanı bilinmiyor.")))
                continue
            if timezone.localdate(reservation.checked_out_at) <= day.date:
                continue
        if not individual_stays and reservation.status == Reservation.Status.CHECKED_IN and reservation.check_out <= day.date:
            if reservation.room_count > 1 and len(room_plans) == reservation.room_count:
                departures.extend(room_plans)
            else:
                departures.append(reservation)
            continue
        balance = reservation_balance(reservation)
        if balance is None:
            problems.append((reservation, gettext_noop("Başlangıç bakiyesi girilmemiş.")))
        plans = list(reservation.room_type_plans.all())
        if not plans:
            plans = [None]
        if (
            len(room_plans) != reservation.room_count
            or {plan.room_id for plan in room_plans} != {room.pk for room in reservation.assigned_rooms}
            or sum(plan.room_count for plan in plans if plan) not in (0, reservation.room_count)
        ):
            problems.append((reservation, gettext_noop("Oda ve oda tipi planları eşleşmiyor.")))
            continue
        mapped_counts = Counter(plan.room_type_plan_id for plan in room_plans)
        has_mapping = any(plan.room_type_plan_id for plan in room_plans)
        if has_mapping and (
            None in mapped_counts
            or {plan.pk for plan in plans if plan} != set(mapped_counts)
            or any(mapped_counts[plan.pk] != plan.room_count for plan in plans if plan)
        ):
            problems.append((reservation, gettext_noop("Oda ve oda tipi planları eşleşmiyor.")))
            continue
        type_counts = Counter(plan.room_type.upper() for plan in plans if plan)
        reservation_has_unpriced = False
        reservation_has_rate_problem = False
        reservation_has_fixed_rate_problem = False
        for plan in plans:
            room_count = max(1, plan.room_count if plan else reservation.room_count)
            if has_mapping:
                plan_rooms = [
                    room_plan for room_plan in room_plans if room_plan.room_type_plan_id == plan.pk
                ]
            elif len(plans) == 1:
                plan_rooms = room_plans
            elif type_counts[plan.room_type.upper()] == 1:
                matches = [
                    room_plan for room_plan in room_plans
                    if room_plan.room.room_type.upper() == plan.room_type.upper()
                ]
                plan_rooms = matches if len(matches) == room_count else []
            else:
                plan_rooms = []
            if individual_stays:
                if not plan_rooms:
                    problems.append((reservation, gettext_noop("Oda tarihleri için fiyat planlarını odalarla eşleştirin.")))
                    continue
                plan_rooms = [
                    room_plan for room_plan in plan_rooms
                    if room_plan.effective_check_in <= day.date < room_plan.effective_check_out
                    and room_plan.effective_status == Reservation.Status.CHECKED_IN
                ]
                room_count = len(plan_rooms)
                if not room_count:
                    continue
            nightly = (
                next((rate for rate in plan.nightly_rates.all() if rate.service_date == day.date), None)
                if plan else next(
                    (rate for rate in reservation.nightly_rates.all() if rate.service_date == day.date),
                    None,
                )
            )
            daily_rate_missing = bool(plan and plan.daily_rate_enabled and nightly is None)
            charge_amount = (
                nightly.amount if nightly else (plan.price if plan else reservation.price)
            )
            charge_currency = (
                (nightly.currency or plan.currency) if nightly and plan
                else (nightly.currency or reservation.currency) if nightly
                else (plan.currency if plan else reservation.currency)
            )
            is_free = bool(nightly and nightly.is_free) or reservation.free_apply
            if (daily_rate_missing or charge_amount <= 0) and not is_free:
                unpriced_rates.append({
                    "reservation": reservation,
                    "plan": plan,
                    "room_plans": plan_rooms,
                    "amount": charge_amount,
                    "currency": charge_currency,
                    "room_count": room_count,
                })
                reservation_has_unpriced = True
                continue
            if is_free or charge_amount <= 0:
                continue

            rate, rate_date = Decimal("1"), None
            if charge_currency != "TRY":
                if (
                    charge_currency == reservation.currency
                    and reservation.exchange_rate_type != Reservation.ExchangeRateType.DAILY
                ):
                    rate, rate_date = reservation.exchange_rate, reservation.exchange_rate_date
                    if not rate:
                        reservation_has_fixed_rate_problem = True
                        continue
                else:
                    try:
                        rate, rate_date = get_tcmb_rate_for_date(charge_currency, day.date)
                    except TCMBRateUnavailable:
                        rate = None
                if not rate:
                    reservation_has_rate_problem = True
                    continue
            total = (
                charge_amount * rate * room_count
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if total <= 0 or total >= Decimal("1000000000000"):
                problems.append((reservation, gettext_noop("Hesaplanan TL tutarı geçersiz.")))
                continue
            postings.append({
                "reservation": reservation,
                "plan": plan,
                "room_plans": plan_rooms,
                "room_count": room_count,
                "currency": charge_currency,
                "rate": rate,
                "rate_date": rate_date,
                "amount": charge_amount,
                "total": total,
                "balance": balance,
            })
        if reservation_has_unpriced:
            problems.append((reservation, gettext_noop("Gecelik oda fiyatı girilmemiş.")))
        if reservation_has_rate_problem:
            problems.append((reservation, gettext_noop("Günlük TCMB kuru alınamadı.")))
        if reservation_has_fixed_rate_problem:
            problems.append((reservation, gettext_noop("Rezervasyon kuru sabitlenmemiş.")))
    return {
        "missing": missing,
        "departures": departures,
        "problems": problems,
        "postings": postings,
        "unpriced_rates": unpriced_rates,
    }


def audit_signature_data(day, snapshot):
    return {
        "date": day.date.isoformat(),
        "postings": [
            [
                row["reservation"].pk,
                row["reservation"].assigned_room_numbers,
                row["plan"].pk if row["plan"] else None,
                [
                    [
                        plan.pk, plan.room_id, plan.effective_check_in.isoformat(),
                        plan.effective_check_out.isoformat(), plan.effective_status,
                        str(plan.checked_out_at or ""),
                    ]
                    for plan in row["room_plans"]
                ],
                row["room_count"],
                row["reservation"].room_count,
                row["reservation"].guest_name,
                row["currency"],
                str(row["amount"]),
                row["reservation"].check_in.isoformat(),
                row["reservation"].check_out.isoformat(),
                row["reservation"].status,
                str(row["reservation"].no_show),
                str(row["rate"]),
                str(row["rate_date"] or ""),
                str(row["total"]),
                str(row["balance"]),
                str(row["plan"].price) if row["plan"] else str(row["reservation"].price),
                str(row["plan"].daily_rate_enabled) if row["plan"] else "",
            ]
            for row in snapshot["postings"]
        ],
    }
