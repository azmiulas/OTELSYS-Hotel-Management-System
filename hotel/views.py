import calendar
import csv
import json
import logging
import re
import secrets
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import StringIO

from django.contrib import messages
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.forms import modelformset_factory
from django.db.models import Count, F, Max, Q, Sum
from django.http import Http404, HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.cache import patch_cache_control
from django.utils.translation import gettext as _

from .forms import (
    AGENCY_NAMES, MAX_GUESTS_PER_CHECK_IN, TURKEY_DISTRICTS, ArrivalSearchForm, AssistantAvailabilityForm, CashVoucherForm, CustomerForm,
    AssistantOnlineRateForm, AssistantPreReservationForm, AuditReservationForm, CashDateForm, DepartureSearchForm, DepartedSearchForm, FolioExtendStayForm, FolioSaveForm,
    FolioInvoiceForm, FolioManualPriceForm, HousekeepingReportForm, ManualPostingForm, OpeningBalanceForm, ReservationEntryForm, ReservationForm, ReservationPlanDateForm, RoomBlockDateForm,
    ReservationStatusForm, RoomPaymentForm, GuestForm, guest_formset,
)
from .exchange_rates import TCMBRateUnavailable, get_tcmb_rate, get_tcmb_rate_for_date, get_tcmb_rates, refresh_tcmb_rates_in_background
from .ai_assistant import AssistantAIUnavailable, process_ai_message
from .project_status import is_project_status_request, project_status_reply
from .help_agent import (
    _availability_reply, add_message, confirm_pending_action, process_message,
)
from .models import (
    CURRENCY_CHOICES, CashVoucher, Customer, CustomerPhoto, DeskFolio, DeskFolioMovement, Guest, ManualPosting, NightAudit, NightAuditPosting, Reservation,
    ReservationAdditionalRoom, ReservationFolio, ReservationGuestDraft, ReservationNightlyRate, ReservationRoomPlan, ReservationRoomTypePlan,
    Room, RoomDateLock, RoomPayment, RoomTypeRate, ReservationActivityLog, WorkOrder, WorkOrderAttachment,
)
from .night_audit import (
    audit_signature_data, audit_snapshot, current_business_day, lock_business_day,
    reservation_balance, room_plan_balance, unassigned_reservation_balance,
)
from .services import (
    check_in_cancellation_error, room_plan_check_in_cancellation_error,
    room_reservation_for_today, sync_customer_to_active_guests, sync_guest_to_customer,
)
from .room_inventory import (
    ROOM_TYPE_RANKS, _room_plan_occupies, availability_options, free_rooms_for_stay,
    room_available_for_stay, tariff_schedule,
)
from .online_rates import OnlineRateUnavailable, search_online_hotel_rates
from .registration_card_pdf import UnsupportedCardText, registration_card_pdf

logger = logging.getLogger(__name__)


def _log_view_exceptions(view):
    """Write unexpected view failures to Render logs before returning HTTP 500."""
    from functools import wraps

    @wraps(view)
    def wrapped(*args, **kwargs):
        try:
            return view(*args, **kwargs)
        except Exception:
            logger.exception("OTELSYS view failure: %s", view.__name__)
            raise
    return wrapped



def _log_reservation_activity(*, reservation, user, activity_code, description="", room=None, old_value="", new_value="", reason=""):
    """Create an immutable audit event at the moment an operation succeeds."""
    ReservationActivityLog.objects.create(
        reservation=reservation,
        reservation_number=reservation.reservation_id,
        room=room,
        room_number=room.number if room else "",
        activity_code=activity_code,
        description=description,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
        user=user if getattr(user, "is_authenticated", False) else None,
        username=user.get_username() if getattr(user, "is_authenticated", False) else "SYSTEM",
    )


_RESERVATION_LOG_LABELS = {
    "guest_last_name": "Soyad",
    "guest_first_name": "Ad",
    "check_in": "Giriş Tarihi",
    "check_out": "Çıkış Tarihi",
    "check_in_time": "Giriş Saati",
    "check_out_time": "Çıkış Saati",
    "room_type": "Oda Tipi",
    "room_count": "Oda Adedi",
    "guest_count": "Yetişkin Adet",
    "children_count": "Çocuk Adet",
    "agency": "Acente",
    "agency_reference": "Acente Ref No",
    "board": "Pansiyon Tip",
    "payment_type": "Ödeme Tip",
    "source": "Rezervasyon Kaynağı",
    "credit_type": "Kredi Tip",
    "reservation_group": "Rezervasyon Grup",
    "booking_status": "Rezervasyon Durum",
    "status": "Giriş Durum",
    "room": "Oda",
    "price": "Günlük Fiyat",
    "currency": "Döviz",
    "phone": "Telefon",
    "email": "E-posta",
    "reservation_description": "Rezervasyon Açıklama",
    "ota_guest_note": "Misafir Notu",
    "commission_type": "Komisyon Tip",
    "quota": "Kontenjan",
    "free_apply": "Ücretsiz Uygula",
    "early_discount_enabled": "Erken İndirim",
    "early_discount_percent": "Erken İndirim Yüzde",
    "discount_enabled": "İndirim Uygula",
    "discount_percent": "İndirim Yüzde",
    "discount_amount": "İndirim Tutar",
    "discount_description": "İndirim Açıklaması",
    "origin_country": "Geldiği Yer",
    "no_show": "No-show",
}


def _reservation_log_value(reservation, field_name):
    field = Reservation._meta.get_field(field_name)
    value = getattr(reservation, field_name)
    if value is None or value == "":
        return ""
    if field_name == "room":
        return value.number if reservation.room_id else ""
    display_method = getattr(reservation, f"get_{field_name}_display", None)
    if callable(display_method) and field.choices:
        return str(display_method())
    if isinstance(value, (date, datetime)):
        return value.strftime("%d.%m.%Y" if isinstance(value, date) and not isinstance(value, datetime) else "%d.%m.%Y %H:%M")
    if isinstance(value, bool):
        return "Evet" if value else "Hayır"
    return str(value)


def _reservation_log_snapshot(reservation):
    return {
        field_name: _reservation_log_value(reservation, field_name)
        for field_name in _RESERVATION_LOG_LABELS
    }


def _log_reservation_snapshot(*, reservation, user, old_snapshot=None, created=False):
    new_snapshot = _reservation_log_snapshot(reservation)
    old_snapshot = old_snapshot or {}
    changes = []
    if created:
        changes.append(("Kayıt Tarih", "", timezone.localtime(reservation.created_at).strftime("%d.%m.%Y %H:%M")))
    changes.append(("Rezervasyon No", "", reservation.reservation_id)) if created else None
    for field_name, label in _RESERVATION_LOG_LABELS.items():
        new_value = new_snapshot.get(field_name, "")
        old_value = old_snapshot.get(field_name, "")
        if created:
            if new_value:
                changes.append((label, "", new_value))
        elif old_value != new_value:
            changes.append((label, old_value, new_value))
    for label, old_value, new_value in changes:
        _log_reservation_activity(
            reservation=reservation, user=user,
            activity_code="RESERVATION_CREATED" if created else "RESERVATION_UPDATED",
            room=reservation.room if reservation.room_id else None,
            description=label, old_value=str(old_value), new_value=str(new_value),
            reason="Rezervasyon oluşturuldu" if created else "Rezervasyon bilgisi değiştirildi",
        )


def _reservation_room_log_snapshot(reservation):
    return {
        plan.position: (plan.room.number if plan.room_id else "")
        for plan in reservation.room_plans.select_related("room").order_by("position")
    }


def _log_reservation_room_changes(*, reservation, user, old_snapshot=None, created=False):
    old_snapshot = old_snapshot or {}
    current = _reservation_room_log_snapshot(reservation)
    for position in sorted(set(old_snapshot) | set(current)):
        old_room = old_snapshot.get(position, "")
        new_room = current.get(position, "")
        if created and not new_room:
            continue
        if not created and old_room == new_room:
            continue
        plan = reservation.room_plans.filter(position=position).select_related("room").first()
        _log_reservation_activity(
            reservation=reservation, user=user,
            room=plan.room if plan and plan.room_id else None,
            activity_code="RESERVATION_CREATED" if created else "RESERVATION_UPDATED",
            description="Oda", old_value=old_room, new_value=new_room,
            reason="Rezervasyon oda ataması oluşturuldu" if created else "Rezervasyon oda ataması değiştirildi",
        )


def _reservation_room_type_choices():
    return sorted(
        set(Room.objects.values_list("room_type", flat=True))
        | set(Reservation.objects.values_list("room_type", flat=True))
        | set(ReservationRoomTypePlan.objects.values_list("room_type", flat=True))
    )


def _channel_room_type_choices(reservation):
    choices = list(dict.fromkeys(
        reservation.room_type_plans.order_by("position").values_list(
            "room_type", flat=True,
        )
    ))
    return choices or [reservation.room_type]


def _room_mapping_snapshot(room_plans, type_plans):
    return {
        "rooms": [[plan.pk, plan.room_id, plan.room_type_plan_id] for plan in room_plans],
        "types": [
            [plan.pk, plan.room_type, plan.room_count, str(plan.price), plan.currency]
            for plan in type_plans
        ],
    }


def _room_mapping_context(reservation):
    type_plans = list(reservation.room_type_plans.order_by("position"))
    if (
        reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
        or reservation.room_count < 2 or len(type_plans) < 2
    ):
        return {}
    room_plans = list(reservation.room_plans.select_related("room").order_by("position"))
    return {
        "mapping_room_plans": room_plans,
        "mapping_type_plans": type_plans,
        "room_mapping_signature": signing.dumps(
            _room_mapping_snapshot(room_plans, type_plans), salt="hotel.room-rate-mapping",
        ),
    }


def _room_options_snapshot(reservation, plans):
    return {
        "defaults": [
            reservation.board, reservation.credit_type, reservation.payment_type,
            str(reservation.check_in), str(reservation.check_out), reservation.status, reservation.room_count,
        ],
        "rooms": [
            [
                plan.pk, plan.room_id, plan.board, plan.credit_type, plan.payment_type,
                str(plan.check_in or ""), str(plan.check_out or ""), plan.status,
                plan.room_type_plan_id, plan.planned_guest_count,
            ]
            for plan in plans
        ],
        "prices": [
            [
                plan.pk, plan.room_count, plan.guest_count, str(plan.price), plan.currency,
                plan.daily_rate_enabled,
                [
                    [rate.service_date.isoformat(), str(rate.amount), rate.currency, rate.is_free]
                    for rate in plan.nightly_rates.all()
                ],
            ]
            for plan in reservation.room_type_plans.prefetch_related("nightly_rates").order_by("position")
        ],
    }


def _room_rate_mapping(room_plans, type_plans, *, assign_unallocated=False):
    remaining = {plan.pk: plan.room_count for plan in type_plans}
    by_id = {plan.pk: plan for plan in type_plans}
    mapping = {}
    for room_plan in room_plans:
        source = by_id.get(room_plan.room_type_plan_id)
        if source:
            mapping[room_plan.pk] = source
            remaining[source.pk] -= 1
    for room_plan in room_plans:
        if room_plan.pk in mapping:
            continue
        candidates = [
            source for source in type_plans
            if remaining[source.pk] > 0 and (
                len(type_plans) == 1
                or (room_plan.room_id and source.room_type.upper() == room_plan.room.room_type.upper())
            )
        ]
        if len(candidates) == 1:
            source = candidates[0]
            mapping[room_plan.pk] = source
            remaining[source.pk] -= 1
    if assign_unallocated:
        for room_plan in room_plans:
            if room_plan.pk in mapping or room_plan.room_id:
                continue
            source = next((source for source in type_plans if remaining[source.pk] > 0), None)
            if source:
                mapping[room_plan.pk] = source
                remaining[source.pk] -= 1
    if len(mapping) != len(room_plans) or any(remaining.values()):
        return {}
    return mapping


def _room_rate_split_error(room_plan, room_plans, mapping):
    source = mapping.get(room_plan.pk)
    if source is None:
        return _("Önce oda fiyat planlarını odalarla eşleştirin.")
    if source.room_count > 1:
        counts = [
            plan.planned_guest_count for plan in room_plans
            if mapping[plan.pk].pk == source.pk
        ]
        if any(count is None for count in counts) or sum(counts) != source.guest_count:
            return _("Önce oda başına kişi dağılımını tamamlayın.")
    return None


def _isolate_room_rate_plan(reservation, room_plan, room_plans, mapping, room_type_plan_id):
    source = mapping[room_plan.pk]
    if source.pk != room_type_plan_id:
        raise ValueError("Room type plan does not belong to the selected room plan.")
    if source.room_count > 1:
        position = reservation.room_type_plans.order_by("-position").values_list("position", flat=True).first() + 1
        isolated = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=position, room_type=source.room_type,
            room_count=1, guest_count=room_plan.planned_guest_count,
            price=source.price, currency=source.currency,
            channel_room_type=source.channel_room_type, daily_rate_enabled=source.daily_rate_enabled,
        )
        ReservationNightlyRate.objects.bulk_create([
            ReservationNightlyRate(
                reservation=reservation, room_type_plan=isolated,
                service_date=rate.service_date, amount=rate.amount,
                currency=rate.currency, is_free=rate.is_free,
            )
            for rate in source.nightly_rates.all()
        ])
        source.room_count -= 1
        source.guest_count -= room_plan.planned_guest_count
        source.save(update_fields=["room_count", "guest_count"])
        mapping[room_plan.pk] = isolated
        source = isolated
    for plan in room_plans:
        plan.room_type_plan = mapping[plan.pk]
    ReservationRoomPlan.objects.bulk_update(room_plans, ["room_type_plan"])
    return source


def _room_options_context(reservation):
    plans = list(
        reservation.room_plans.select_related("room", "reservation", "room_type_plan")
        .prefetch_related("guest_drafts").order_by("position")
    )
    type_plans = list(reservation.room_type_plans.order_by("position"))
    mapping = _room_rate_mapping(plans, type_plans)
    if reservation.room_count == 1 and not mapping:
        return _room_daily_price_rows(reservation)
    rooms = list(Room.objects.order_by("number"))
    guests = list(
        reservation.guests.only("room_plan_id", "room_id").order_by("pk")
    )
    guests_by_plan = defaultdict(int)
    for guest in guests:
        if guest.room_plan_id:
            guests_by_plan[guest.room_plan_id] += 1
        elif guest.room_id:
            matching = next((plan for plan in plans if plan.room_id == guest.room_id), None)
            if matching:
                guests_by_plan[matching.pk] += 1
        elif reservation.room_count == 1 and len(plans) == 1:
            guests_by_plan[plans[0].pk] += 1
    for plan in plans:
        plan.display_type_plan = mapping.get(plan.pk) or plan.room_type_plan
        draft_max = max((draft.slot_number for draft in plan.guest_drafts.all()), default=0)
        plan.guest_minimum = max(guests_by_plan[plan.pk], draft_max)
        requested_type = plan.display_type_plan.room_type if plan.display_type_plan else reservation.room_type
        plan.assignment_rooms = [room for room in rooms if room.room_type.upper() == requested_type.upper()]
    return {
        **_room_daily_price_rows(reservation),
        "room_option_plans": plans,
        "all_assignment_rooms": rooms,
        "room_type_choices": sorted({room.room_type for room in rooms if room.room_type}),
        "room_prices_editable": bool(mapping),
        "room_option_board_choices": sorted(
            {"", "RO", "BB", reservation.board} | {plan.board for plan in plans if plan.board}
        ),
        "room_option_credit_choices": [("", "—"), *Reservation.CreditType.choices],
        "room_option_payment_choices": [("", "—"), *Reservation.PaymentType.choices],
        "room_options_editable": reservation.status in (
            Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
        ),
        "room_options_signature": signing.dumps(
            _room_options_snapshot(reservation, plans), salt="hotel.room-options",
        ),
    }

def _populate_extension_nightly_rates(reservation, old_checkout, new_checkout):
    """Create missing nightly rates for newly added stay dates without rewriting history."""
    if not old_checkout or not new_checkout or new_checkout <= old_checkout:
        return
    extension_dates = [
        old_checkout + timedelta(days=offset)
        for offset in range((new_checkout - old_checkout).days)
    ]
    type_plans = list(
        reservation.room_type_plans.prefetch_related("nightly_rates").order_by("position")
    )
    legacy_rates = list(
        reservation.nightly_rates.filter(
            room_type_plan__isnull=True, service_date__lt=old_checkout,
        ).order_by("-service_date")
    )
    legacy_rate = legacy_rates[0] if legacy_rates else None

    if type_plans:
        sources = []
        for type_plan in type_plans:
            dated_rates = [
                rate for rate in type_plan.nightly_rates.all()
                if rate.service_date < old_checkout
            ]
            last_rate = max(dated_rates, key=lambda rate: rate.service_date) if dated_rates else None
            amount = (
                last_rate.amount if last_rate else
                type_plan.price if type_plan.price is not None else
                legacy_rate.amount if legacy_rate else
                reservation.price
            )
            currency = (
                (last_rate.currency if last_rate else "")
                or type_plan.currency
                or (legacy_rate.currency if legacy_rate else "")
                or reservation.currency
                or "TRY"
            )
            is_free = last_rate.is_free if last_rate else bool(reservation.free_apply)
            sources.append((type_plan, amount, currency, is_free))
    else:
        amount = legacy_rate.amount if legacy_rate else reservation.price
        currency = (
            (legacy_rate.currency if legacy_rate else "")
            or reservation.currency
            or "TRY"
        )
        is_free = legacy_rate.is_free if legacy_rate else bool(reservation.free_apply)
        sources = [(None, amount, currency, is_free)]

    if any(not is_free and (amount is None or amount <= 0)
           for _plan, amount, _currency, is_free in sources):
        return

    for type_plan, amount, currency, is_free in sources:
        for service_date in extension_dates:
            ReservationNightlyRate.objects.get_or_create(
                reservation=reservation,
                room_type_plan=type_plan,
                service_date=service_date,
                defaults={
                    "amount": Decimal("0") if is_free else amount,
                    "currency": currency,
                    "is_free": is_free,
                },
            )


def _room_daily_price_rows(reservation):
    plans = list(
        reservation.room_plans.select_related("room", "room_type_plan")
        .prefetch_related("room_type_plan__nightly_rates")
        .order_by("position")
    )
    type_plans = list(
        reservation.room_type_plans.prefetch_related("nightly_rates").order_by("position")
    )
    mapping = _room_rate_mapping(plans, type_plans)
    legacy_rates = {
        rate.service_date: rate
        for rate in reservation.nightly_rates.filter(room_type_plan__isnull=True)
    }
    currency_labels = dict(CURRENCY_CHOICES)
    rows = []
    totals = defaultdict(Decimal)
    incomplete = False
    for room_plan in plans:
        source = mapping.get(room_plan.pk) or room_plan.room_type_plan
        # Older single-room reservations may have a room-type price plan but
        # no direct room-plan relation. In that unambiguous case use the sole
        # reservation price plan instead of losing its nightly price.
        if source is None and len(type_plans) == 1 and len(plans) == 1:
            source = type_plans[0]
        rates = {
            rate.service_date: rate for rate in source.nightly_rates.all()
        } if source else legacy_rates
        start, end = room_plan.effective_check_in, room_plan.effective_check_out
        if not start or not end or end <= start:
            continue
        for offset in range((end - start).days):
            service_date = start + timedelta(days=offset)
            rate = rates.get(service_date)
            # Daily rates override the plan price when present. If a night has
            # no explicit override, use the saved room-plan/reservation nightly
            # price so the reservation total remains calculable.
            plan_price = source.price if source else None
            # A blank/zero legacy room-type price must not hide a valid parent
            # reservation price. Preserve an intentional free rate when set.
            fallback_price = (
                plan_price if plan_price is not None and plan_price > 0
                else reservation.price if reservation.price is not None
                else plan_price
            )
            missing_daily_rate = bool(
                source and source.daily_rate_enabled and rate is None
                and fallback_price is None
            )
            amount = rate.amount if rate else (
                None if missing_daily_rate else fallback_price
            )
            currency = (
                (rate.currency or (source.currency if source else "") or reservation.currency or "TRY")
                if rate else (source.currency if source else "") or reservation.currency or "TRY"
            )
            if amount is None:
                incomplete = True
            else:
                totals[currency] += amount
            rows.append({
                "room_plan_id": room_plan.pk,
                "position": room_plan.position,
                "first_in_room": offset == 0,
                "room_type": (
                    room_plan.room.room_type if room_plan.room
                    else source.room_type if source else reservation.room_type
                ),
                "room_number": room_plan.room.number if room_plan.room else "",
                "service_date": service_date,
                "amount": amount,
                "currency_code": currency,
                "currency": currency_labels.get(currency, currency),
            })
    total_rows = [
        {"amount": amount, "currency": currency_labels.get(currency, currency)}
        for currency, amount in sorted(totals.items())
    ] if rows and not incomplete else []
    return {
        "room_daily_price_rows": rows,
        "room_daily_price_totals": total_rows,
        "room_daily_prices_incomplete": incomplete,
        "legacy_daily_rates": {
            day.isoformat(): {"amount": str(rate.amount), "currency": rate.currency or reservation.currency}
            for day, rate in legacy_rates.items()
        } if not type_plans else {},
    }


_NEW_ROOM_FIELDS = ("check_in", "check_out", "board", "credit_type", "payment_type", "price", "currency")


def _parse_nightly_rows(start, end, dates, currencies, amounts, free_values):
    expected_dates = [
        (start + timedelta(days=offset)).isoformat() for offset in range((end - start).days)
    ]
    if not expected_dates or dates != expected_dates or not (
        len(currencies) == len(amounts) == len(free_values) == len(dates)
    ):
        return [], _("Günlük fiyat satırları konaklama tarihleriyle eşleşmiyor.")
    currency_codes = {code for code, _label in CURRENCY_CHOICES}
    parsed = []
    for service_date, currency, raw_amount, is_free in zip(dates, currencies, amounts, free_values):
        if currency not in currency_codes or is_free not in ("off", "on"):
            return [], _("Günlük fiyat döviz veya ücretsiz bilgisi geçersiz.")
        try:
            amount = Decimal("0") if is_free == "on" else Decimal(raw_amount)
        except InvalidOperation:
            return [], _("Her gece için geçerli bir fiyat girin.")
        if (
            not amount.is_finite() or amount < 0 or amount >= Decimal("100000000")
            or amount != amount.quantize(Decimal("0.01"))
            or (amount == 0) != (is_free == "on")
        ):
            return [], _("Her gece için sıfırdan büyük fiyat girin veya ücretsiz seçeneğini işaretleyin.")
        parsed.append((date.fromisoformat(service_date), currency, amount, is_free == "on"))
    return parsed, None


def _parse_room_daily_rates(raw, start, end, channel_types):
    if not raw:
        return None, None
    error = _("Odanın günlük fiyat bilgileri geçersiz.")
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        return None, error
    if (
        not isinstance(payload, dict) or type(payload.get("enabled")) is not bool
        or not isinstance(payload.get("rates"), list)
        or not isinstance(payload.get("channel_room_type"), str)
        or payload["channel_room_type"] not in channel_types
    ):
        return None, error
    if not payload["enabled"]:
        return (None, error) if payload["rates"] else (payload, None)
    rates = payload["rates"]
    if any(
        not isinstance(rate, dict)
        or any(not isinstance(rate.get(key), str) for key in ("service_date", "currency", "amount"))
        or type(rate.get("is_free")) is not bool
        for rate in rates
    ):
        return None, error
    parsed, error = _parse_nightly_rows(
        start, end, [rate["service_date"] for rate in rates],
        [rate["currency"] for rate in rates], [rate["amount"] for rate in rates],
        ["on" if rate["is_free"] else "off" for rate in rates],
    )
    if error:
        return None, error
    return {**payload, "rates": parsed}, None


def _save_room_daily_rates(reservation, room_plan, plans, mapping, payload):
    source = _isolate_room_rate_plan(reservation, room_plan, plans, mapping)
    source.nightly_rates.all().delete()
    ReservationNightlyRate.objects.bulk_create([
        ReservationNightlyRate(
            reservation=reservation, room_type_plan=source, service_date=service_date,
            currency=currency, amount=amount, is_free=is_free,
        )
        for service_date, currency, amount, is_free in payload["rates"]
    ])
    source.daily_rate_enabled = payload["enabled"]
    source.channel_room_type = payload["channel_room_type"]
    source.save(update_fields=["daily_rate_enabled", "channel_room_type"])


def _new_room_values(data):
    if data is None:
        return []
    positions = data.getlist("new_room_position")
    values = {name: data.getlist(f"new_room_{name}") for name in _NEW_ROOM_FIELDS}
    nightly = data.getlist("new_room_daily_rates")
    assigned = data.getlist("new_room_assigned_room_id")
    valid_ids = [value for value in assigned if value.isascii() and value.isdecimal() and len(value) <= 18]
    room_numbers = {str(room.pk): room.number for room in Room.objects.filter(pk__in=valid_ids)}
    return [
        {"position": position, "daily_rates": nightly[index] if index < len(nightly) else "",
         "assigned_room_id": assigned[index] if index < len(assigned) else "",
         "assigned_room_number": room_numbers.get(assigned[index], "") if index < len(assigned) else "", **{
            name: items[index] if index < len(items) else ""
            for name, items in values.items()
        }}
        for index, position in enumerate(positions)
    ]


def _new_guest_drafts(data):
    raw = data.get("new_guest_drafts", "") if data is not None else ""
    if not raw:
        return [], None
    try:
        rows = json.loads(raw)
    except (ValueError, TypeError):
        return [], _("Müşteri satırları geçersiz; bilgileri kontrol edin.")
    if not isinstance(rows, list) or len(rows) > 65535:
        return [], _("Müşteri satırları geçersiz; bilgileri kontrol edin.")
    result, seen = [], set()
    limits = {"first_name": 100, "last_name": 100, "vehicle_plate": 30}
    for row in rows:
        if not isinstance(row, dict):
            return [], _("Müşteri satırları geçersiz; bilgileri kontrol edin.")
        position, slot = row.get("position"), row.get("slot")
        if (type(position) is not int or type(slot) is not int
                or not 1 <= position <= 65535 or not 1 <= slot <= 65535
                or (position, slot) in seen):
            return [], _("Müşteri satırları geçersiz; bilgileri kontrol edin.")
        seen.add((position, slot))
        values = {}
        for field, limit in limits.items():
            value = row.get(field)
            if not isinstance(value, str) or len(value) > limit or any(
                ord(char) < 32 or ord(char) == 127 for char in value
            ):
                return [], _("Müşteri satırları geçersiz; bilgileri kontrol edin.")
            values[field] = value.strip()
        # Preserve blank rows created by "Kişi Ekle". The click increases
        # the planned guest count, and this slot must survive even if staff
        # forgets to enter the guest details before saving.
        result.append({"position": position, "slot": slot, **values})
    return result, None


def _save_new_guest_drafts(reservation, rows):
    plans = {plan.position: plan for plan in reservation.room_plans.select_for_update()}
    for plan in plans.values():
        last_draft = plan.guest_drafts.aggregate(slot=Max("slot_number"))["slot"] or 0
        if (plan.planned_guest_count is not None
                and max(last_draft, _room_plan_guest_queryset(plan).count()) > plan.planned_guest_count):
            return _("Müşteri satırları oda kişi sayılarıyla eşleşmiyor; kontrol edip tekrar deneyin.")
    for row in rows:
        plan = plans.get(row["position"])
        if (plan is None or plan.planned_guest_count is None
                or row["slot"] > plan.planned_guest_count
                or row["slot"] <= _room_plan_guest_queryset(plan).count()
                or plan.guest_drafts.filter(slot_number=row["slot"]).exists()):
            return _("Müşteri satırları oda kişi sayılarıyla eşleşmiyor; kontrol edip tekrar deneyin.")
    ReservationGuestDraft.objects.bulk_create([
        ReservationGuestDraft(
            room_plan=plans[row["position"]], slot_number=row["slot"],
            first_name=row["first_name"], last_name=row["last_name"],
            vehicle_plate=row["vehicle_plate"],
        ) for row in rows
    ])
    return None


def _parse_new_room_rows(data, type_rows, existing_count, business_date):
    names = ("position", *_NEW_ROOM_FIELDS)
    values = [data.getlist(f"new_room_{name}") for name in names]
    if not any(values):
        return [], None
    expected = [str(position) for position in range(
        existing_count + 1, sum(row["room_count"] for row in type_rows) + 1,
    )]
    if values[0] != expected or any(len(items) != len(expected) for items in values):
        return [], _("Yeni oda satırları oda adediyle eşleşmiyor; sayfayı yenileyin.")
    if "new_room_daily_rates" in data and len(data.getlist("new_room_daily_rates")) != len(expected):
        return [], _("Yeni oda satırları oda adediyle eşleşmiyor; sayfayı yenileyin.")
    if "new_room_assigned_room_id" in data and len(data.getlist("new_room_assigned_room_id")) != len(expected):
        return [], _("Yeni oda satırları oda adediyle eşleşmiyor; sayfayı yenileyin.")
    parsed = []
    for row in _new_room_values(data):
        try:
            row["check_in"] = date.fromisoformat(row["check_in"])
            row["check_out"] = date.fromisoformat(row["check_out"])
            row["price"] = Decimal(row["price"])
        except (ValueError, InvalidOperation):
            return [], _("Yeni odaların tarih ve fiyat bilgilerini kontrol edin.")
        price = row["price"]
        if (
            row["check_out"] <= row["check_in"] or row["check_in"] < business_date
            or not price.is_finite() or price < 0 or price >= Decimal("100000000")
            or price != price.quantize(Decimal("0.01"))
            or row["currency"] not in {code for code, _label in CURRENCY_CHOICES}
            or row["board"] not in {"", "RO", "BB", data.get("board", "")}
            or row["credit_type"] not in {"", *Reservation.CreditType.values}
            or row["payment_type"] not in {"", *Reservation.PaymentType.values}
        ):
            return [], _("Yeni odaların tarih, fiyat ve pansiyon bilgilerini kontrol edin.")
        row["position"] = int(row["position"])
        row["daily_rates"], error = _parse_room_daily_rates(
            row["daily_rates"], row["check_in"], row["check_out"],
            {item["room_type"] for item in type_rows},
        )
        if error:
            return [], error
        parsed.append(row)
    return parsed, None


def _sync_reservation_room_assignments(reservation, plans):
    """Keep the legacy reservation room fields aligned with ordered room plans."""
    assigned_plans = [plan for plan in sorted(plans, key=lambda item: item.position) if plan.room_id]
    primary_room = assigned_plans[0].room if assigned_plans else None
    reservation.room = primary_room
    ReservationAdditionalRoom.objects.filter(reservation=reservation).exclude(
        room_id__in=[plan.room_id for plan in assigned_plans[1:]],
    ).delete()
    for plan in assigned_plans[1:]:
        ReservationAdditionalRoom.objects.get_or_create(reservation=reservation, room=plan.room)
    return primary_room


def _save_new_room_rows(reservation, rows):
    if not rows:
        return None
    plans = list(reservation.room_plans.select_related("room").order_by("position"))
    type_plans = list(reservation.room_type_plans.order_by("position"))
    mapping = _room_rate_mapping(plans, type_plans)
    by_position = {plan.position: plan for plan in plans}
    if not mapping or any(
        row["position"] not in by_position
        or (by_position[row["position"]].room_id and row["position"] != 1)
        for row in rows
    ):
        return _("Yeni oda satırlarının fiyat eşleştirmesi değişti; sayfayı yenileyin.")
    selected_ids = [row["assigned_room_id"] for row in rows if row["assigned_room_id"]]
    if any(not value.isascii() or not value.isdecimal() or len(value) > 18 for value in selected_ids):
        return _("Her oda satırı için farklı ve geçerli bir oda seçin.")
    selected = {
        str(room.pk): room for room in Room.objects.select_for_update().filter(pk__in=selected_ids)
    }
    used_ids = {str(plan.room_id) for plan in plans if plan.room_id}
    for row in rows:
        selected_id = row["assigned_room_id"]
        if not selected_id:
            continue
        plan = by_position[row["position"]]
        room = selected.get(selected_id)
        if (not room or selected_id in used_ids or plan.room_id
                or room.room_type.upper() != mapping[plan.pk].room_type.upper()):
            return _("Her oda satırı için farklı ve geçerli bir oda seçin.")
        used_ids.add(selected_id)
        plan.room = room
    for row in rows:
        plan = by_position[row["position"]]
        error = _room_rate_split_error(plan, plans, mapping)
        if error:
            return error
        if plan.room_id and not room_available_for_stay(
            plan.room, row["check_in"], row["check_out"], ignore_reservation_id=reservation.pk,
        ):
            return _("Seçilen oda bu tarihlerde müsait değil.")
    date_overrides = any(
        row["check_in"] != by_position[row["position"]].effective_check_in
        or row["check_out"] != by_position[row["position"]].effective_check_out
        for row in rows
    )
    if date_overrides:
        for plan in plans:
            plan.check_in, plan.check_out = plan.effective_check_in, plan.effective_check_out
    for row in rows:
        plan = by_position[row["position"]]
        for name in ("board", "credit_type", "payment_type"):
            setattr(plan, name, row[name])
        if date_overrides:
            plan.check_in, plan.check_out = row["check_in"], row["check_out"]
        source = mapping[plan.pk]
        if row["price"] != source.price or row["currency"] != source.currency:
            source = _isolate_room_rate_plan(reservation, plan, plans, mapping)
            source.price, source.currency = row["price"], row["currency"]
            source.daily_rate_enabled = False
            source.save(update_fields=["price", "currency", "daily_rate_enabled"])
            source.nightly_rates.all().delete()
        if row["daily_rates"] is not None:
            _save_room_daily_rates(reservation, plan, plans, mapping, row["daily_rates"])
    ReservationRoomPlan.objects.bulk_update(
        plans, ["room", "check_in", "check_out", "board", "credit_type", "payment_type"],
    )
    reservation.check_in = min(plan.effective_check_in for plan in plans)
    reservation.check_out = max(plan.effective_check_out for plan in plans)
    _sync_reservation_room_assignments(reservation, plans)
    reservation.save(update_fields=["room", "check_in", "check_out"])
    for plan in plans:
        if plan.room_id:
            Guest.objects.filter(reservation=reservation, room_plan=plan).update(room_id=plan.room_id)
    return None


def _parse_room_type_plan_rows(data, *, fallback=None, reservation=None):
    names = (
        "room_type_plan_room_type", "room_type_plan_room_count",
        "room_type_plan_guest_count", "room_type_plan_price",
        "room_type_plan_currency", "room_type_plan_id",
    )
    values = [data.getlist(name) for name in names]
    has_ids = bool(values[-1])
    if not any(values):
        if fallback is None:
            return None, None
        rows = [{
            "room_type": fallback["room_type"],
            "room_count": fallback["room_count"],
            "guest_count": fallback["guest_count"],
            "price": fallback["price"],
            "currency": fallback["currency"],
            "pk": "",
        }]
    else:
        if not values[0] or len(values[0]) > 50 or any(
            len(items) != len(values[0]) for items in values[:-1]
        ):
            return None, _("Her oda tipi satırını kontrol edip yeniden deneyin.")
        if not has_ids:
            values[-1] = [""] * len(values[0])
        elif len(values[-1]) != len(values[0]):
            return None, _("Her oda tipi satırını kontrol edip yeniden deneyin.")
        rows = []
        room_types = set(_reservation_room_type_choices())
        currencies = {currency for currency, _label in CURRENCY_CHOICES}
        used_plan_ids = set()
        existing_plan_ids = (
            {str(pk) for pk in reservation.room_type_plans.values_list("pk", flat=True)}
            if reservation else set()
        )
        for room_type, rooms, guests, raw_price, currency, plan_id in zip(*values):
            if room_type not in room_types:
                return None, _("Geçerli bir oda tipi seçin.")
            if plan_id and (
                reservation is None or plan_id not in existing_plan_ids or plan_id in used_plan_ids
            ):
                return None, _("Oda tipi planı değişti; sayfayı yenileyip tekrar deneyin.")
            if not rooms.isascii() or not rooms.isdecimal() or not 1 <= int(rooms) <= 65535:
                return None, _("Oda adedi 1 veya daha büyük olmalıdır.")
            if not guests.isascii() or not guests.isdecimal() or int(guests) > 65535:
                return None, _("Kişi adedi sıfır veya daha büyük olmalıdır.")
            try:
                price = Decimal(raw_price)
            except InvalidOperation:
                return None, _("Geçerli bir gecelik fiyat girin.")
            if (
                not price.is_finite() or price < 0
                or price >= Decimal("100000000")
                or price != price.quantize(Decimal("0.01"))
            ):
                return None, _("Fiyat sıfır veya daha büyük olmalı ve en fazla iki ondalık basamak içermelidir.")
            if currency not in currencies:
                return None, _("Geçerli bir para birimi seçin.")
            rows.append({
                "room_type": room_type,
                "room_count": int(rooms),
                "guest_count": int(guests),
                "price": price,
                "currency": currency,
                "pk": plan_id,
            })
            if plan_id:
                used_plan_ids.add(plan_id)
        if reservation:
            retained_plan_ids = (
                used_plan_ids if has_ids else {
                    str(plan.pk) for plan in reservation.room_type_plans.order_by("position")[:len(rows)]
                }
            )
            if reservation.room_type_plans.exclude(
                pk__in=retained_plan_ids,
            ).filter(audit_postings__isnull=False).exists():
                return None, _("Gün sonu kaydı bulunan oda tipi satırı silinemez.")

    total_rooms = sum(row["room_count"] for row in rows)
    total_guests = sum(row["guest_count"] for row in rows)
    if reservation and ReservationGuestDraft.objects.filter(room_plan__reservation=reservation).exists():
        existing = list(reservation.room_type_plans.order_by("position"))
        retained = ({str(row["pk"]): row for row in rows if row.get("pk")} if has_ids else {
            str(old.pk): row for old, row in zip(existing, rows)
        })
        if any(
            str(old.pk) not in retained
            or retained[str(old.pk)]["room_count"] < old.room_count
            or retained[str(old.pk)]["guest_count"] < old.guest_count
            for old in existing
        ):
            return None, _("Taslak müşteri satırları varken oda tipi dağılımı değiştirilemez.")
    if not 1 <= total_rooms <= 65535 or not 1 <= total_guests <= 65535:
        return None, _("Toplam oda ve kişi adedi 1 ile 65535 arasında olmalıdır.")
    return rows, None


def _apply_room_type_plan_totals(data, rows):
    data["room_type"] = rows[0]["room_type"]
    data["room_count"] = sum(row["room_count"] for row in rows)
    data["guest_count"] = sum(row["guest_count"] for row in rows)
    data["price"] = rows[0]["price"]
    data["currency"] = rows[0]["currency"]


def _save_room_type_plans(reservation, rows):
    existing = list(reservation.room_type_plans.order_by("position"))
    previous_mapping = {
        plan_id: source.pk for plan_id, source in _room_rate_mapping(
            list(reservation.room_plans.select_related("room").filter(
                position__lte=sum(plan.room_count for plan in existing),
            ).order_by("position")),
            existing,
        ).items()
    }
    preserve_distribution = (
        len(existing) == len(rows)
        and all(
            old.room_count == row["room_count"] and old.guest_count == row["guest_count"]
            and (not row.get("pk") or str(old.pk) == str(row["pk"]))
            for old, row in zip(existing, rows)
        )
        and reservation.has_complete_room_guest_distribution
    )
    has_plan_ids = any(row.get("pk") for row in rows)
    if has_plan_ids:
        ReservationRoomTypePlan.objects.filter(
            reservation=reservation,
        ).update(position=F("position") + 1000)
    existing_by_id = {str(plan.pk): plan for plan in existing}
    plans = []
    for position, row in enumerate(rows, start=1):
        plan_id = row.get("pk")
        if has_plan_ids:
            plan = existing_by_id.pop(plan_id, None) if plan_id else None
        else:
            plan = existing[position - 1] if position <= len(existing) else None
        old_room_type = plan.room_type if plan else None
        if plan is None:
            plan = ReservationRoomTypePlan(reservation=reservation, position=position)
        elif plan.currency != row["currency"]:
            plan.nightly_rates.all().delete()
            plan.daily_rate_enabled = False
        for field in ("room_type", "room_count", "guest_count", "price", "currency"):
            setattr(plan, field, row[field])
        if not plan.channel_room_type or plan.channel_room_type == old_room_type:
            plan.channel_room_type = row["room_type"]
        plan.position = position
        plan.save()
        plans.append(plan)
    allowed_channel_types = {row["room_type"] for row in rows}
    for plan in plans:
        if plan.channel_room_type not in allowed_channel_types:
            plan.channel_room_type = plan.room_type
            plan.save(update_fields=["channel_room_type"])
    if has_plan_ids and existing_by_id:
        ReservationRoomTypePlan.objects.filter(pk__in=[
            plan.pk for plan in existing_by_id.values()
        ]).delete()
    ReservationRoomTypePlan.objects.filter(
        reservation=reservation, position__gt=len(rows),
    ).delete()

    room_plans = list(reservation.room_plans.select_related("room").order_by("position"))
    if len(room_plans) > max(1, reservation.room_count):
        surplus = room_plans[max(1, reservation.room_count):]
        # A room plan for a room that is no longer assigned is stale after a
        # room replacement. Remove it when it has no guest or financial history;
        # retain protected historical plans rather than cascading/deleting money.
        assigned_room_ids = {room.pk for room in reservation.assigned_rooms}
        stale_ids = [
            plan.pk for plan in surplus
            if plan.room_id is None or plan.room_id not in assigned_room_ids
        ]
        if stale_ids:
            ReservationRoomPlan.objects.filter(pk__in=stale_ids).exclude(
                guests__isnull=False,
            ).exclude(
                guest_drafts__isnull=False,
            ).exclude(
                folios__isnull=False,
            ).exclude(
                payments__isnull=False,
            ).exclude(
                manual_postings__isnull=False,
            ).exclude(
                audit_postings__isnull=False,
            ).exclude(
                folio_transfers__isnull=False,
            ).delete()
        room_plans = list(reservation.room_plans.order_by("position"))
    if not existing:
        position = 0
        for type_plan in plans:
            for room_plan in room_plans[position:position + type_plan.room_count]:
                room_plan.room_type_plan = type_plan
            position += type_plan.room_count
    else:
        by_id = {plan.pk: plan for plan in plans}
        for room_plan in room_plans:
            if not room_plan.room_type_plan_id and previous_mapping.get(room_plan.pk) in by_id:
                room_plan.room_type_plan = by_id[previous_mapping[room_plan.pk]]
    mapping = _room_rate_mapping(room_plans, plans, assign_unallocated=True)
    if not preserve_distribution:
        position = 0
        for source in plans:
            group = [
                plan for plan in room_plans if mapping[plan.pk].pk == source.pk
            ] if mapping else room_plans[position:position + source.room_count]
            position += source.room_count
            retained = [
                plan for plan in group if previous_mapping.get(plan.pk) == source.pk
            ]
            newcomers = [plan for plan in group if plan not in retained]
            guest_count = source.guest_count
            minimum_counts = [
                max(
                    _room_plan_guest_queryset(plan).count(),
                    plan.guest_drafts.aggregate(slot=Max("slot_number"))["slot"] or 0,
                )
                for plan in group
            ]
            if group and ((retained and newcomers) or any(minimum_counts)):
                if sum(minimum_counts) <= guest_count:
                    allocations = minimum_counts
                    while sum(allocations) < guest_count:
                        index = min(range(len(allocations)), key=allocations.__getitem__)
                        allocations[index] += 1
                    for plan, count in zip(group, allocations):
                        plan.planned_guest_count = count
                    group = []
                else:
                    for plan in newcomers:
                        plan.planned_guest_count = 0
                    group = []
            if group:
                quotient, remainder = divmod(guest_count, len(group))
                for index, plan in enumerate(group):
                    plan.planned_guest_count = quotient + (1 if index < remainder else 0)
        ReservationRoomPlan.objects.bulk_update(room_plans, ["planned_guest_count"])
    if mapping:
        for room_plan in room_plans:
            room_plan.room_type_plan = mapping[room_plan.pk]
        ReservationRoomPlan.objects.bulk_update(room_plans, ["room_type_plan"])
    return plans


def _room_type_plan_context(reservation=None, *, form=None, rows=None):
    if reservation:
        plans = list(
            reservation.room_type_plans.prefetch_related("nightly_rates").order_by("position")
        )
        if plans:
            # A legacy single-room reservation may have its nightly amount
            # saved on Reservation.price while the newer room-type plan still
            # carries the model's default zero. Surface that value in the
            # authoritative Room Type price field as well as in calculations.
            single_legacy_price = (
                reservation.price
                if len(plans) == 1
                and plans[0].price == 0
                and reservation.price is not None
                and reservation.price > 0
                and not plans[0].daily_rate_enabled
                else None
            )
            return [{
                "pk": plan.pk,
                "position": plan.position,
                "room_type": plan.room_type,
                "room_count": plan.room_count,
                "guest_count": plan.guest_count,
                "price": (
                    single_legacy_price
                    if plan.pk == plans[0].pk and single_legacy_price is not None
                    else plan.price
                ),
                "currency": plan.currency or (
                    reservation.currency if single_legacy_price is not None else plan.currency
                ),
                "channel_room_type": plan.channel_room_type or plan.room_type,
                "daily_rate_enabled": plan.daily_rate_enabled,
                "daily_rates_json": json.dumps({
                    rate.service_date.isoformat(): {
                        "amount": str(rate.amount),
                        "currency": rate.currency or plan.currency,
                        "is_free": rate.is_free,
                    }
                    for rate in plan.nightly_rates.all()
                }),
            } for plan in plans]
        return [{
            "pk": "",
            "position": 1,
            "room_type": reservation.room_type,
            "room_count": reservation.room_count,
            "guest_count": reservation.guest_count,
            "price": reservation.price,
            "currency": reservation.currency,
            "channel_room_type": reservation.room_type,
            "daily_rate_enabled": False,
            "daily_rates_json": "{}",
        }]
    if rows:
        return [{
            **row,
            "pk": row.get("pk", ""),
            "position": row.get("position", index),
            "daily_rate_enabled": row.get("daily_rate_enabled", False),
            "channel_room_type": row.get("channel_room_type", row["room_type"]),
            "daily_rates_json": row.get("daily_rates_json", "{}"),
        } for index, row in enumerate(rows, start=1)]
    if form is None:
        return []
    return [{
        "room_type": form["room_type"].value() or "",
        "room_count": form["room_count"].value() or 1,
        "guest_count": form["guest_count"].value() or 1,
        "price": form["price"].value() or 0,
        "currency": form["currency"].value() or "TRY",
        "position": 1,
        "pk": "",
        "daily_rate_enabled": False,
        "daily_rates_json": "{}",
    }]


def _financial_room_plan(reservation, form):
    plans = reservation.room_plans.select_for_update()
    selected = form.cleaned_data.get("room_plan")
    if selected:
        return plans.filter(pk=selected.pk, room_id=selected.room_id).first()
    if reservation.room_count != 1:
        return None
    plans = list(plans[:2])
    return plans[0] if len(plans) == 1 else None


def _financial_room_id(request):
    value = request.GET.get("room", "")
    return int(value) if value.isascii() and value.isdecimal() and len(value) <= 18 else None


def _financial_room_plan_for_request(reservation, request):
    room_id = _financial_room_id(request)
    plans = reservation.room_plans.select_related("room").all()
    if room_id is not None:
        return plans.filter(room_id=room_id).first()
    if reservation.room_count == 1:
        return plans.first() if plans.count() == 1 else None
    return None


def _financial_balance_for_request(reservation, request):
    plan = _financial_room_plan_for_request(reservation, request)
    return room_plan_balance(plan) if plan else reservation_balance(reservation)


@login_required
def help_assistant(request):
    history = request.session.get("help_agent_history", [])
    pending = request.session.get("help_agent_pending")
    business_date = current_business_day().date
    availability_form = AssistantAvailabilityForm(initial={
        "check_in": business_date,
        "check_out": business_date + timedelta(days=1),
    })
    online_rate_form = AssistantOnlineRateForm(initial={
        "check_in": business_date,
        "check_out": business_date + timedelta(days=1),
        "adults": 2,
    })
    online_rate_result = None
    online_rate_error = None
    pre_reservation_form = AssistantPreReservationForm(business_date=business_date)

    if request.method == "POST":
        action = request.POST.get("action")
        if action in ("confirm", "confirm_paid", "confirm_free", "cancel"):
            token = request.POST.get("token", "")
            if (
                not pending or not token.isascii()
                or not secrets.compare_digest(token, pending.get("token", ""))
            ):
                history = add_message(
                    history, "assistant",
                    _("Onay isteği geçersiz veya süresi dolmuş. İşlemi yeniden başlatın."),
                )
            elif action == "cancel":
                request.session.pop("help_agent_pending", None)
                pending = None
                history = add_message(history, "assistant", _("İşlem iptal edildi; hiçbir değişiklik yapılmadı."))
            else:
                result = confirm_pending_action(pending, decision=action)
                request.session.pop("help_agent_pending", None)
                pending = None
                history = add_message(history, "assistant", result)
        elif action == "send":
            message = request.POST.get("message", "").strip()
            request.session.pop("help_agent_pending", None)
            pending = None
            if not message:
                history = add_message(history, "assistant", _("Mesajınızı yazın."))
            elif len(message) > 500:
                history = add_message(history, "assistant", _("Mesaj en fazla 500 karakter olabilir."))
            else:
                history = add_message(history, "user", message)
                # Project-status questions are local, deterministic replies.
                # Handle them before either Gemini or the fallback help-agent path.
                if is_project_status_request(message):
                    reply = project_status_reply()
                elif settings.GEMINI_API_KEY:
                    try:
                        reply = process_ai_message(message, request.session, business_date)
                    except AssistantAIUnavailable as error:
                        reply = str(error)
                else:
                    reply = process_message(message, request.session)
                history = add_message(history, "assistant", reply)
                pending = request.session.get("help_agent_pending")
        elif action == "availability":
            request.session.pop("help_agent_pending", None)
            pending = None
            availability_form = AssistantAvailabilityForm(request.POST)
            if availability_form.is_valid():
                data = availability_form.cleaned_data
                reply, _result = _availability_reply(
                    data["room_type"], data["check_in"], data["check_out"]
                )
                history = add_message(history, "user", (
                    _("%(type)s müsaitliği: %(dates)s") % {
                        "type": data["room_type"],
                        "dates": f"{data['check_in']:%d.%m.%Y}–{data['check_out']:%d.%m.%Y}",
                    }
                ))
                history = add_message(history, "assistant", reply)
        elif action == "online_rates":
            request.session.pop("help_agent_pending", None)
            pending = None
            online_rate_form = AssistantOnlineRateForm(
                request.POST, business_date=business_date,
            )
            if online_rate_form.is_valid():
                data = online_rate_form.cleaned_data
                try:
                    online_rate_result = search_online_hotel_rates(
                        data["check_in"], data["check_out"], data["adults"],
                    )
                    online_rate_result.update({
                        "check_in": data["check_in"],
                        "check_out": data["check_out"],
                        "adults": data["adults"],
                        "fetched_at": timezone.localtime(),
                    })
                except OnlineRateUnavailable as error:
                    online_rate_error = str(error)
        elif action == "pre_reservation_preview":
            request.session.pop("help_agent_pending", None)
            pending = None
            pre_reservation_form = AssistantPreReservationForm(
                request.POST, business_date=business_date,
            )
            if pre_reservation_form.is_valid():
                data = pre_reservation_form.cleaned_data
                rates = tariff_schedule(data["room_type"], data["check_in"], data["check_out"])
                if not rates:
                    history = add_message(
                        history, "assistant",
                        _("Ön rezervasyon oluşturulmadı; bu aralık için eksiksiz sezon tarifesi bulunamadı."),
                    )
                else:
                    availability_text, result = _availability_reply(
                        data["room_type"], data["check_in"], data["check_out"],
                    )
                    pending = {
                        "token": secrets.token_hex(16),
                        "kind": "pre_reservation",
                        "room_count": 1,
                        **{
                            key: value.isoformat() if hasattr(value, "isoformat") else value
                            for key, value in data.items()
                        },
                        "nightly_rates": [
                            {
                                "service_date": row["service_date"].isoformat(),
                                "amount": str(row["amount"]),
                            }
                            for row in rates
                        ],
                    }
                    request.session["help_agent_pending"] = pending
                    warning = _(" Bu kayıt ön ödemesiz oluşturulacağı için garantili olmayacak.")
                    history = add_message(
                        history,
                        "assistant",
                        _("Ön rezervasyon taslağı: %(first_name)s %(last_name)s, 1 × %(type)s, "
                          "%(dates)s. %(availability)s%(warning)s Oluşturmayı onaylayın.") % {
                            "first_name": data["guest_first_name"], "last_name": data["guest_last_name"],
                            "type": data["room_type"],
                            "dates": f"{data['check_in']:%d.%m.%Y}–{data['check_out']:%d.%m.%Y}",
                            "availability": availability_text, "warning": warning,
                        },
                    )
        request.session["help_agent_history"] = history

    pending = request.session.get("help_agent_pending")

    return render(request, "hotel/help_assistant.html", {
        "history": history,
        "ai_enabled": bool(settings.GEMINI_API_KEY),
        "pending": pending,
        "availability_form": availability_form,
        "online_rate_form": online_rate_form,
        "online_rate_result": online_rate_result,
        "online_rate_error": online_rate_error,
        "room_types": Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type"),
        "pre_reservation_form": pre_reservation_form,
    })


def customer_completed_stay_counts(guests):
    """Return completed, distinct reservation counts for the customers in this room."""
    customer_ids = {guest.customer_id for guest in guests if getattr(guest, "customer_id", None)}
    identity_numbers = {
        guest.turkish_identity_number.strip()
        for guest in guests
        if not getattr(guest, "customer_id", None)
        and getattr(guest, "turkish_identity_number", "").strip()
    }
    counts = defaultdict(int)
    if customer_ids:
        rows = (
            Guest.objects.filter(
                customer_id__in=customer_ids,
                reservation__status=Reservation.Status.CHECKED_OUT,
            )
            .values("customer_id")
            .annotate(stay_count=Count("reservation_id", distinct=True))
        )
        counts.update({row["customer_id"]: row["stay_count"] for row in rows})
    if identity_numbers:
        rows = (
            Guest.objects.filter(
                customer__isnull=True,
                turkish_identity_number__in=identity_numbers,
                reservation__status=Reservation.Status.CHECKED_OUT,
            )
            .values("turkish_identity_number")
            .annotate(stay_count=Count("reservation_id", distinct=True))
        )
        counts.update({row["turkish_identity_number"]: row["stay_count"] for row in rows})
    return counts


def registration_card_room_guests(reservation, room_id):
    guests = list(reservation.guests.all())
    room_ids = {room.pk for room in reservation.assigned_rooms}
    if (
        len(room_ids) != reservation.room_count
        or room_id not in room_ids
        or len(guests) != reservation.guest_count
        or any(guest.room_id not in room_ids for guest in guests)
    ):
        return None
    room_guests = [guest for guest in guests if guest.room_id == room_id]
    return room_guests or None


@login_required
def rooms_dashboard(request):
    # Every hotel staff role starts from the shared room plan. RoleAccessMiddleware
    # controls which room actions and operational modules each role may use.
    business_day = current_business_day()
    rooms = list(Room.objects.all())
    reservations = list(
        Reservation.objects.filter(
            Q(room__isnull=False)
            | Q(additional_room_assignments__isnull=False)
            | Q(room_plans__room__isnull=False),
        ).filter(
            Q(status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN])
            | Q(status=Reservation.Status.CHECKED_OUT, checked_in_on=business_day.date)
            | Q(status=Reservation.Status.CHECKED_OUT, checked_out_on=business_day.date),
        ).select_related("room").prefetch_related(
            "guests", "payments", "additional_room_assignments__room", "room_plans__room",
        ).distinct()
    )
    room_guests_by_room = defaultdict(list)
    active_room_guests = _unique_active_room_guests(
        Guest.objects.filter(
            room_id__in=[room.pk for room in rooms],
            reservation__status=Reservation.Status.CHECKED_IN,
            checked_out_at__isnull=True,
        ).select_related("customer").order_by("created_at", "pk")
    )
    for guest in active_room_guests:
        room_guests_by_room[guest.room_id].append(guest)
    reservations_by_room = defaultdict(list)
    for reservation in reservations:
        # ReservationRoomPlan is an authoritative room assignment source.
        # Include its rooms even when the legacy Reservation.room field is empty.
        assigned_room_ids = set()
        if reservation.room_id:
            assigned_room_ids.add(reservation.room_id)
        assigned_room_ids.update(
            assignment.room_id
            for assignment in reservation.additional_room_assignments.all()
            if assignment.room_id
        )
        assigned_room_ids.update(
            plan.room_id
            for plan in reservation.room_plans.all()
            if plan.room_id
        )
        for assigned_room_id in assigned_room_ids:
            reservations_by_room[assigned_room_id].append(reservation)
    active_ooo_by_room = {
        order.room_id: order
        for order in WorkOrder.objects.filter(
            completed=False, service_status=WorkOrder.ServiceStatus.OOO,
        ).select_related("room").order_by("-created_at", "-pk")
    }
    latest_work_order_by_room = {}
    for order in WorkOrder.objects.select_related("room").order_by("-created_at", "-pk"):
        latest_work_order_by_room.setdefault(order.room_id, order)
    room_cards = []
    for room in rooms:
        candidates = []
        for reservation in reservations_by_room[room.pk]:
            plan = next((p for p in reservation.room_plans.all() if p.room_id == room.pk), None)
            status = plan.effective_status if plan else reservation.status
            start = plan.effective_check_in if plan else reservation.check_in
            end = plan.effective_check_out if plan else reservation.check_out
            candidates.append((reservation, plan, status, start, end))
        active = [
            item for item in candidates
            if item[2] == Reservation.Status.CHECKED_IN
            or (
                item[2] == Reservation.Status.RESERVED
                and item[3] <= business_day.date <= item[4]
            )
        ]
        active.sort(key=lambda item: (item[2] == Reservation.Status.CHECKED_IN, item[0].pk), reverse=True)
        selected = active[0] if active else None
        displayed_room_guests = list(room_guests_by_room[room.pk])
        if selected and selected[2] == Reservation.Status.CHECKED_IN:
            owner_first = selected[0].guest_first_name.strip()
            owner_last = selected[0].guest_last_name.strip()
            reservation_has_guest_records = bool(selected[0].guests.all())
            owner_is_assigned_to_another_room = any(
                guest.room_id != room.pk
                and guest.first_name.strip().casefold() == owner_first.casefold()
                and guest.last_name.strip().casefold() == owner_last.casefold()
                for guest in active_room_guests
            ) if owner_first or owner_last else False
            if (
                (owner_first or owner_last)
                and selected[0].guest_name.strip().casefold() != "oda blokaj"
                # Reservation holder/group labels are never extra guests
                # when the reservation already has real Guest records, even if
                # those records are assigned to a different room.
                and not reservation_has_guest_records
                and not owner_is_assigned_to_another_room
            ):
                displayed_room_guests.insert(0, {
                    "first_name": selected[0].guest_first_name,
                    "last_name": selected[0].guest_last_name,
                })
        room_cards.append({
            "room": room,
            "work_order": latest_work_order_by_room.get(room.pk),
            "active_work_order": active_ooo_by_room.get(room.pk),
            "reservations": reservations_by_room[room.pk],
            "room_guests": displayed_room_guests,
            "candidates": candidates,
            "reservation": selected[0] if selected else None,
            "room_plan": selected[1] if selected else None,
            "room_status": selected[2] if selected else None,
            "room_check_in": selected[3] if selected else None,
            "room_check_out": selected[4] if selected else None,
            "has_arrival": any(item[2] == Reservation.Status.RESERVED and item[3] == business_day.date for item in candidates),
            "has_reservation": any(item[2] in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN) for item in candidates),
        })
    counts = defaultdict(int)
    child_age_cutoff = timezone.localdate()
    try:
        child_age_cutoff = child_age_cutoff.replace(year=child_age_cutoff.year - 11)
    except ValueError:
        child_age_cutoff = date(child_age_cutoff.year - 11, 2, 28)
    counts["departed"] = sum(
        status == Reservation.Status.CHECKED_OUT
        and (plan.checked_out_on if plan and plan.status else reservation.checked_out_on) == business_day.date
        for item in room_cards for reservation, plan, status, _start, _end in item["candidates"]
    )
    for item in room_cards:
        reservation = item["reservation"]
        occupied = item["room_status"] == Reservation.Status.CHECKED_IN
        reserved = item["room_status"] == Reservation.Status.RESERVED
        vacant = not occupied and not reserved and not item["has_arrival"]
        item["occupied"] = occupied
        item["reserved"] = reserved
        item["arrived"] = any(
            (plan.checked_in_on if plan and plan.status else candidate.checked_in_on) == business_day.date
            and status in (Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT)
            for candidate, plan, status, _start, _end in item["candidates"]
        )
        item["departing"] = occupied and item["room_check_out"] <= business_day.date
        item["checkout_balance"] = Decimal("0")
        if item["departing"] and reservation:
            # Match the balance used by the corresponding checkout flow. A single-room
            # reservation uses its complete reservation balance; multi-room stays are
            # evaluated strictly against the selected room plan.
            item["checkout_balance"] = (
                room_plan_balance(item["room_plan"])
                if reservation.room_count > 1 and item["room_plan"]
                else reservation_balance(reservation)
            )
        item["has_positive_checkout_balance"] = (
            item["departing"] and item["checkout_balance"] > Decimal("0")
        )
        actual_room_guest_count = len(item["room_guests"])
        item["guest_count"] = actual_room_guest_count if occupied else 0
        # Count completed stays once per reservation, never once per guest row.
        stay_counts = customer_completed_stay_counts(item["room_guests"])
        item["guest_stay_counts"] = [
            {
                # The dashboard may prepend a lightweight reservation-name
                # dictionary when check-in is complete but no Guest card exists.
                # Keep that display-only entry compatible with saved Guest rows.
                "name": f"{getattr(guest, 'first_name', '') or ''} {getattr(guest, 'last_name', '') or ''}".strip(),
                "count": (
                    stay_counts.get(getattr(guest, "customer_id", None), 0)
                    if getattr(guest, "customer_id", None)
                    else stay_counts.get(
                        (getattr(guest, "turkish_identity_number", "") or "").strip(), 0,
                    )
                ),
            }
            for guest in item["room_guests"]
        ] if occupied else []
        item["total_stay_count"] = max(
            (entry["count"] for entry in item["guest_stay_counts"]), default=0
        )
        item["display_guest_count"] = (
            actual_room_guest_count
            if actual_room_guest_count
            else item["room_plan"].planned_guest_count
            if item["room_plan"] and item["room_plan"].planned_guest_count is not None
            else reservation.guest_count if reservation else 0
        )
        actual_room_guests = room_guests_by_room[room.pk]
        guest_ages = []
        birthday_guests = []
        for guest in actual_room_guests:
            birth_date = getattr(guest, "birth_date", None)
            if not birth_date:
                continue
            if (birth_date.month, birth_date.day) == (business_day.date.month, business_day.date.day):
                birthday_guests.append(guest)
            age = business_day.date.year - birth_date.year - (
                (business_day.date.month, business_day.date.day) < (birth_date.month, birth_date.day)
            )
            guest_ages.append(age)
        known_child_count = sum(age < 18 for age in guest_ages)
        # For a single-room stay with no completed guest cards, retain the
        # reservation's declared child count rather than hiding the warning.
        if occupied and not guest_ages and reservation and reservation.room_count == 1:
            known_child_count = reservation.children_count
        item["children_count"] = known_child_count if occupied else 0
        item["has_birthday_guest"] = bool(occupied and birthday_guests)
        item["has_child_guest"] = bool(occupied and known_child_count)
        item["has_baby_guest"] = bool(occupied and any(age < 2 for age in guest_ages))
        counts["all"] += 1
        counts["occupied"] += occupied
        counts["vacant"] += vacant
        counts["blocked"] += item["has_arrival"]
        counts["guests"] += item["guest_count"]
        counts["children"] += sum(
            1 for guest in actual_room_guests
            if getattr(guest, "birth_date", None) and guest.birth_date > child_age_cutoff
        )
        counts["arrivals"] += item["has_arrival"]
        counts["arrived"] += item["arrived"]
        counts["departing"] += item["departing"]
        counts["staying"] += occupied
        status = item["room"].housekeeping_status
        if status == Room.HousekeepingStatus.DND:
            counts["dnd"] += 1
        elif occupied or vacant:
            counts[f"{status}_{'occupied' if occupied else 'vacant'}"] += 1
        if reservation:
            item["check_in_cancel_error"] = (
                room_plan_check_in_cancellation_error(item["room_plan"], business_day.date)
                if reservation.room_count > 1
                else check_in_cancellation_error(reservation, business_day.date)
            )
            item["registration_card_available"] = (
                reservation.room_count == 1
                or registration_card_room_guests(reservation, item["room"].pk) is not None
            )
    # Count a reservation as a future arrival only while at least one room
    # plan is still waiting for check-in. The parent reservation can remain
    # RESERVED while individual room plans have already checked in.
    arrival_candidates = Reservation.objects.filter(
        status=Reservation.Status.RESERVED,
        check_in=business_day.date,
    ).prefetch_related("room_plans")
    counts["arrivals"] = sum(
        1 for candidate in arrival_candidates
        if (
            not candidate.room_plans.all()
            or len(candidate.room_plans.all()) < max(1, candidate.room_count)
            or any(
                (plan.status or candidate.status) == Reservation.Status.RESERVED
                for plan in candidate.room_plans.all()
            )
        )
    )
    # Keep the room-panel child counter identical to the active-guests dashboard query.
    # This counts the same checked-in guest records that the age=child link displays.
    counts["children"] = Guest.objects.filter(
        Q(room_plan__status=Reservation.Status.CHECKED_IN)
        | Q(
            room_plan__isnull=True,
            reservation__status=Reservation.Status.CHECKED_IN,
        )
        | Q(
            room_plan__status__isnull=True,
            reservation__status=Reservation.Status.CHECKED_IN,
        )
    ).filter(
        Q(room__isnull=False)
        | Q(room_plan__room__isnull=False)
        | Q(reservation__room__isnull=False)
    ).filter(
        birth_date__gt=child_age_cutoff,
    ).distinct().count()
    return render(request, "hotel/rooms.html", {
        "room_cards": room_cards,
        "business_day": business_day,
        "room_counts": counts,
        "is_housekeeping_manager": request.user.groups.filter(name="housekeeping_manager").exists(),
    })


@login_required
@require_GET
def room_financial_statistics(request):
    """Return realized room revenue and reservation booking value for the business day."""
    business_date = current_business_day().date
    currency = (request.GET.get("currency") or "EUR").upper()
    valid_currencies = {code for code, _label in CURRENCY_CHOICES}
    if currency not in valid_currencies:
        currency = "EUR"

    postings = NightAuditPosting.objects.filter(audit__date=business_date)
    posting_totals = postings.aggregate(
        revenue_try=Sum("total_try"),
        sold_room_nights=Sum("room_count"),
    )
    room_revenue_try = posting_totals["revenue_try"] or Decimal("0")
    sold_room_nights = posting_totals["sold_room_nights"] or 0

    # Before the day-end posting exists, calculate today's room-night revenue
    # from the saved nightly rate schedule for rooms actually staying today.
    if not postings.exists():
        active_stays = Reservation.objects.filter(
            check_in__lte=business_date,
            check_out__gt=business_date,
        ).exclude(status=Reservation.Status.CANCELLED).prefetch_related(
            "room_plans__room_type_plan__nightly_rates",
            "room_type_plans__nightly_rates",
            "nightly_rates",
        )
        for reservation in active_stays:
            reservation_rate = reservation.exchange_rate or Decimal("1")
            plans = list(reservation.room_plans.all())
            if plans:
                for room_plan in plans:
                    if room_plan.effective_status == Reservation.Status.CANCELLED:
                        continue
                    if not (room_plan.effective_check_in <= business_date < room_plan.effective_check_out):
                        continue
                    type_plan = room_plan.room_type_plan
                    nightly = None
                    if type_plan:
                        nightly = next(
                            (rate for rate in type_plan.nightly_rates.all()
                             if rate.service_date == business_date),
                            None,
                        )
                    if nightly:
                        amount = Decimal("0") if nightly.is_free else nightly.amount
                    else:
                        amount = type_plan.price if type_plan else reservation.price
                    room_revenue_try += amount * reservation_rate
                    sold_room_nights += 1
            else:
                type_plans = list(reservation.room_type_plans.all())
                if type_plans:
                    for type_plan in type_plans:
                        nightly = next(
                            (rate for rate in type_plan.nightly_rates.all()
                             if rate.service_date == business_date),
                            None,
                        )
                        amount = (
                            Decimal("0") if nightly.is_free else nightly.amount
                        ) if nightly else type_plan.price
                        room_revenue_try += amount * max(1, type_plan.room_count) * reservation_rate
                        sold_room_nights += max(1, type_plan.room_count)
                else:
                    nightly = next(
                        (rate for rate in reservation.nightly_rates.all()
                         if rate.service_date == business_date),
                        None,
                    )
                    amount = (
                        Decimal("0") if nightly.is_free else nightly.amount
                    ) if nightly else reservation.price
                    room_revenue_try += amount * max(1, reservation.room_count) * reservation_rate
                    sold_room_nights += max(1, reservation.room_count)

    # Reservation value is the full value of bookings created on this business day.
    reservation_revenue_try = Decimal("0")
    new_reservations = Reservation.objects.filter(
        created_at__date=business_date,
    ).exclude(status=Reservation.Status.CANCELLED).prefetch_related(
        "nightly_rates", "room_type_plans__nightly_rates",
    )
    for reservation in new_reservations:
        nights = max(0, (reservation.check_out - reservation.check_in).days)
        if not nights:
            continue
        total = Decimal("0")
        type_plans = list(reservation.room_type_plans.all())
        if type_plans:
            for type_plan in type_plans:
                rates_by_date = {
                    rate.service_date: rate
                    for rate in type_plan.nightly_rates.all()
                    if reservation.check_in <= rate.service_date < reservation.check_out
                }
                if rates_by_date:
                    total += sum(
                        (rate.amount * max(1, type_plan.room_count)
                         for rate in rates_by_date.values() if not rate.is_free),
                        Decimal("0"),
                    )
                else:
                    total += type_plan.price * max(1, type_plan.room_count) * nights
        else:
            rates_by_date = {
                rate.service_date: rate
                for rate in reservation.nightly_rates.all()
                if reservation.check_in <= rate.service_date < reservation.check_out
            }
            if rates_by_date:
                total = sum(
                    (rate.amount for rate in rates_by_date.values() if not rate.is_free),
                    Decimal("0"),
                )
            else:
                total = reservation.price * nights * max(1, reservation.room_count)
        reservation_revenue_try += total * (reservation.exchange_rate or Decimal("1"))

    total_revenue_try = room_revenue_try + reservation_revenue_try
    guest_count = Guest.objects.filter(
        reservation__status=Reservation.Status.CHECKED_IN,
        reservation__check_in__lte=business_date,
        reservation__check_out__gt=business_date,
    ).count()

    # The statistics page is the only user-facing trigger for refreshing TCMB.
    # Refresh happens on a daemon thread; this request only reads cached rates.
    refresh_tcmb_rates_in_background()
    rate_result = None
    try:
        rate_result = get_tcmb_rates()
        rates = rate_result["rates"]
        selected_rate = Decimal("1") if currency == "TRY" else rates.get(currency)
    except TCMBRateUnavailable:
        selected_rate = Decimal("1") if currency == "TRY" else None

    def convert(amount):
        if selected_rate is None or selected_rate <= 0:
            return None
        return (amount / selected_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    average_room_rate_try = room_revenue_try / sold_room_nights if sold_room_nights else Decimal("0")
    average_guest_rate_try = room_revenue_try / guest_count if guest_count else Decimal("0")
    return JsonResponse({
        "business_date": business_date.isoformat(),
        "currency": currency,
        "exchange_rate": str(selected_rate) if selected_rate is not None else None,
        "rate_is_fallback": bool(rate_result and rate_result.get("is_fallback")),
        "rate_published_date": rate_result["published_date"].isoformat() if rate_result else None,
        "rate_refresh_pending": selected_rate is None,
        "room_revenue_try": str(room_revenue_try.quantize(Decimal("0.01"))),
        "reservation_revenue_try": str(reservation_revenue_try.quantize(Decimal("0.01"))),
        "total_revenue_try": str(total_revenue_try.quantize(Decimal("0.01"))),
        "room_revenue": str(convert(room_revenue_try)) if convert(room_revenue_try) is not None else None,
        "reservation_revenue": str(convert(reservation_revenue_try)) if convert(reservation_revenue_try) is not None else None,
        "total_revenue": str(convert(total_revenue_try)) if convert(total_revenue_try) is not None else None,
        "average_room_rate_try": str(average_room_rate_try.quantize(Decimal("0.01"))),
        "average_room_rate": str(convert(average_room_rate_try)) if convert(average_room_rate_try) is not None else None,
        "average_guest_rate_try": str(average_guest_rate_try.quantize(Decimal("0.01"))),
        "average_guest_rate": str(convert(average_guest_rate_try)) if convert(average_guest_rate_try) is not None else None,
        "sold_room_nights": sold_room_nights,
        "guest_count": guest_count,
    })


@login_required
@require_GET
@xframe_options_sameorigin
def reservation_search_popup(request):
    day = current_business_day().date
    tab = request.GET.get("tab", "staying")
    filters = {
        "arrivals": (
            Q(status=Reservation.Status.RESERVED, check_in=day)
            | Q(status=Reservation.Status.CHECKED_IN, room_plans__status=Reservation.Status.RESERVED)
        ),
        "arrived": Q(status=Reservation.Status.CHECKED_IN, checked_in_on=day),
        "departing": Q(status=Reservation.Status.CHECKED_IN, check_out__lte=day),
        "departed": Q(status=Reservation.Status.CHECKED_OUT, checked_out_on=day),
        "staying": Q(status=Reservation.Status.CHECKED_IN),
    }
    if tab not in filters:
        return JsonResponse({"error": _("Geçersiz liste.")}, status=400)
    arrival_form = None
    departure_form = None
    show_guests = False
    departed_rows = []
    report_date = None
    if tab == "arrivals":
        # Gelecekler is always an arrival-date report. On first opening,
        # show arrivals for the current business date; users can select one day
        # or a range to retrieve historical/future arrivals.
        initial = {"start": day, "end": day, "all_reservations": False}
        arrival_form = ArrivalSearchForm(
            request.GET if "start" in request.GET or "end" in request.GET else None,
            initial=initial,
        )
        if arrival_form.is_bound:
            data = arrival_form.cleaned_data if arrival_form.is_valid() else None
            if data:
                show_guests = data["show_guests"]
                if data["all_reservations"]:
                    # Tüm Rezervasyonlar: show every reservation record created
                    # from the beginning of the system through the current
                    # business day, regardless of stay dates or status,
                    # including cancelled reservations. Date inputs are ignored.
                    queryset = Reservation.objects.filter(created_at__date__lte=day)
                else:
                    # Normal arrivals view is limited to the selected arrival
                    # date range and active/completed stay statuses.
                    arrival_filter = Q(check_in__range=(data["start"], data["end"])) & Q(
                        status__in=[
                            Reservation.Status.RESERVED,
                            Reservation.Status.CHECKED_IN,
                            Reservation.Status.CHECKED_OUT,
                        ]
                    )
                    queryset = Reservation.objects.filter(arrival_filter)
            else:
                queryset = Reservation.objects.none()
        else:
            queryset = Reservation.objects.filter(
                check_in=day,
                status__in=[
                    Reservation.Status.RESERVED,
                    Reservation.Status.CHECKED_IN,
                    Reservation.Status.CHECKED_OUT,
                ],
            )
        queryset = queryset.prefetch_related("nightly_rates")
        if show_guests:
            queryset = queryset.prefetch_related(
                "guests__room", "guests__room_plan",
                "room_plans__room", "room_plans__guest_drafts",
            )
        queryset = queryset.order_by("check_in", "pk")
    elif tab == "departing":
        departure_form = DepartureSearchForm(
            request.GET if "date" in request.GET else None, initial={"date": day},
        )
        if departure_form.is_bound:
            if departure_form.is_valid():
                queryset = Reservation.objects.filter(
                    status=Reservation.Status.CHECKED_IN,
                    check_out__lte=departure_form.cleaned_data["date"], room__isnull=False,
                )
            else:
                queryset = Reservation.objects.none()
        else:
            queryset = Reservation.objects.filter(filters[tab], room__isnull=False)
        queryset = queryset.order_by("room__number", "pk")
    elif tab == "departed":
        departed_form = DepartedSearchForm(
            request.GET if "date" in request.GET else None, initial={"date": day},
        )
        # Gidenler is an explicit date search: do not preload every past
        # checkout. Show only records checked out on the date the user submits.
        if departed_form.is_bound and departed_form.is_valid():
            report_date = departed_form.cleaned_data["date"]
            departed_filter = (
                Q(status=Reservation.Status.CHECKED_OUT, checked_out_on=report_date)
                | Q(
                    room_plans__status=Reservation.Status.CHECKED_OUT,
                    room_plans__checked_out_on=report_date,
                )
            )
            queryset = Reservation.objects.filter(departed_filter).filter(
                Q(room__isnull=False) | Q(room_plans__room__isnull=False)
            ).distinct()
        else:
            queryset = Reservation.objects.none()
        queryset = queryset.order_by("checked_out_on", "room__number", "pk")
    else:
        queryset = Reservation.objects.filter(filters[tab], room__isnull=False).order_by("room__number", "pk")
    reservations = list(
        queryset.select_related("room").prefetch_related(
            "additional_room_assignments__room", "room_type_plans__nightly_rates",
            "room_plans__room",
        )
    )
    # Gelecekler is the reservation register; do not discard rows merely
    # because the stay has already checked in or checked out.
    ids = [reservation.pk for reservation in reservations]
    payments = dict(RoomPayment.objects.filter(reservation_id__in=ids).filter(
        Q(reservation__opening_balance_at__isnull=True) |
        Q(created_at__gt=F("reservation__opening_balance_at"))
    ).values("reservation_id").annotate(total=Sum("total_try")).values_list("reservation_id", "total"))
    postings = dict(NightAuditPosting.objects.filter(reservation_id__in=ids).filter(
        Q(reservation__opening_balance_at__isnull=True) |
        Q(audit__completed_at__gt=F("reservation__opening_balance_at"))
    ).values("reservation_id").annotate(total=Sum("total_try")).values_list("reservation_id", "total"))
    manual_postings = dict(ManualPosting.objects.filter(reservation_id__in=ids).filter(
        Q(reservation__opening_balance_at__isnull=True) |
        Q(created_at__gt=F("reservation__opening_balance_at"))
    ).values("reservation_id").annotate(total=Sum("total_try")).values_list("reservation_id", "total"))
    for reservation in reservations:
        reservation.search_balance = None if (
            reservation.needs_opening_balance and reservation.opening_balance is None
        ) else (reservation.opening_balance or Decimal("0")) + postings.get(
            reservation.pk, Decimal("0")
        ) + manual_postings.get(reservation.pk, Decimal("0")) - payments.get(reservation.pk, Decimal("0"))
        reservation.search_nights = (reservation.check_out - reservation.check_in).days
        # Arrivals must display the room-plan assignment, not a stale legacy
        # reservation.room/additional-room relation. Preserve plan ordering.
        planned_room_numbers = [
            plan.room.number
            for plan in reservation.room_plans.select_related("room").order_by("position")
            if plan.room_id
        ]
        reservation.search_room_numbers = ", ".join(planned_room_numbers) or reservation.assigned_room_numbers
        if tab == "arrivals" and show_guests:
            # Expand every room into its actual guest rows. Guest records can be
            # attached through room_plan or the legacy room FK; drafts with names
            # fill remaining planned slots until their Guest records are created.
            room_plans = list(
                reservation.room_plans.select_related("room")
                .prefetch_related("guest_drafts").order_by("position")
            )
            plans_by_id = {plan.pk: plan for plan in room_plans}
            plans_by_room_id = {plan.room_id: plan for plan in room_plans if plan.room_id}
            guests_by_plan = {plan.pk: [] for plan in room_plans}
            unassigned_guests = []
            for guest in reservation.guests.all():
                plan = plans_by_id.get(guest.room_plan_id) if guest.room_plan_id else None
                if plan is None and guest.room_id:
                    plan = plans_by_room_id.get(guest.room_id)
                if plan is None and len(room_plans) == 1:
                    plan = room_plans[0]
                if plan:
                    guests_by_plan[plan.pk].append(guest)
                else:
                    unassigned_guests.append(guest)
            guest_rows = []
            for plan in room_plans:
                plan_guests = guests_by_plan[plan.pk]
                room_number = plan.room.number if plan.room_id else "—"
                guest_rows.extend({
                    "room_number": room_number,
                    "first_name": guest.first_name,
                    "last_name": guest.last_name,
                } for guest in plan_guests)
                # Guest drafts represent additional occupied/planned slots whose
                # identity form has not yet been converted into a Guest record.
                occupied_slots = len(plan_guests)
                guest_rows.extend({
                    "room_number": room_number,
                    "first_name": draft.first_name,
                    "last_name": draft.last_name,
                } for draft in plan.guest_drafts.all()
                  if draft.slot_number > occupied_slots and (draft.first_name or draft.last_name))
            guest_rows.extend({
                "room_number": guest.room.number if guest.room_id else "—",
                "first_name": guest.first_name,
                "last_name": guest.last_name,
            } for guest in unassigned_guests)
            if not room_plans:
                guest_rows = [{
                    "room_number": guest.room.number if guest.room_id else reservation.assigned_room_numbers or "—",
                    "first_name": guest.first_name,
                    "last_name": guest.last_name,
                } for guest in reservation.guests.all()]
            reservation.search_guest_rows = guest_rows

        if tab == "arrivals":
            plans = list(reservation.room_type_plans.all())
            if plans:
                totals = defaultdict(Decimal)
                room_plans = list(reservation.room_plans.all())
                individual_dates = any(plan.check_in is not None or plan.check_out is not None for plan in room_plans)
                assignments = {}
                if individual_dates:
                    type_counts = Counter(plan.room_type.upper() for plan in plans)
                    for plan in plans:
                        assigned = [item for item in room_plans if item.room_type_plan_id == plan.pk]
                        if not any(item.room_type_plan_id for item in room_plans):
                            if len(plans) == 1:
                                assigned = room_plans
                            elif type_counts[plan.room_type.upper()] == 1:
                                assigned = [
                                    item for item in room_plans
                                    if item.room and item.room.room_type.upper() == plan.room_type.upper()
                                ]
                        assignments[plan.pk] = assigned
                    if (
                        len(room_plans) != reservation.room_count
                        or any(len(assignments[plan.pk]) != plan.room_count for plan in plans)
                        or len({item.pk for group in assignments.values() for item in group}) != len(room_plans)
                    ):
                        reservation.search_stay_total = None
                        reservation.search_stay_total_display = "—"
                        continue
                for plan in plans:
                    nightly_rates = {
                        rate.service_date: rate
                        for rate in plan.nightly_rates.all()
                        if reservation.check_in <= rate.service_date < reservation.check_out
                    }
                    stays = (
                        [(item.effective_check_in, item.effective_check_out, 1) for item in assignments[plan.pk]]
                        if individual_dates else [(reservation.check_in, reservation.check_out, plan.room_count)]
                    )
                    for stay_in, stay_out, count in stays:
                        for offset in range((stay_out - stay_in).days):
                            service_date = stay_in + timedelta(days=offset)
                            nightly = nightly_rates.get(service_date)
                            if individual_dates and plan.daily_rate_enabled and nightly is None:
                                totals = None
                                break
                            if nightly and nightly.is_free:
                                continue
                            currency = nightly.currency or plan.currency if nightly else plan.currency
                            amount = nightly.amount if nightly else plan.price
                            totals[currency] += amount * count
                        if totals is None:
                            break
                    if totals is None:
                        break
                if totals is None:
                    reservation.search_stay_total = None
                    reservation.search_stay_total_display = "—"
                    continue
                reservation.search_stay_total_display = " · ".join(
                    f"{amount:.2f} {currency}" for currency, amount in sorted(totals.items())
                )
                reservation.search_stay_total = (
                    next(iter(totals.values())) if len(totals) == 1 else None
                )
            else:
                reservation.search_stay_total = (
                    reservation.price * reservation.search_nights
                    + sum(
                        rate.amount - reservation.price for rate in reservation.nightly_rates.all()
                        if reservation.check_in <= rate.service_date < reservation.check_out
                    )
                ) * reservation.room_count
                reservation.search_stay_total_display = (
                    f"{reservation.search_stay_total:.2f} {reservation.currency}"
                )
    # Gidenler is built from the persisted checkout records themselves. Do not
    # derive it from the reservation search queryset: a single room may be
    # checked out while its parent reservation remains CHECKED_IN.
    if tab == "departed" and report_date is not None:
        checked_out_plans = list(
            ReservationRoomPlan.objects.filter(
                status=Reservation.Status.CHECKED_OUT,
                checked_out_on=report_date,
                room__isnull=False,
            ).select_related("reservation", "room").order_by("room__number", "pk")
        )
        plan_reservation_ids = set()
        for plan in checked_out_plans:
            reservation = plan.reservation
            plan_reservation_ids.add(reservation.pk)
            departed_rows.append({
                "reservation": reservation,
                "room_number": plan.room.number,
                "room_type": plan.room.room_type,
                "checkin_date": plan.checked_in_on or plan.effective_check_in,
                "checkout_date": plan.checked_out_on,
                "checkout_time": plan.checked_out_at,
                "undo_url": (
                    reverse("undo_room_plan_checkout", args=[reservation.pk, plan.pk])
                    if plan.checked_out_on == day else ""
                ),
                "folio_url": (
                    f'{reverse("room_folio", args=[reservation.pk])}?room={plan.room_id}&room_plan={plan.pk}'
                ),
            })
        legacy_checkouts = Reservation.objects.filter(
            status=Reservation.Status.CHECKED_OUT,
            checked_out_on=report_date,
            room__isnull=False,
        ).exclude(pk__in=plan_reservation_ids).select_related("room").order_by("room__number", "pk")
        for reservation in legacy_checkouts:
            departed_rows.append({
                "reservation": reservation,
                "room_number": reservation.room.number,
                "room_type": reservation.room.room_type,
                "checkin_date": reservation.checked_in_on or reservation.check_in,
                "checkout_date": reservation.checked_out_on,
                "checkout_time": reservation.checked_out_at,
                "undo_url": (
                    reverse("undo_checkout", args=[reservation.pk])
                    if reservation.checked_out_on == day else ""
                ),
                "folio_url": f'{reverse("room_folio", args=[reservation.pk])}?room={reservation.room_id}',
            })

    return render(request, "hotel/reservation_search_popup.html", {
        "reservations": reservations, "active_tab": tab, "arrival_form": arrival_form,
        "show_guests": show_guests, "departure_form": departure_form,
        "departed_form": departed_form if tab == "departed" else None, "today": day,
        "departed_rows": departed_rows,
    })


@login_required
@require_http_methods(["GET", "POST"])

@login_required
@require_http_methods(["GET", "POST"])
def folio_transfer(request, pk):
    source_reservation = get_object_or_404(
        Reservation.objects.select_related("room"),
        pk=pk, status__in=[Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT],
    )
    raw_values = request.POST.getlist("movement") if request.method == "POST" else request.GET.getlist("movement")
    selected = []
    for value in raw_values:
        if not isinstance(value, str) or "-" not in value:
            continue
        kind, raw_id = value.split("-", 1)
        if kind not in {"payment", "manual", "posting"} or not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 18:
            continue
        item = (kind, int(raw_id))
        if item not in selected:
            selected.append(item)
    if not selected or len(selected) > 250:
        messages.error(request, _("Bir veya daha fazla folyo hareketi seçin."))
        return redirect("room_folio", pk=pk)

    source_room_value = request.GET.get("room", request.POST.get("source_room", ""))
    source_room_id = int(source_room_value) if source_room_value.isascii() and source_room_value.isdecimal() and len(source_room_value) <= 18 else None
    if source_room_id is None:
        source_plan_value = request.GET.get("room_plan", "")
        if source_plan_value.isascii() and source_plan_value.isdecimal() and len(source_plan_value) <= 18:
            source_room_id = ReservationRoomPlan.objects.filter(
                pk=int(source_plan_value), reservation=source_reservation,
            ).values_list("room_id", flat=True).first()
    destination_rows = []
    active_bookings = Reservation.objects.filter(
        status=Reservation.Status.CHECKED_IN,
    ).select_related("room").prefetch_related("room_plans__room", "additional_room_assignments__room")
    for booking in active_bookings:
        plans_by_room = {plan.room_id: plan for plan in booking.room_plans.all() if plan.room_id}
        rooms_by_id = {room.pk: room for room in booking.assigned_rooms}
        rooms_by_id.update({plan.room.pk: plan.room for plan in booking.room_plans.all() if plan.room_id})
        for room in rooms_by_id.values():
            if booking.pk == source_reservation.pk and room.pk == source_room_id:
                continue
            plan = plans_by_room.get(room.pk)
            if plan and plan.effective_status != Reservation.Status.CHECKED_IN:
                continue
            room_folio = (
                plan.folios.filter(kind=ReservationFolio.Kind.ROOM).first()
                if plan else None
            )
            destination_rows.append({
                "room": room, "reservation": booking, "room_plan": plan,
                "folio_number": f"{booking.reservation_id}-01",
                "folio_type": "ODA",
                "folio_id": room_folio.pk if room_folio else "",
                "group": booking.get_reservation_group_display() or "—",
                "guest_name": booking.guest_name,
                "reservation_number": booking.reservation_id,
                "balance": room_plan_balance(plan) if plan else 0,
                "description": booking.reservation_description or "",
            })
    destination_rows.sort(key=lambda row: (row["room"].number, row["reservation_number"]))

    if request.method == "POST":
        target_value = request.POST.get("target_room", "")
        if target_value == "master":
            is_multi_room = (
                source_reservation.room_count > 1
                or source_reservation.room_plans.filter(room_id__isnull=False).count() > 1
            )
            if not is_multi_room:
                messages.error(request, _("Tek odalı rezervasyonda MASTER transferi yapılamaz."))
                return redirect("room_folio", pk=pk)
            try:
                with transaction.atomic():
                    locked_source = get_object_or_404(
                        Reservation.objects.select_for_update(),
                        pk=pk, status__in=[Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT],
                    )
                    payment_ids = [item_id for kind, item_id in selected if kind == "payment"]
                    manual_ids = [item_id for kind, item_id in selected if kind == "manual"]
                    posting_ids = [item_id for kind, item_id in selected if kind == "posting"]
                    payments = list(RoomPayment.objects.select_for_update().filter(
                        pk__in=payment_ids, reservation=locked_source,
                    ))
                    manual_postings = list(ManualPosting.objects.select_for_update().filter(
                        pk__in=manual_ids, reservation=locked_source,
                    ))
                    audit_postings = list(NightAuditPosting.objects.select_for_update().filter(
                        pk__in=posting_ids, reservation=locked_source,
                    ))
                    if (
                        len(payments) != len(payment_ids)
                        or len(manual_postings) != len(manual_ids)
                        or len(audit_postings) != len(posting_ids)
                    ):
                        raise ValidationError(_("Seçilen hareketlerden biri artık kaynak folyoda değil. Ekranı yenileyin."))
                    from .folio_services import transfer_selected_movements_to_master
                    transfer_selected_movements_to_master(
                        locked_source, payments, manual_postings, audit_postings, request.user,
                    )
                    source_plan = ReservationRoomPlan.objects.select_related("room").get(
                        pk=next(iter({
                            item.room_plan_id for item in [*payments, *manual_postings, *audit_postings]
                        })),
                    )
                    _log_reservation_activity(
                        reservation=locked_source, user=request.user,
                        activity_code="folio_movement_transfer_to_master",
                        room=source_plan.room,
                        old_value=f"{len(selected)} seçili hareket",
                        new_value=f"{locked_source.reservation_id}-02 / MASTER",
                        description=_("Seçilen folyo hareketleri kaynak kayıtlar korunarak MASTER hesabına manuel aktarıldı."),
                    )
                    messages.success(
                        request,
                        _("%(count)s seçili hareket MASTER folyosuna aktarıldı. Kaynak oda hareketleri korundu.")
                        % {"count": len(selected)},
                    )
                    target_url = f"{reverse('room_folio', args=[locked_source.pk])}?room_plan={source_plan.pk}"
                    if request.GET.get("modal") == "1":
                        target_url += "&modal=1&transfer_saved=1"
                    return redirect(target_url)
            except ValidationError as error:
                messages.error(request, "; ".join(error.messages))
            except Exception:
                logger.exception("Manual MASTER folio transfer failed: reservation=%s", pk)
                messages.error(request, _("MASTER transferi tamamlanamadı. Kaynak hareketler değiştirilmedi."))
            retry_url = f"{reverse('folio_transfer', args=[pk])}?" + "&".join(
                f"movement={kind}-{item_id}" for kind, item_id in selected
            )
            if request.GET.get("modal") == "1":
                retry_url += "&modal=1"
            if source_room_id:
                retry_url += f"&room={source_room_id}"
            return redirect(retry_url)

        target_id = int(target_value) if target_value.isascii() and target_value.isdecimal() and len(target_value) <= 18 else None
        target_row = next((row for row in destination_rows if row["room"].pk == target_id), None)
        if target_row is None:
            messages.error(request, _("Aktif folyosu bulunan geçerli bir hedef oda seçin."))
            retry_url = f"{reverse('folio_transfer', args=[pk])}?" + "&".join(
                f"movement={kind}-{item_id}" for kind, item_id in selected
            )
            if request.GET.get("modal") == "1":
                retry_url += "&modal=1"
            if source_room_id:
                retry_url += f"&room={source_room_id}"
            return redirect(retry_url)
        try:
            with transaction.atomic():
                locked_source = get_object_or_404(Reservation.objects.select_for_update(), pk=pk, status=Reservation.Status.CHECKED_IN)
                locked_room = Room.objects.select_for_update().filter(pk=target_id).first()
                locked_target = get_object_or_404(Reservation.objects.select_for_update(), pk=target_row["reservation"].pk, status=Reservation.Status.CHECKED_IN)
                if not locked_room:
                    raise ValidationError(_("Hedef oda bulunamadı."))
                if locked_target.pk != locked_source.pk and (
                    locked_room not in locked_target.assigned_rooms
                    and not locked_target.room_plans.filter(room=locked_room).exists()
                ):
                    raise ValidationError(_("Hedef odanın aktif folyo bağlantısı değişmiş; ekranı yenileyin."))
                target_plan = ReservationRoomPlan.objects.select_for_update().filter(reservation=locked_target, room=locked_room).first()

                payment_ids = [item_id for kind, item_id in selected if kind == "payment"]
                manual_ids = [item_id for kind, item_id in selected if kind == "manual"]
                posting_ids = [item_id for kind, item_id in selected if kind == "posting"]
                payments = list(RoomPayment.objects.select_for_update().filter(pk__in=payment_ids, reservation=locked_source))
                manual_postings = list(ManualPosting.objects.select_for_update().filter(pk__in=manual_ids, reservation=locked_source))
                audit_postings = list(NightAuditPosting.objects.select_for_update().filter(pk__in=posting_ids, reservation=locked_source))
                if len(payments) != len(payment_ids) or len(manual_postings) != len(manual_ids) or len(audit_postings) != len(posting_ids):
                    raise ValidationError(_("Seçilen hareketlerden biri artık bu folyo altında değil. Ekranı yenileyip tekrar seçin."))

                for payment in payments:
                    payment.reservation = locked_target
                    payment.room_plan = target_plan
                    payment.save(update_fields=["reservation", "room_plan"])
                for posting in manual_postings:
                    posting.reservation = locked_target
                    posting.room_plan = target_plan
                    posting.save(update_fields=["reservation", "room_plan"])

                for posting in audit_postings:
                    if target_plan:
                        duplicate = NightAuditPosting.objects.select_for_update().filter(audit=posting.audit, room_plan=target_plan).exclude(pk=posting.pk).first()
                    else:
                        duplicate = NightAuditPosting.objects.select_for_update().filter(
                            audit=posting.audit, reservation=locked_target,
                            room_plan__isnull=True, room_type_plan__isnull=True,
                        ).exclude(pk=posting.pk).first()
                    if duplicate:
                        if duplicate.currency != posting.currency or duplicate.exchange_rate != posting.exchange_rate:
                            raise ValidationError(_("Aynı geceye ait posting farklı döviz veya kur içeriyor; güvenli biçimde birleştirilemiyor."))
                        duplicate.amount += posting.amount
                        duplicate.total_try += posting.total_try
                        duplicate.room_count += posting.room_count
                        duplicate.room_number = locked_room.number
                        duplicate.guest_name = locked_target.guest_name
                        duplicate.save(update_fields=["amount", "total_try", "room_count", "room_number", "guest_name"])
                        posting.delete()
                    else:
                        posting.reservation = locked_target
                        posting.room_plan = target_plan
                        posting.room_type_plan = target_plan.room_type_plan if target_plan else None
                        posting.room_number = locked_room.number
                        posting.guest_name = locked_target.guest_name
                        posting.save(update_fields=["reservation", "room_plan", "room_type_plan", "room_number", "guest_name"])

                _log_reservation_activity(
                    reservation=locked_source, user=request.user,
                    activity_code="folio_movement_transfer_out", room=locked_room,
                    old_value=f"{len(selected)} hareket",
                    new_value=f"{locked_room.number} / {locked_target.reservation_id}",
                    description=_("Folyo hareketleri %(room)s numaralı odanın folyosuna transfer edildi.") % {"room": locked_room.number},
                )
                if locked_target.pk != locked_source.pk:
                    _log_reservation_activity(
                        reservation=locked_target, user=request.user,
                        activity_code="folio_movement_transfer_in", room=locked_room,
                        new_value=f"{len(selected)} hareket",
                        description=_("Folyo hareketleri %(source)s numaralı rezervasyondan transfer edildi.") % {"source": locked_source.reservation_id},
                    )
                messages.success(request, _("%(count)s hareket %(room)s numaralı odanın aktif folyosuna transfer edildi.") % {"count": len(selected), "room": locked_room.number})
                target_url = f"{reverse('room_folio', args=[locked_target.pk])}?room={locked_room.pk}"
                if request.GET.get("modal") == "1":
                    target_url += "&modal=1&transfer_saved=1"
                return redirect(target_url)
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        except Exception:
            logger.exception("Folio movement transfer failed: reservation=%s target_room=%s", pk, target_id)
            messages.error(request, _("Folyo hareket transferi tamamlanamadı. Hiçbir kayıt değiştirilmedi."))
        retry_url = f"{reverse('folio_transfer', args=[pk])}?" + "&".join(
            f"movement={kind}-{item_id}" for kind, item_id in selected
        )
        if request.GET.get("modal") == "1":
            retry_url += "&modal=1"
        if source_room_id:
            retry_url += f"&room={source_room_id}"
        return redirect(retry_url)

    selected_rows = []
    for kind, item_id in selected:
        if kind == "payment":
            item = RoomPayment.objects.filter(pk=item_id, reservation=source_reservation).first()
            if item: selected_rows.append({"kind": kind, "id": item.pk, "label": item.get_method_display(), "amount": item.total_try})
        elif kind == "manual":
            item = ManualPosting.objects.filter(pk=item_id, reservation=source_reservation).first()
            if item: selected_rows.append({"kind": kind, "id": item.pk, "label": item.get_account_display(), "amount": item.total_try})
        else:
            item = NightAuditPosting.objects.filter(pk=item_id, reservation=source_reservation).first()
            if item: selected_rows.append({"kind": kind, "id": item.pk, "label": _("Konaklama Bedeli"), "amount": item.total_try})
    if len(selected_rows) != len(selected):
        messages.error(request, _("Seçilen hareketlerden biri bulunamadı. Folyo ekranını yenileyin."))
        return redirect("room_folio", pk=pk)
    return render(request, "hotel/folio_transfer.html", {
        "source_reservation": source_reservation,
        "selected_rows": selected_rows,
        "destination_rows": destination_rows,
        # MASTER is a transfer target only for multi-room reservations.
        "can_transfer_to_master": (
            source_reservation.room_count > 1
            or source_reservation.room_plans.filter(room_id__isnull=False).count() > 1
        ),
        "selected_values": [f"{kind}-{item_id}" for kind, item_id in selected],
        "modal": request.GET.get("modal") == "1",
        "master_folio_id": source_reservation.folios.filter(kind=ReservationFolio.Kind.MASTER).values_list("pk", flat=True).first(),
    })


def room_transfer(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "room_plans__room", "additional_room_assignments__room",
        ),
        pk=pk,
    )
    if reservation.status != Reservation.Status.CHECKED_IN:
        messages.error(request, _("Oda transferi yalnızca check-in yapılmış rezervasyonlarda kullanılabilir."))
        return redirect("rooms")
    guest_value = request.POST.get("guest_id", "") if request.method == "POST" else request.GET.get("guest_id", "")
    guest_id = int(guest_value) if guest_value.isascii() and guest_value.isdecimal() and len(guest_value) <= 18 else None
    guest_transfer = bool(guest_id)
    transfer_guest = get_object_or_404(reservation.guests.select_related("room", "room_plan__room"), pk=guest_id) if guest_transfer else None
    source_value = request.POST.get("source_room") if request.method == "POST" else request.GET.get("source_room", "")
    source_id = int(source_value) if source_value and source_value.isascii() and source_value.isdecimal() and len(source_value) <= 18 else None
    if guest_transfer:
        source_room = transfer_guest.room or (transfer_guest.room_plan.room if transfer_guest.room_plan_id else None)
        # Multi-room stays may have their room assignment recorded only on
        # ReservationRoomPlan. Include those rooms when validating a guest's
        # current room; assigned_rooms alone only covers the legacy fields.
        source_room_is_assigned = bool(
            source_room
            and (
                source_room in reservation.assigned_rooms
                or reservation.room_plans.filter(room=source_room).exists()
            )
        )
        if not source_room_is_assigned:
            raise Http404(_("Misafirin mevcut odası bu rezervasyona ait değil."))
    else:
        source_room = next((room for room in reservation.assigned_rooms if room.pk == source_id), None)
        # A room may be assigned only through ReservationRoomPlan on
        # multi-room stays, without appearing in the legacy assigned_rooms list.
        if source_room is None and source_id is not None:
            source_plan_for_room = reservation.room_plans.select_related("room").filter(room_id=source_id).first()
            if source_plan_for_room:
                source_room = source_plan_for_room.room
        if source_room is None and source_id is not None:
            source_assignment = reservation.additional_room_assignments.select_related("room").filter(room_id=source_id).first()
            if source_assignment:
                source_room = source_assignment.room
        # Links can carry a stale source_room after a transfer has already
        # changed the assignment. Never turn that stale id into a 404: reopen
        # the transfer screen against the reservation's current assigned room.
        if source_room is None:
            source_room = reservation.room
            if source_room is None:
                source_room = next(iter(reservation.assigned_rooms), None)
    if source_room is None:
        raise Http404(_("Bu rezervasyona ait oda bulunamadı."))
    source_plan = reservation.room_plans.filter(room=source_room).first()
    stay_start = source_plan.effective_check_in if source_plan else reservation.check_in
    stay_end = source_plan.effective_check_out if source_plan else reservation.check_out

    business_date = current_business_day().date
    date_data = request.POST if request.method == "POST" and "date" in request.POST else (
        request.GET if "date" in request.GET else None
    )
    date_form = RoomBlockDateForm(date_data, initial={"date": business_date})
    selected_date = date_form.cleaned_data["date"] if date_form.is_valid() else business_date
    monthly = request.GET.get("monthly") == "1" or request.POST.get("monthly") == "1"
    long_date = request.GET.get("long_date") == "1" or request.POST.get("long_date") == "1"
    simple = request.GET.get("simple") == "1" or request.POST.get("simple") == "1"
    show_price = request.GET.get("show_price") == "1" or request.POST.get("show_price") == "1"
    selected_room_type = request.GET.get("room_type", request.POST.get("room_type", ""))
    requested_end = request.GET.get("end_date", request.POST.get("end_date", ""))
    try:
        range_end = date.fromisoformat(requested_end) if requested_end else None
    except ValueError:
        range_end = None
    # Keep future dates available beyond the reservation's checkout date.
    # The calendar is horizontally scrollable, so it should not end at the
    # last currently-booked night.
    requested_span = (range_end - selected_date).days + 1 if range_end and range_end >= selected_date else 0
    day_count = 30 if monthly or long_date else min(90, max(31, requested_span))
    visible_dates = [selected_date + timedelta(days=offset) for offset in range(day_count)]
    transfer_confirmation = None
    if request.method == "POST" and request.POST.get("action") in ("lock_room", "unlock_room"):
        room_value = request.POST.get("room", "")
        reservation_value = request.POST.get("reservation", "")
        date_value = request.POST.get("stay_date", "")
        room_id = int(room_value) if room_value.isascii() and room_value.isdecimal() and len(room_value) <= 18 else None
        reservation_id = int(reservation_value) if reservation_value.isascii() and reservation_value.isdecimal() and len(reservation_value) <= 18 else None
        try:
            lock_date = date.fromisoformat(date_value)
        except ValueError:
            lock_date = None
        with transaction.atomic():
            Room.objects.select_for_update().order_by("pk").first()
            locked_room = Room.objects.select_for_update().filter(pk=room_id).first()
            locked_booking = Reservation.objects.select_for_update().filter(pk=reservation_id).first()
            if not locked_room or not locked_booking or not lock_date:
                messages.error(request, _("Geçerli bir oda ve tarih seçin."))
            elif not selected_date <= lock_date <= visible_dates[-1]:
                messages.error(request, _("Tarih görüntülenen takvim aralığında değil."))
            elif locked_room not in locked_booking.assigned_rooms or locked_booking.status not in (
                Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
            ):
                messages.error(request, _("Yalnızca aktif rezervasyona atanmış oda kilitlenebilir."))
            elif request.POST["action"] == "lock_room":
                plan = locked_booking.room_plans.filter(room=locked_room).first()
                if plan and not _room_plan_occupies(plan, lock_date):
                    messages.error(request, _("Bu oda seçilen tarihte konaklama kapsamında değil."))
                elif not (locked_booking.check_in <= lock_date < locked_booking.check_out):
                    messages.error(request, _("Bu oda seçilen tarihte konaklama kapsamında değil."))
                else:
                    RoomDateLock.objects.get_or_create(room=locked_room, reservation=locked_booking, date=lock_date)
                    messages.success(request, _("Rezervasyon hücresi kilitlendi."))
            else:
                deleted = RoomDateLock.objects.filter(
                    room=locked_room, reservation=locked_booking, date=lock_date,
                ).delete()[0]
                if deleted:
                    messages.success(request, _("Rezervasyon hücresinin kilidi açıldı."))
                else:
                    messages.error(request, _("Bu tarih için oda kilidi bulunamadı."))
        return redirect(
            f"{reverse('room_transfer', args=[reservation.pk])}?source_room={source_room.pk}"
            f"&date={selected_date.isoformat()}"
            + ("&monthly=1" if monthly else "")
            + ("&long_date=1" if long_date else "")
            + ("&simple=1" if simple else "")
            + ("&show_price=1" if show_price else "")
            + (f"&room_type={selected_room_type}" if selected_room_type else "")
            + (f"&end_date={range_end.isoformat()}" if range_end else "")
        )

    if request.method == "POST" and request.POST.get("action") == "transfer_guest":
        target_value = request.POST.get("target_room", "")
        target_id = int(target_value) if target_value.isascii() and target_value.isdecimal() and len(target_value) <= 18 else None
        try:
            transfer_date = date.fromisoformat(request.POST.get("transfer_date", ""))
        except ValueError:
            transfer_date = None
        try:
            with transaction.atomic():
                Room.objects.select_for_update().order_by("pk").first()
                locked_reservation = get_object_or_404(
                    Reservation.objects.select_for_update(), pk=reservation.pk,
                    status=Reservation.Status.CHECKED_IN,
                )
                locked_guest = get_object_or_404(
                    Guest.objects.select_for_update(), pk=guest_id,
                    reservation=locked_reservation,
                )
                target = Room.objects.select_for_update().filter(pk=target_id).first()
                source = locked_guest.room or (
                    locked_guest.room_plan.room if locked_guest.room_plan_id else None
                )
                source_plan = (
                    locked_reservation.room_plans.select_for_update().filter(room=source).first()
                    if source else None
                )
                target_plan = (
                    locked_reservation.room_plans.select_for_update().filter(room=target).first()
                    if target else None
                )
                destination_plan = target_plan or (
                    ReservationRoomPlan.objects.select_for_update().select_related("reservation").filter(
                        room=target,
                        reservation__status=Reservation.Status.CHECKED_IN,
                    ).exclude(reservation=locked_reservation).first()
                    if target else None
                )
                destination_reservation = (
                    destination_plan.reservation if destination_plan else None
                )
                if target and destination_reservation is None and target_plan is None:
                    destination_reservation = Reservation.objects.select_for_update().filter(
                        Q(room=target)
                        | Q(additional_room_assignments__room=target)
                        | Q(room_plans__room=target),
                        status=Reservation.Status.CHECKED_IN,
                    ).exclude(pk=locked_reservation.pk).distinct().first()
                if target_plan is not None:
                    destination_reservation = locked_reservation

                if not target or target == source:
                    messages.error(request, _("Geçerli ve mevcut odadan farklı bir hedef oda seçin."))
                elif not transfer_date:
                    messages.error(request, _("Geçerli bir transfer tarihi seçin."))
                elif not (
                    source in locked_reservation.assigned_rooms
                    or locked_reservation.room_plans.filter(room=source).exists()
                ):
                    messages.error(request, _("Misafirin mevcut odası bu rezervasyona ait değil."))
                elif (
                    (locked_guest.room_id and locked_guest.room_id != source.pk)
                    or (locked_guest.room_plan_id and locked_guest.room_plan.room_id != source.pk)
                ):
                    messages.error(request, _("Misafirin oda bilgisi değişmiş; lütfen ekranı yenileyin."))
                elif source_plan and source_plan.effective_status != Reservation.Status.CHECKED_IN:
                    messages.error(request, _("Misafirin kaynak odasında aktif check-in bulunamadı."))
                elif not (
                    source_plan.effective_check_in <= transfer_date < source_plan.effective_check_out
                    if source_plan else
                    locked_reservation.check_in <= transfer_date < locked_reservation.check_out
                ):
                    messages.error(request, _("Rezervasyonun konaklama tarihleri içinde bir gün seçin."))
                elif destination_reservation and (
                    destination_reservation.status != Reservation.Status.CHECKED_IN
                    or not (
                        destination_plan.effective_check_in <= transfer_date < destination_plan.effective_check_out
                        if destination_plan else
                        destination_reservation.check_in <= transfer_date < destination_reservation.check_out
                    )
                ):
                    messages.error(request, _("Hedef odada seçilen tarihte aktif check-in bulunamadı."))
                elif destination_reservation and destination_reservation.pk != locked_reservation.pk and (
                    locked_reservation.guest_count <= 1
                ):
                    messages.error(request, _("Transfer sonrası kaynak rezervasyonda en az bir misafir kalmalıdır."))
                elif destination_reservation and destination_reservation.pk != locked_reservation.pk and (
                    destination_reservation.guest_count >= MAX_GUESTS_PER_CHECK_IN
                ):
                    messages.error(request, _("Hedef rezervasyonun kişi kapasitesi dolu."))
                else:
                    previous_reservation = locked_reservation
                    locked_guest.reservation = destination_reservation or locked_reservation
                    locked_guest.room = target
                    locked_guest.room_plan = destination_plan
                    locked_guest.save(update_fields=["reservation", "room", "room_plan"])

                    if source_plan and source_plan.planned_guest_count is not None:
                        source_plan.planned_guest_count = max(0, source_plan.planned_guest_count - 1)
                        source_plan.save(update_fields=["planned_guest_count"])
                    if destination_plan and destination_plan.planned_guest_count is not None:
                        destination_plan.planned_guest_count += 1
                        destination_plan.save(update_fields=["planned_guest_count"])

                    if locked_guest.reservation_id != previous_reservation.pk:
                        previous_reservation.guest_count = max(1, previous_reservation.guest_count - 1)
                        locked_guest.reservation.guest_count += 1

                        # The reservation holder may be the guest being moved.
                        # Promote a guest who remains in the source reservation
                        # so every room card/blue info panel uses the correct name.
                        remaining_source_guest = previous_reservation.guests.exclude(
                            pk=locked_guest.pk,
                        ).order_by("created_at", "pk").first()
                        if remaining_source_guest:
                            previous_reservation.guest_first_name = remaining_source_guest.first_name
                            previous_reservation.guest_last_name = remaining_source_guest.last_name
                            previous_reservation.save(update_fields=[
                                "guest_count", "guest_first_name", "guest_last_name",
                            ])
                        else:
                            previous_reservation.save(update_fields=["guest_count"])
                        locked_guest.reservation.save(update_fields=["guest_count"])

                    messages.success(
                        request,
                        _("%(guest)s, %(source)s numaralı odadan %(target)s numaralı odaya transfer edildi.") % {
                            "guest": str(locked_guest), "source": source.number, "target": target.number,
                        },
                    )
                    if locked_guest.reservation_id != previous_reservation.pk:
                        return redirect("room_folio", pk=locked_guest.reservation_id)
                    return redirect(
                        f"{reverse('room_folio', args=[locked_reservation.pk])}"
                        + f"?room={target.pk}"
                        + (f"&room_plan={destination_plan.pk}" if destination_plan else "")
                    )

        except Exception:
            logger.exception(
                "Guest transfer failed: reservation_id=%s guest_id=%s target_room_id=%s",
                reservation.pk, guest_id, target_id,
            )
            messages.error(request, _("Kişi transferi sırasında bir sunucu hatası oluştu. İşlem tamamlanmadı; lütfen tekrar deneyin."))
        return redirect(f"{reverse('room_transfer', args=[reservation.pk])}?guest_id={guest_id}&date={selected_date.isoformat()}")

    if request.method == "POST" and request.POST.get("target_room"):
        target_value = request.POST.get("target_room", "")
        target_id = int(target_value) if target_value.isascii() and target_value.isdecimal() and len(target_value) <= 18 else None
        error = None
        with transaction.atomic():
            Room.objects.select_for_update().order_by("pk").first()
            locked_reservation = get_object_or_404(
                Reservation.objects.select_for_update(), pk=reservation.pk,
                status=Reservation.Status.CHECKED_IN,
            )
            source = get_object_or_404(Room.objects.select_for_update(), pk=source_room.pk)
            target = Room.objects.select_for_update().filter(pk=target_id).first()
            current_plan = locked_reservation.room_plans.select_for_update().filter(room=source).first()
            current_start = current_plan.effective_check_in if current_plan else locked_reservation.check_in
            current_end = current_plan.effective_check_out if current_plan else locked_reservation.check_out
            if target is None or target.pk == source.pk:
                error = _("Geçerli bir hedef oda seçin.")
            elif not (
                source in locked_reservation.assigned_rooms
                or locked_reservation.room_plans.filter(room=source).exists()
            ):
                error = _("Kaynak oda rezervasyona ait değil; sayfayı yenileyin.")
            elif target in locked_reservation.assigned_rooms:
                error = _("Hedef oda bu rezervasyona zaten atanmış.")
            elif current_plan and current_plan.effective_status != Reservation.Status.CHECKED_IN:
                error = _("Yalnızca check-in yapılmış oda transfer edilebilir.")
            elif RoomDateLock.objects.filter(room=source, reservation=locked_reservation).exists():
                error = _("Kaynak odada kilitli tarihler var. Önce oda kilitlerini kaldırın.")
            elif not room_available_for_stay(
                target, current_start, current_end,
                ignore_reservation_id=locked_reservation.pk,
            ):
                error = _("Hedef oda konaklamanın tamamında müsait değil veya blokajlı.")
            else:
                confirmation_data = {
                    "reservation": locked_reservation.pk,
                    "source": source.pk,
                    "target": target.pk,
                    "start": current_start.isoformat(),
                    "end": current_end.isoformat(),
                }
                confirmed = False
                token = request.POST.get("confirm_room_type", "")
                if token == "yes" and request.POST.get("return_to") == "rooms":
                    confirmed = True
                elif token:
                    try:
                        confirmed = signing.loads(
                            token, salt="room-transfer-type", max_age=600,
                        ) == confirmation_data
                    except signing.BadSignature:
                        confirmed = False
                if target.room_type != source.room_type and not confirmed:
                    if request.POST.get("return_to") == "rooms":
                        messages.error(
                            request,
                            _(
                                "Oda tipi uyuşmuyor: %(source)s numaralı odanın tipi "
                                "%(source_type)s; %(target)s numaralı hedef odanın tipi "
                                "%(target_type)s. Transfer yapılmadı."
                            ) % {
                                "source": source.number,
                                "source_type": source.room_type,
                                "target": target.number,
                                "target_type": target.room_type,
                            },
                        )
                        return redirect("rooms")
                    transfer_confirmation = {
                        "token": signing.dumps(confirmation_data, salt="room-transfer-type"),
                        "target": target.pk,
                        "target_number": target.number,
                        "target_type": target.room_type,
                        "source_type": source.room_type,
                    }
                else:
                    assignment = None
                    if locked_reservation.room_id == source.pk:
                        # The main reservation room is the source of truth for
                        # assigned_rooms and the room-status calendar. Keep it
                        # synchronized with the per-room stay plan.
                        locked_reservation.room = target
                        locked_reservation.save(update_fields=["room"])
                    else:
                        assignment = locked_reservation.additional_room_assignments.select_for_update().filter(room=source).first()
                        if assignment is None:
                            error = _("Oda ataması değişmiş; sayfayı yenileyin.")
                        else:
                            assignment.room = target
                            assignment.save(update_fields=["room"])

                    if error is None and current_plan:
                        current_plan.room = target
                        current_plan.save(update_fields=["room"])

                    if error is None:
                        # A successful transfer releases the old physical room.
                        # Housekeeping state must not block sale availability.
                        source.housekeeping_status = Room.HousekeepingStatus.DIRTY
                        source.housekeeping_updated_at = timezone.now()
                        source.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
                        messages.success(
                            request,
                            _("Oda %(source)s → %(target)s olarak transfer edildi. Kaynak oda kirli olarak işaretlendi; mevcut konaklama fiyatı korundu.") % {
                                "source": source.number, "target": target.number,
                            },
                        )
                        # Room transfers always finish at the room dashboard.
                        # This avoids stale folio/transfer URLs after the room assignment changes.
                        return redirect("rooms")
        if error:
            messages.error(request, error)

    active_reservations = list(
        Reservation.objects.filter(
            status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN],
            check_in__lt=visible_dates[-1] + timedelta(days=1),
            check_out__gt=visible_dates[0],
        ).select_related("room").prefetch_related(
            "additional_room_assignments__room", "room_plans__room",
        ).distinct()
    )
    occupancy = {}
    for booking in active_reservations:
        for assigned_room in booking.assigned_rooms:
            plan = next((item for item in booking.room_plans.all() if item.room_id == assigned_room.pk), None)
            start = plan.effective_check_in if plan else booking.check_in
            end = plan.effective_check_out if plan else booking.check_out
            status = plan.effective_status if plan else booking.status
            for visible_date in visible_dates:
                if start <= visible_date < end and status in (
                    Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                ):
                    occupancy.setdefault((assigned_room.pk, visible_date), {
                        "reservation": booking,
                        "status": status,
                        "person_count": (
                            plan.planned_guest_count
                            if plan and plan.planned_guest_count is not None
                            else booking.guest_count
                        ),
                    })

    locked_cells = set(RoomDateLock.objects.filter(
        date__gte=visible_dates[0], date__lte=visible_dates[-1],
    ).values_list("room_id", "date"))
    room_rows = []
    assigned_room_ids = {assigned.pk for assigned in reservation.assigned_rooms}
    rooms = list(Room.objects.order_by("room_type", "number"))
    room_types = {room.room_type for room in rooms}
    base_room_type = min(
        room_types,
        key=lambda value: (ROOM_TYPE_RANKS.get(value.upper(), 0), value),
        default=None,
    )
    available_room_numbers = set()
    if base_room_type:
        availability = availability_options(
            base_room_type, stay_start, stay_end,
            ignore_reservation_id=reservation.pk,
            include_tariffs=False,
        )
        available_room_numbers = {
            number
            for option in availability["options"]
            for number in option["room_numbers"]
        }
    room_types = sorted({room.room_type for room in rooms})
    for room in rooms:
        target_room_plan = reservation.room_plans.filter(room=room).first() if guest_transfer else None
        can_transfer_to_room = (
            room.pk != source_room.pk
        ) if guest_transfer else (
            room.pk not in assigned_room_ids
            and room.number in available_room_numbers
        )
        if selected_room_type and room.room_type != selected_room_type:
            continue
        cells = []
        for visible_date in visible_dates:
            occupied = occupancy.get((room.pk, visible_date))
            cells.append({
                "date": visible_date,
                "reservation": occupied["reservation"] if occupied else None,
                "status": occupied["status"] if occupied else None,
                "is_locked": (room.pk, visible_date) in locked_cells,
                "is_source": room.pk == source_room.pk,
                "is_stay_date": (
                    target_room_plan.effective_check_in <= visible_date < target_room_plan.effective_check_out
                    if guest_transfer and target_room_plan else stay_start <= visible_date < stay_end
                ),
                "price": occupied["reservation"].price if occupied else None,
                "currency": occupied["reservation"].currency if occupied else "",
                "guest_name": occupied["reservation"].guest_name if occupied else "",
                "reservation_id": occupied["reservation"].pk if occupied else None,
                "person_count": occupied["person_count"] if occupied else 0,
            })
        selected_cell = next(
            (cell for cell in cells if cell["date"] == selected_date),
            None,
        )
        room_rows.append({
            "room": room, "cells": cells, "can_transfer": can_transfer_to_room,
            "person_count": selected_cell["person_count"] if selected_cell else 0,
        })

    return render(request, "hotel/room_transfer.html", {
        "reservation": reservation,
        "source_room": source_room,
        "guest_transfer": guest_transfer,
        "transfer_guest": transfer_guest,
        "source_plan": source_plan,
        "stay_start": stay_start,
        "stay_end": stay_end,
        "date_form": date_form,
        "selected_date": selected_date,
        "previous_date": selected_date - timedelta(days=1),
        "next_date": selected_date + timedelta(days=1),
        "visible_dates": visible_dates,
        "room_rows": room_rows,
        "transfer_confirmation": transfer_confirmation,
        "monthly": monthly,
        "long_date": long_date,
        "simple": simple,
        "show_price": show_price,
        "selected_room_type": selected_room_type,
        "room_type_choices": room_types,
        "end_date": visible_dates[-1],
        "room_type_choices": room_types,
        "selected_room_type": selected_room_type,
    })


@login_required
@require_http_methods(["GET", "POST"])
def room_block(request):
    business_date = current_business_day().date
    date_form = RoomBlockDateForm(
        request.POST if request.method == "POST" else (
            request.GET if "date" in request.GET else None
        ),
        initial={"date": business_date},
    )
    selected_date = business_date
    if date_form.is_valid():
        selected_date = date_form.cleaned_data["date"]
    monthly = request.GET.get("monthly") == "1" or request.POST.get("monthly") == "1"
    if monthly:
        visible_dates = [selected_date + timedelta(days=offset) for offset in range(30)]
    else:
        visible_dates = [selected_date + timedelta(days=offset) for offset in range(7)]

    block_confirmation = None
    if request.method == "POST" and request.POST.get("action") in ("lock_room", "unlock_room"):
        room_value = request.POST.get("room", "")
        date_value = request.POST.get("stay_date", "")
        try:
            lock_date = date.fromisoformat(date_value)
        except ValueError:
            lock_date = None
        room_id = int(room_value) if room_value.isascii() and room_value.isdecimal() and len(room_value) <= 18 else None
        reservation_value = request.POST.get("reservation", "")
        reservation_id = int(reservation_value) if reservation_value.isascii() and reservation_value.isdecimal() and len(reservation_value) <= 18 else None
        if not date_form.is_valid() or not lock_date or not visible_dates[0] <= lock_date <= visible_dates[-1]:
            messages.error(request, _("Geçerli bir oda tarihi seçin."))
        else:
            with transaction.atomic():
                Room.objects.select_for_update().order_by("pk").first()
                room = Room.objects.select_for_update().filter(pk=room_id).first()
                reservation = Reservation.objects.select_for_update().filter(pk=reservation_id).first()
                if room is None or reservation is None:
                    messages.error(request, _("Geçerli bir oda seçin."))
                elif request.POST["action"] == "lock_room":
                    room_plan = reservation.room_plans.filter(room=room).first()
                    if (
                        reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
                        or not reservation.check_in <= lock_date < reservation.check_out
                        or room not in reservation.assigned_rooms
                        or (room_plan is not None and not _room_plan_occupies(room_plan, lock_date))
                    ):
                        messages.error(request, _("Yalnızca seçili rezervasyonun dolu oda hücresi kilitlenebilir."))
                    else:
                        RoomDateLock.objects.get_or_create(
                            room=room, reservation=reservation, date=lock_date,
                        )
                        messages.success(request, _("Rezervasyon hücresi kilitlendi."))
                else:
                    deleted = RoomDateLock.objects.filter(
                        room=room, reservation=reservation, date=lock_date,
                    ).delete()[0]
                    if deleted:
                        messages.success(request, _("Rezervasyon hücresinin kilidi açıldı."))
                    else:
                        messages.error(request, _("Bu tarih için oda kilidi bulunamadı."))
        suffix = f"&reservation={reservation_id}" if reservation_id else ""
        monthly_query = "&monthly=1" if monthly else ""
        return redirect(f'{reverse("room_block")}?date={selected_date.isoformat()}{suffix}{monthly_query}')
    if request.method == "POST" and request.POST.get("action") == "move_room":
        reservation_value = request.POST.get("reservation", "")
        source_value = request.POST.get("source_room", "")
        target_value = request.POST.get("target_room", "")
        source_date_value = request.POST.get("source_date", "")
        target_date_value = request.POST.get("target_date", "")
        try:
            source_date = date.fromisoformat(source_date_value)
            target_date = date.fromisoformat(target_date_value)
        except ValueError:
            source_date = target_date = None
        reservation_id = int(reservation_value) if reservation_value.isascii() and reservation_value.isdecimal() and len(reservation_value) <= 18 else None
        source_id = int(source_value) if source_value.isascii() and source_value.isdecimal() and len(source_value) <= 18 else None
        target_id = int(target_value) if target_value.isascii() and target_value.isdecimal() and len(target_value) <= 18 else None
        error = None
        with transaction.atomic():
            Room.objects.select_for_update().order_by("pk").first()
            reservation = Reservation.objects.select_for_update().filter(pk=reservation_id).first()
            source = Room.objects.select_for_update().filter(pk=source_id).first()
            target = Room.objects.select_for_update().filter(pk=target_id).first()
            source_plan = (
                reservation.room_plans.filter(room=source).first() if reservation and source else None
            )
            if not all((reservation, source, target)) or source_date is None or target_date is None:
                error = _("Geçerli bir oda ve tarih seçin.")
            elif reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
                error = _("Yalnızca aktif rezervasyonların oda ve tarihleri değiştirilebilir.")
            elif source not in reservation.assigned_rooms:
                error = _("Rezervasyonun oda ataması değişmiş; sayfayı yenileyin.")
            elif source_plan and (
                source_plan.effective_status == Reservation.Status.CHECKED_OUT
                or not source_plan.effective_check_in <= source_date < source_plan.effective_check_out
            ):
                error = _("Sürüklenen oda hücresi artık geçerli değil.")
            elif not source_plan and not reservation.check_in <= source_date < reservation.check_out:
                error = _("Sürüklenen rezervasyon hücresi artık geçerli değil.")
            elif RoomDateLock.objects.filter(reservation=reservation, room=source).exists():
                error = _("Kilidi açılmadan bu rezervasyonun oda veya tarihi değiştirilemez.")
            else:
                delta = target_date - source_date
                old_start = source_plan.effective_check_in if source_plan else reservation.check_in
                old_end = source_plan.effective_check_out if source_plan else reservation.check_out
                new_start = old_start + delta
                new_end = old_end + delta
                if new_start >= new_end:
                    error = _("Yeni giriş ve çıkış tarihleri geçerli değil.")
                elif not room_available_for_stay(
                    target, new_start, new_end, ignore_reservation_id=reservation.pk,
                ):
                    error = _("Hedef oda yeni konaklama tarihleri boyunca müsait değil.")
                else:
                    if source != target:
                        if reservation.room_id == source.pk:
                            reservation.room = target
                            reservation.save(update_fields=["room"])
                        else:
                            assignment = reservation.additional_room_assignments.filter(room=source).first()
                            if assignment is None:
                                error = _("Rezervasyonun oda ataması değişmiş; sayfayı yenileyin.")
                            else:
                                assignment.room = target
                                assignment.save(update_fields=["room"])
                    if error is None and delta:
                        if source_plan:
                            if source_plan.check_in is not None:
                                source_plan.check_in = source_plan.check_in + delta
                            if source_plan.check_out is not None:
                                source_plan.check_out = source_plan.check_out + delta
                            source_plan.room = target
                            source_plan.save(update_fields=["check_in", "check_out", "room"])
                        reservation.check_in = reservation.check_in + delta
                        reservation.check_out = reservation.check_out + delta
                        reservation.save(update_fields=["check_in", "check_out"])
                        rate_order = "-service_date" if delta.days > 0 else "service_date"
                        for nightly_rate in reservation.nightly_rates.order_by(rate_order):
                            nightly_rate.service_date = nightly_rate.service_date + delta
                            nightly_rate.save(update_fields=["service_date"])
                    elif error is None and source_plan and source != target:
                        source_plan.room = target
                        source_plan.save(update_fields=["room"])
                    if error is None:
                        if source != target and reservation.status == Reservation.Status.CHECKED_IN:
                            source.housekeeping_status = Room.HousekeepingStatus.DIRTY
                            source.housekeeping_updated_at = timezone.now()
                            source.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
                        if delta:
                            messages.success(request, _("Rezervasyon tarihleri güncellendi."))
                        if source != target:
                            messages.success(request, _("Oda transferi tamamlandı."))
        if error:
            messages.error(request, error)
        monthly_query = "&monthly=1" if monthly else ""
        return redirect(
            f'{reverse("room_block")}?date={selected_date.isoformat()}'
            f'&reservation={reservation_id or ""}{monthly_query}'
        )
    if request.method == "POST":
        reservation_value = request.POST.get("reservation", "")
        room_value = request.POST.get("room", "")
        room_number = request.POST.get("room_number", "").strip()
        replace_value = request.POST.get("replace_room_id", "")
        replace_room_id = int(replace_value) if replace_value.isascii() and replace_value.isdecimal() and len(replace_value) <= 18 else None
        stay_date_value = request.POST.get("stay_date", "")
        reservation_id = (
            int(reservation_value)
            if reservation_value.isascii() and reservation_value.isdecimal()
            and len(reservation_value) <= 18 else None
        )
        room_id = (
            int(room_value)
            if room_value.isascii() and room_value.isdecimal() and len(room_value) <= 18
            else None
        )
        requested_room = (
            Room.objects.filter(pk=room_id).first() if room_id
            else Room.objects.filter(number__iexact=room_number).first() if room_number
            else None
        )
        reservation = Reservation.objects.filter(
            pk=reservation_id, status=Reservation.Status.RESERVED, check_in=selected_date,
        ).first() if reservation_id else None
        error = None
        if not date_form.is_valid():
            error = _("Geçerli bir tarih seçin.")
        elif reservation is None:
            error = _("Rezervasyon bulunamadı veya seçilen güne ait değil.")
        elif requested_room is None:
            error = _("Geçerli bir oda seçin.")
        elif stay_date_value:
            try:
                clicked_date = date.fromisoformat(stay_date_value)
            except ValueError:
                error = _("Geçerli bir oda tarihi seçin.")
            else:
                if not reservation.check_in <= clicked_date < reservation.check_out:
                    error = _("Oda yalnızca rezervasyonun konaklama tarihleri için atanabilir.")

        if error is None:
            with transaction.atomic():
                Room.objects.select_for_update().order_by("pk").first()
                locked_reservation = get_object_or_404(
                    Reservation.objects.select_for_update(), pk=reservation.pk,
                )
                room = get_object_or_404(Room.objects.select_for_update(), pk=requested_room.pk)
                existing_extra_ids = set(locked_reservation.additional_room_assignments.values_list(
                    "room_id", flat=True,
                ))
                assigned_count = int(locked_reservation.room_id is not None) + len(existing_extra_ids)
                if locked_reservation.status != Reservation.Status.RESERVED:
                    error = _("Yalnızca bekleyen rezervasyonlara oda atanabilir.")
                elif locked_reservation.check_in != selected_date or (
                    stay_date_value and not locked_reservation.check_in <= clicked_date < locked_reservation.check_out
                ):
                    error = _("Rezervasyon tarihleri değişti. Lütfen yeniden deneyin.")
                elif replace_room_id is None and assigned_count >= max(1, locked_reservation.room_count):
                    error = _("Rezervasyon için gerekli oda sayısı zaten atanmış.")
                elif replace_room_id is not None and replace_room_id not in {locked_reservation.room_id, *existing_extra_ids}:
                    error = _("Değiştirilecek oda ataması bulunamadı; sayfayı yenileyin.")
                elif room.pk == locked_reservation.room_id or room.pk in existing_extra_ids:
                    error = _("Bu oda rezervasyona zaten atanmış.")
                elif not room_available_for_stay(
                    room, locked_reservation.check_in, locked_reservation.check_out,
                    ignore_reservation_id=locked_reservation.pk,
                ):
                    error = _("Seçilen oda, rezervasyonun tüm konaklama tarihleri boyunca müsait değil.")
                else:
                    confirmation_data = {
                        "reservation": locked_reservation.pk, "room": room.pk,
                        "replace_room": replace_room_id,
                        "reservation_type": locked_reservation.room_type,
                        "room_type": room.room_type,
                        "check_in": locked_reservation.check_in.isoformat(),
                        "check_out": locked_reservation.check_out.isoformat(),
                    }
                    confirmed = False
                    token = request.POST.get("confirm_type_change", "")
                    if token:
                        try:
                            confirmed = signing.loads(token, salt="room-block-type", max_age=600) == confirmation_data
                        except signing.BadSignature:
                            confirmed = False
                    if room.room_type != locked_reservation.room_type and not confirmed:
                        block_confirmation = {
                            "token": signing.dumps(confirmation_data, salt="room-block-type"),
                            "room": room.pk, "reservation": locked_reservation.pk,
                            "replace_room": replace_room_id, "stay_date": stay_date_value,
                        }
                    else:
                        if replace_room_id is not None:
                            old_room_id = replace_room_id
                            if locked_reservation.room_id == old_room_id:
                                locked_reservation.room = room
                                locked_reservation.save(update_fields=["room"])
                            else:
                                assignment = locked_reservation.additional_room_assignments.filter(room_id=old_room_id).first()
                                assignment.room = room
                                assignment.save(update_fields=["room"])
                            locked_reservation.room_plans.filter(room_id=old_room_id).update(room=room)
                            Guest.objects.filter(reservation=locked_reservation, room_id=old_room_id).update(room=room)
                            RoomDateLock.objects.filter(reservation=locked_reservation, room_id=old_room_id).delete()
                            messages.success(request, _("Oda %(old)s, %(new)s olarak değiştirildi.") % {"old": replace_room_id, "new": room.number})
                        else:
                            if locked_reservation.room_id is None:
                                locked_reservation.room = room
                                locked_reservation.save(update_fields=["room"])
                            else:
                                ReservationAdditionalRoom.objects.create(
                                    reservation=locked_reservation, room=room,
                                )
                            assigned_count += 1
                            messages.success(request, _("Oda %(room)s atandı.") % {"room": room.number})
                        if replace_room_id is None and assigned_count < max(1, locked_reservation.room_count):
                            messages.info(
                                request,
                                _("Bu rezervasyon için %(remaining)s oda daha atanmalı.") % {
                                    "remaining": max(1, locked_reservation.room_count) - assigned_count,
                                },
                            )
                        return redirect(
                            f'{reverse("room_block")}?date={selected_date.isoformat()}'
                            f'&reservation={locked_reservation.pk}'
                        )
        if error:
            messages.error(request, error)

    arrivals = list(
        Reservation.objects.filter(
            status=Reservation.Status.RESERVED, check_in=selected_date,
        ).select_related("room").prefetch_related("payments",
            "additional_room_assignments__room",
        ).order_by("reservation_id", "pk")
    )
    selected_id = request.GET.get("reservation") or request.POST.get("reservation")
    selected_reservation = next(
        (reservation for reservation in arrivals if str(reservation.pk) == str(selected_id)),
        arrivals[0] if arrivals else None,
    )
    assigned_rooms = []
    if selected_reservation:
        assigned_rooms = selected_reservation.assigned_rooms
    assigned_count = len(assigned_rooms)
    remaining_rooms = max(0, selected_reservation.room_count - assigned_count) if selected_reservation else 0
    assignable = bool(
        selected_reservation
        and remaining_rooms
        and selected_reservation.status == Reservation.Status.RESERVED
    )
    available_numbers = set()
    if assignable:
        availability = availability_options(
            "ECO", selected_reservation.check_in, selected_reservation.check_out,
            ignore_reservation_id=selected_reservation.pk, include_tariffs=False,
        )
        available_numbers = {
            number for option in availability["options"] for number in option["room_numbers"]
        }

    reservations = Reservation.objects.filter(
        status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN],
        check_in__lt=visible_dates[-1] + timedelta(days=1),
        check_out__gt=visible_dates[0],
    ).select_related("room").prefetch_related("additional_room_assignments__room", "room_plans")
    occupancy = {}
    occupancy_end = {}
    for reservation in reservations:
        for assigned_room in reservation.assigned_rooms:
            plan = next((p for p in reservation.room_plans.all() if p.room_id == assigned_room.pk), None)
            for visible_date in visible_dates:
                if (
                    _room_plan_occupies(plan, visible_date) if plan
                    else reservation.check_in <= visible_date < reservation.check_out
                ):
                    occupancy.setdefault((assigned_room.pk, visible_date), reservation)
                    occupancy_end.setdefault(
                        (assigned_room.pk, visible_date),
                        plan.effective_check_out if plan else reservation.check_out,
                    )
    locked_cells = set(RoomDateLock.objects.filter(
        date__gte=visible_dates[0], date__lte=visible_dates[-1],
    ).values_list("room_id", "date"))

    room_rows = []
    arrivals_data = []
    for arrival in arrivals:
        assigned = arrival.assigned_rooms
        arrivals_data.append({
            "reservation": arrival,
            "assigned_rooms": assigned,
            "rooms_json": json.dumps([
                {"id": room.pk, "number": room.number, "room_type": room.room_type}
                for room in assigned
            ]),
        })
    for room in Room.objects.order_by("room_type", "number"):
        cells = []
        for visible_date in visible_dates:
            current_reservation = occupancy.get((room.pk, visible_date))
            can_assign = bool(
                assignable and room.number in available_numbers
                and selected_reservation.check_in <= visible_date < selected_reservation.check_out
            )
            cells.append({
                "date": visible_date, "reservation": current_reservation,
                "is_locked": (room.pk, visible_date) in locked_cells,
                "can_assign": can_assign and current_reservation is None and (room.pk, visible_date) not in locked_cells,
                "is_selected": bool(
                    current_reservation and selected_reservation
                    and current_reservation.pk == selected_reservation.pk
                ),
                "is_departure": bool(
                    current_reservation and occupancy_end[(room.pk, visible_date)] == visible_date + timedelta(days=1)
                ),
            })
        room_rows.append({"room": room, "cells": cells})

    return render(request, "hotel/room_block.html", {
        "date_form": date_form, "selected_date": selected_date,
        "previous_date": selected_date - timedelta(days=1),
        "next_date": selected_date + timedelta(days=1),
        "visible_dates": visible_dates, "arrivals": arrivals,
        "arrivals_data": arrivals_data, "monthly": monthly,
        "selected_reservation": selected_reservation, "assigned_rooms": assigned_rooms,
        "assigned_count": assigned_count, "remaining_rooms": remaining_rooms,
        "assignable": assignable, "room_rows": room_rows,
        "block_confirmation": block_confirmation,
    })


@login_required
@require_GET
def room_block_selection(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.prefetch_related("additional_room_assignments__room"),
        pk=pk, status=Reservation.Status.RESERVED,
    )
    date_value = request.GET.get("date", "")
    try:
        selected_date = date.fromisoformat(date_value)
    except ValueError:
        return JsonResponse({"error": _("Geçerli bir tarih seçin.")}, status=400)
    if reservation.check_in != selected_date:
        return JsonResponse({"error": _("Rezervasyon artık bu tarihte başlamıyor.")}, status=409)
    assigned = reservation.assigned_rooms
    assignable = len(assigned) < max(1, reservation.room_count)
    available_numbers = set()
    if assignable:
        availability = availability_options(
            "ECO", reservation.check_in, reservation.check_out,
            ignore_reservation_id=reservation.pk, include_tariffs=False,
        )
        available_numbers = {
            number for option in availability["options"] for number in option["room_numbers"]
        }
    return JsonResponse({
        "id": reservation.pk,
        "room_type": reservation.room_type,
        "check_in": reservation.check_in.isoformat(),
        "check_in_display": reservation.check_in.strftime("%d.%m.%Y"),
        "check_out": reservation.check_out.isoformat(),
        "check_out_display": reservation.check_out.strftime("%d.%m.%Y"),
        "guest_count": reservation.guest_count,
        "room_count": reservation.room_count,
        "assigned": [
            {"id": room.pk, "number": room.number, "room_type": room.room_type}
            for room in assigned
        ],
        "remaining": max(0, reservation.room_count - len(assigned)),
        "assignable": assignable,
        "available_numbers": sorted(available_numbers),
    })


@login_required
@xframe_options_sameorigin
def cash_dashboard(request):
    modal = request.GET.get("modal") == "1"
    business_day = current_business_day()
    has_selected_date = "date" in request.GET
    form = CashDateForm(
        request.GET if has_selected_date else None,
        initial={"date": business_day.date},
    )
    valid_form = form.is_valid() if has_selected_date else True
    selected_date = (
        form.cleaned_data["date"] if has_selected_date and valid_form
        else None if has_selected_date else business_day.date
    )
    selected_user = form.cleaned_data.get("user") if has_selected_date and valid_form else None
    vouchers = CashVoucher.objects.filter(business_date=selected_date) if selected_date else CashVoucher.objects.none()
    if selected_user:
        vouchers = vouchers.filter(created_by=selected_user)
    voucher_in_try = sum((v.total_try for v in vouchers if v.direction == CashVoucher.Direction.IN), Decimal("0"))
    voucher_out_try = sum((v.total_try for v in vouchers if v.direction == CashVoucher.Direction.OUT), Decimal("0"))
    exchange_vouchers = [v for v in vouchers if v.operation_type in (
        CashVoucher.OperationType.EXCHANGE_BUY, CashVoucher.OperationType.EXCHANGE_SELL,
    )]
    exchange_totals = defaultdict(lambda: {"buy": Decimal("0"), "sell": Decimal("0")})
    for voucher in exchange_vouchers:
        key = "buy" if voucher.operation_type == CashVoucher.OperationType.EXCHANGE_BUY else "sell"
        exchange_totals[voucher.currency][key] += voucher.amount
    payments = RoomPayment.objects.select_related("reservation__room", "created_by").prefetch_related(
        "reservation__additional_room_assignments__room",
    )
    audit_postings = NightAuditPosting.objects.select_related("reservation").filter(audit__date=selected_date) if selected_date else NightAuditPosting.objects.none()
    if selected_date:
        payments = payments.filter(business_date=selected_date)
    else:
        payments = payments.none()
    if selected_user:
        payments = payments.filter(created_by=selected_user)

    totals = defaultdict(
        lambda: {
            RoomPayment.Method.CASH: Decimal("0"),
            RoomPayment.Method.CARD: Decimal("0"),
            RoomPayment.Method.BANK: Decimal("0"),
            "try": Decimal("0"),
        }
    )
    method_totals = defaultdict(lambda: Decimal("0"))
    total_try = Decimal("0")
    for payment in payments:
        totals[payment.currency][payment.method] += payment.total_currency
        totals[payment.currency]["try"] += payment.total_try
        method_totals[payment.method] += payment.total_try
        total_try += payment.total_try
    cash_total_try = method_totals[RoomPayment.Method.CASH] + voucher_in_try - voucher_out_try
    card_total_try = method_totals[RoomPayment.Method.CARD]

    # Kasa Durum penceresi: yalnızca kaynak kayıtlarda bulunan ödeme türlerini toplar.
    status_totals = {
        code: {"cash": Decimal("0"), "card": Decimal("0"), "mail_order": Decimal("0"), "city_ledger": Decimal("0")}
        for code in ("TRY", "EUR", "USD", "GBP")
    }
    for payment in payments:
        column = {
            RoomPayment.Method.CASH: "cash",
            RoomPayment.Method.CARD: "card",
        }.get(payment.method)
        if column and payment.currency in status_totals:
            status_totals[payment.currency][column] += payment.total_currency
    # Kasa fişlerindeki hesap kodları, ilgili sütuna güvenle eşlenebilir.
    voucher_columns = {"111": "cash", "113": "card", "122": "city_ledger"}
    for voucher in vouchers:
        if voucher.currency not in status_totals:
            continue
        if voucher.operation_type == CashVoucher.OperationType.EXCHANGE_BUY:
            status_totals[voucher.currency]["cash"] += voucher.amount
            continue
        if voucher.operation_type == CashVoucher.OperationType.EXCHANGE_SELL:
            status_totals[voucher.currency]["cash"] -= voucher.amount
            continue
        column = voucher_columns.get(voucher.account_name, "cash")
        sign = Decimal("1") if voucher.direction == CashVoucher.Direction.IN else Decimal("-1")
        status_totals[voucher.currency][column] += voucher.amount * sign
    cash_status_rows = [
        {"code": code, **status_totals[code]}
        for code in ("TRY", "EUR", "USD", "GBP")
    ]
    # The upper currency grid is foreign-currency-only.
    # TRY totals belong exclusively in the right-side TL summary.
    currency_rows = [
        {
            "code": code,
            "label": label,
            "collection": totals[code][RoomPayment.Method.CASH],
            "buy": exchange_totals[code]["buy"],
            "sell": exchange_totals[code]["sell"],
            "balance": (
                totals[code][RoomPayment.Method.CASH]
                + exchange_totals[code]["buy"]
                - exchange_totals[code]["sell"]
            ),
            "pos": Decimal("0"),
            "payment_total": totals[code][RoomPayment.Method.CASH],
        }
        for code, label in CURRENCY_CHOICES
        if code != "TRY" and (
            totals[code][RoomPayment.Method.CASH] > 0
            or exchange_totals[code]["buy"] > 0
            or exchange_totals[code]["sell"] > 0
        )
    ]
    return render(
        request,
        "hotel/cash_dashboard.html",
        {
            "modal": modal,
            "date_form": form,
            "business_day": business_day,
            "selected_date": selected_date,
            "selected_user": selected_user,
            "users": form.fields["user"].queryset,
            "payments": payments,
            "cash_vouchers": vouchers,
            "exchange_vouchers": exchange_vouchers,
            "currency_choices": CURRENCY_CHOICES,
            "voucher_form": CashVoucherForm(initial={"business_date": selected_date or business_day.date, "exchange_rate": 1}),
            "voucher_in_try": voucher_in_try,
            "voucher_out_try": voucher_out_try,
            "voucher_dialog_open": request.GET.get("voucher") == "1",
            "audit_postings": audit_postings,
            "currency_rows": currency_rows,
            "cash_status_rows": cash_status_rows,
            "method_totals": method_totals,
            "total_try": total_try,
            "cash_total_try": cash_total_try,
            "card_total_try": card_total_try,
        },
    )


@login_required
@require_POST
def cash_voucher_create(request):
    form = CashVoucherForm(request.POST)
    if form.is_valid():
        voucher = form.save(commit=False)
        voucher.business_date = current_business_day().date
        if voucher.operation_type == CashVoucher.OperationType.EXCHANGE_BUY:
            voucher.direction = CashVoucher.Direction.OUT
        elif voucher.operation_type == CashVoucher.OperationType.EXCHANGE_SELL:
            voucher.direction = CashVoucher.Direction.IN
        if voucher.operation_type in (
            CashVoucher.OperationType.EXCHANGE_BUY, CashVoucher.OperationType.EXCHANGE_SELL,
        ) and voucher.currency == "TRY":
            form.add_error("currency", _("Döviz alış/satış için TL dışında bir para birimi seçin."))
            messages.error(request, _("Döviz işlemi kaydedilemedi. Lütfen döviz türünü kontrol edin."))
            return redirect(f"{reverse('cash_dashboard')}?date={voucher.business_date.isoformat()}")
        if voucher.currency == "TRY":
            voucher.exchange_rate = Decimal("1")
        voucher.total_try = (voucher.amount * voucher.exchange_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        voucher.created_by = request.user
        voucher.save()
        messages.success(request, _("Kasa fişi kaydedildi."))
        return redirect(f"{reverse('cash_dashboard')}?date={voucher.business_date.isoformat()}&voucher=1")
    messages.error(request, _("Kasa fişi kaydedilemedi. Lütfen alanları kontrol edin."))
    date_value = current_business_day().date.isoformat()
    return redirect(f"{reverse('cash_dashboard')}?date={date_value}&voucher=1")


@login_required
@xframe_options_sameorigin
def room_payment(request, pk):
    modal = request.GET.get("modal") == "1"
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "additional_room_assignments__room",
        ), pk=pk,
    )
    if reservation.status == Reservation.Status.CANCELLED:
        if modal:
            return render(request, "hotel/payment_result.html", {
                "reservation": reservation, "error": _("İptal edilmiş rezervasyona ödeme eklenemez."),
            }, status=400)
        messages.error(request, _("İptal edilmiş rezervasyona ödeme eklenemez."))
        return redirect("reservation_detail", pk=pk)
    if request.method == "GET" and modal and request.GET.get("saved") == "1":
        return render(request, "hotel/payment_result.html", {"reservation": reservation, "saved": True})
    rate_error = None
    exchange_rate = 1 if reservation.currency == "TRY" else None
    exchange_rate_date = None
    checkout_requested = request.GET.get("checkout") == "1"
    checkout_plan_id = request.GET.get("checkout_plan", "")
    if checkout_plan_id and (not checkout_plan_id.isascii() or not checkout_plan_id.isdecimal() or len(checkout_plan_id) > 18):
        raise Http404
    if checkout_requested and not checkout_plan_id:
        raise Http404
    if request.method == "POST":
        currency = request.POST.get("currency", "")
        try:
            exchange_rate, exchange_rate_date = get_tcmb_rate(currency)
        except TCMBRateUnavailable as error:
            rate_error = str(error)

    form = RoomPaymentForm(
        request.POST if request.method == "POST" else None,
        reservation=reservation, room_id=_financial_room_id(request),
        initial={
            "currency": reservation.currency,
            "exchange_rate": exchange_rate,
            **({
                "document_number": (
                    _("DEPOSIT") if request.LANGUAGE_CODE.startswith("en") else _("DEPOZİTO")
                )
            } if request.GET.get("early_payment") == "1" else {}),
        },
    )
    if rate_error:
        form.add_error("currency", rate_error)
    if request.method == "POST" and form.is_valid():
        cleaned = form.cleaned_data
        precise_total_currency = (
            cleaned["amount"] * (Decimal("100") - cleaned["discount_percent"]) / Decimal("100")
        )
        total_currency = precise_total_currency.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        # Convert using the unrounded currency amount so the operator can tune an exact TL total.
        total_try = (precise_total_currency * cleaned["exchange_rate"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        with transaction.atomic():
            business_day = lock_business_day()
            locked_reservation = get_object_or_404(
                Reservation.objects.select_for_update(), pk=pk
            )
            if locked_reservation.status == Reservation.Status.CANCELLED:
                if modal:
                    return render(request, "hotel/payment_result.html", {
                        "reservation": locked_reservation, "error": _("İptal edilmiş rezervasyona ödeme eklenemez."),
                    }, status=400)
                messages.error(request, _("İptal edilmiş rezervasyona ödeme eklenemez."))
                return redirect("reservation_detail", pk=pk)
            room_plan = _financial_room_plan(locked_reservation, form)
            if room_plan is None:
                form.add_error(None, _("Oda planı değişti; sayfayı yenileyip tekrar deneyin."))
                return render(request, "hotel/room_payment.html", {
                    "reservation": locked_reservation, "form": form, "modal": modal,
                    "balance": room_plan_balance(room_plan) if room_plan else reservation_balance(locked_reservation),
                    "payments": locked_reservation.payments.filter(room_plan=room_plan).select_related("created_by")[:12] if room_plan else locked_reservation.payments.select_related("created_by")[:12],
                })
            payment = RoomPayment.objects.create(
                reservation=locked_reservation,
                room_plan=room_plan,
                business_date=business_day.date,
                created_by=request.user,
                document_number=cleaned["document_number"],
                method=cleaned["method"],
                currency=cleaned["currency"],
                amount=cleaned["amount"],
                exchange_rate=cleaned["exchange_rate"],
                exchange_rate_date=exchange_rate_date,
                discount_percent=cleaned["discount_percent"],
                total_currency=total_currency,
                total_try=total_try,
                description=cleaned["description"],
            )
            checkout_completed = False
            if checkout_requested:
                if room_plan.pk != int(checkout_plan_id) or room_plan.room_id != _financial_room_id(request):
                    form.add_error(None, _("Check-out oda bilgisi değişti; ödeme kaydedildi ancak check-out yapılmadı."))
                elif room_plan_balance(room_plan) == 0 and room_plan.effective_status == Reservation.Status.CHECKED_IN:
                    room = Room.objects.select_for_update().get(pk=room_plan.room_id)
                    room_plan.status = Reservation.Status.CHECKED_OUT
                    room_plan.checked_out_on = business_day.date
                    room_plan.checked_out_at = timezone.now()
                    room_plan.save(update_fields=["status", "checked_out_on", "checked_out_at"])
                    room.housekeeping_status = Room.HousekeepingStatus.DIRTY
                    room.housekeeping_updated_at = timezone.now()
                    room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
                    checkout_completed = True
        messages.success(
            request,
            _("Ödeme kaydedildi: %(amount)s %(currency)s (%(total)s TL).") % {
                "amount": payment.total_currency, "currency": payment.get_currency_display(), "total": payment.total_try,
            },
        )
        if checkout_requested:
            if checkout_completed:
                messages.success(request, _("Ödeme tamamlandı; oda check-out yapıldı."))
                if modal:
                    return render(request, "hotel/payment_result.html", {
                        "reservation": locked_reservation, "saved": True,
                        "checkout_completed": True,
                    })
                return redirect("rooms")
            messages.warning(request, _("Ödeme kaydedildi. Oda bakiyesi sıfırlanmadıysa kalan tutarı kapatın."))
            return redirect(f"{reverse('room_payment', args=[reservation.pk])}?room={_financial_room_id(request)}&checkout=1&checkout_plan={checkout_plan_id}")
        if modal:
            return redirect(f"{reverse('room_payment', args=[reservation.pk])}?modal=1&saved=1")
        return redirect("reservation_detail", pk=reservation.pk)
    return render(request, "hotel/room_payment.html", {
        "reservation": reservation, "form": form, "modal": modal,
        "balance": _financial_balance_for_request(reservation, request),
        "payments": reservation.payments.filter(room_plan=_financial_room_plan_for_request(reservation, request)).select_related("created_by")[:12] if _financial_room_plan_for_request(reservation, request) else reservation.payments.select_related("created_by")[:12],
    })


@login_required
@require_GET
def room_posting_select(request):
    reservations = Reservation.objects.filter(status=Reservation.Status.CHECKED_IN).select_related(
        "room",
    ).prefetch_related("additional_room_assignments__room").order_by("room__number", "pk")
    return render(request, "hotel/room_posting_select.html", {"reservations": reservations})


@login_required
@xframe_options_sameorigin
@require_http_methods(["GET", "POST"])
def room_posting(request, pk):
    modal = request.GET.get("modal") == "1"
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related("additional_room_assignments__room"), pk=pk,
    )
    if request.method == "GET" and modal and request.GET.get("saved") == "1":
        return render(request, "hotel/payment_result.html", {
            "reservation": reservation, "saved": True, "posting_mode": True,
            "checkout_completed": request.GET.get("checkout_completed") == "1",
        })
    if reservation.status != Reservation.Status.CHECKED_IN:
        if modal:
            return render(request, "hotel/payment_result.html", {
                "reservation": reservation, "posting_mode": True,
                "error": _("Posting yalnızca check-in yapılmış konaklamaya eklenebilir."),
            }, status=400)
        messages.error(request, _("Posting yalnızca check-in yapılmış konaklamaya eklenebilir."))
        return redirect("room_folio", pk=pk)
    rate_error = None
    exchange_rate = Decimal("1") if reservation.currency == "TRY" else None
    exchange_rate_date = None
    if request.method == "POST":
        try:
            exchange_rate, exchange_rate_date = get_tcmb_rate(request.POST.get("currency", ""))
        except TCMBRateUnavailable as error:
            rate_error = str(error)
    checkout_requested = request.GET.get("checkout") == "1"
    checkout_plan_id = request.GET.get("checkout_plan", "")
    checkout_plan = None
    if checkout_plan_id:
        if not checkout_plan_id.isascii() or not checkout_plan_id.isdecimal() or len(checkout_plan_id) > 18:
            raise Http404
        checkout_plan = get_object_or_404(reservation.room_plans.select_related("room_type_plan"), pk=int(checkout_plan_id))
    posting_initial = {"currency": reservation.currency, "exchange_rate": exchange_rate}
    if checkout_requested:
        day = current_business_day()
        accommodation = _checkout_accommodation_details(reservation, day.date, checkout_plan)
        if accommodation:
            posting_initial.update({
                "account": ManualPosting.Account.ACCOMMODATION,
                "amount": accommodation["amount"],
                "currency": accommodation["currency"],
                "description": _("Aynı gün erken çıkış konaklama bedeli"),
            })
    form = ManualPostingForm(
        request.POST if request.method == "POST" else None,
        reservation=reservation, room_id=_financial_room_id(request),
        initial=posting_initial,
    )
    if rate_error:
        form.add_error("currency", rate_error)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        precise_total_currency = data["amount"] * (Decimal("100") - data["discount_percent"]) / Decimal("100")
        total_currency = precise_total_currency.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        # Convert using the unrounded currency amount so the operator can tune an exact TL total.
        total_try = (precise_total_currency * data["exchange_rate"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP,
        )
        with transaction.atomic():
            day = lock_business_day()
            locked = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            if locked.status != Reservation.Status.CHECKED_IN:
                form.add_error(None, _("Konaklama artık check-in durumunda değil; posting kaydedilmedi."))
            else:
                room_plan = _financial_room_plan(locked, form)
                if room_plan is None:
                    form.add_error(None, _("Oda planı değişti; sayfayı yenileyip tekrar deneyin."))
                    return render(request, "hotel/room_payment.html", {
                        "reservation": locked, "form": form, "modal": modal, "posting_mode": True,
                        "balance": reservation_balance(locked), "postings": locked.manual_postings.all()[:12],
                    })
                if room_plan.effective_status != Reservation.Status.CHECKED_IN:
                    form.add_error(None, _("Posting yalnızca check-in yapılmış odaya eklenebilir."))
                    return render(request, "hotel/room_payment.html", {
                        "reservation": locked, "form": form, "modal": modal, "posting_mode": True,
                        "balance": reservation_balance(locked), "postings": locked.manual_postings.all()[:12],
                    })
                if checkout_requested and data["account"] != ManualPosting.Account.ACCOMMODATION:
                    form.add_error("account", _("Checkout için Konaklama Bedeli (001) postingi seçilmelidir."))
                    return render(request, "hotel/room_payment.html", {
                        "reservation": locked, "form": form, "modal": modal, "posting_mode": True,
                        "balance": reservation_balance(locked), "postings": locked.manual_postings.all()[:12],
                    })
                ManualPosting.objects.create(
                    reservation=locked, room_plan=room_plan, business_date=day.date, created_by=request.user,
                    document_number=data["document_number"], account=data["account"],
                    amount=data["amount"], currency=data["currency"],
                    exchange_rate=data["exchange_rate"], exchange_rate_date=exchange_rate_date,
                    discount_percent=data["discount_percent"], total_currency=total_currency,
                    total_try=total_try, description=data["description"],
                )
                if checkout_requested:
                    if checkout_plan_id:
                        plans = list(
                            locked.room_plans.select_for_update().select_related("room", "room_type_plan").order_by("position")
                        )
                        target_plan = next((item for item in plans if item.pk == int(checkout_plan_id)), None)
                        if target_plan and room_plan_balance(target_plan) == 0:
                            room = Room.objects.select_for_update().get(pk=target_plan.room_id)
                            _initialize_room_statuses(locked, plans)
                            target_plan.status = Reservation.Status.CHECKED_OUT
                            target_plan.checked_out_on = day.date
                            target_plan.checked_out_at = timezone.now()
                            target_plan.save(update_fields=["status", "checked_out_on", "checked_out_at"])
                            room.housekeeping_status = Room.HousekeepingStatus.DIRTY
                            room.housekeeping_updated_at = timezone.now()
                            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
                            _sync_reservation_status(locked, plans, day)
                            messages.success(request, _("Konaklama postingi kaydedildi ve oda check-out yapıldı."))
                            if modal:
                                return redirect(f"{reverse('room_posting', args=[pk])}?modal=1&saved=1&checkout_completed=1")
                            return redirect("rooms")
                    elif locked.room_count == 1 and not _has_individual_stays(locked) and reservation_balance(locked) == 0:
                        locked.status = Reservation.Status.CHECKED_OUT
                        locked.checked_out_at = timezone.now()
                        locked.checked_out_on = day.date
                        locked.save(update_fields=["status", "checked_out_at", "checked_out_on"])
                        rooms = Room.objects.select_for_update().filter(
                            pk__in=[room.pk for room in locked.assigned_rooms],
                        ).order_by("pk")
                        for room in rooms:
                            room.housekeeping_status = Room.HousekeepingStatus.DIRTY
                            room.housekeeping_updated_at = timezone.now()
                            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
                        messages.success(request, _("Konaklama postingi kaydedildi ve oda check-out yapıldı."))
                        if modal:
                            return redirect(f"{reverse('room_posting', args=[pk])}?modal=1&saved=1&checkout_completed=1")
                        return redirect("rooms")
                    messages.warning(request, _("Posting kaydedildi ancak bakiye sıfır olmadığı için check-out yapılmadı."))
                else:
                    messages.success(request, _("Posting kaydedildi."))
                if modal:
                    return redirect(f"{reverse('room_posting', args=[pk])}?modal=1&saved=1")
                if checkout_plan_id:
                    return redirect(f"{reverse('room_folio', args=[pk])}?room_plan={checkout_plan_id}")
                return redirect("room_folio", pk=pk)
    return render(request, "hotel/room_payment.html", {
        "reservation": reservation, "form": form, "modal": modal, "posting_mode": True,
        "balance": reservation_balance(reservation), "postings": reservation.manual_postings.all()[:12],
    })


@login_required
@require_GET
def tcmb_rates(request):
    try:
        result = get_tcmb_rates()
    except TCMBRateUnavailable as error:
        return JsonResponse({"error": str(error)}, status=503)
    return JsonResponse({
        "rates": {code: str(rate) for code, rate in result["rates"].items()},
        "published_date": result["published_date"].isoformat(),
        "is_fallback": result.get("is_fallback", False),
    })


@csrf_exempt
@require_POST
def internal_tcmb_refresh(request):
    expected = settings.TCMB_REFRESH_TOKEN
    provided = request.headers.get("Authorization", "")
    if not expected or not secrets.compare_digest(provided, f"Bearer {expected}"):
        return HttpResponse(status=404)
    try:
        result = get_tcmb_rates(force_refresh=True)
    except TCMBRateUnavailable as error:
        return JsonResponse({"error": str(error)}, status=503)
    return JsonResponse({
        "rates": {code: str(rate) for code, rate in result["rates"].items()},
        "published_date": result["published_date"].isoformat(),
        "is_fallback": result.get("is_fallback", False),
    })


@login_required
def room_housekeeping_status(request, room_id):
    # This endpoint changes room state only through POST. If a stale link,
    # browser refresh, or external navigation opens it with GET, return to
    # the room dashboard instead of showing an HTTP 405 error.
    if request.method != "POST":
        return redirect("rooms")
    room = get_object_or_404(Room, pk=room_id)
    status = request.POST.get("status", "")
    if status not in Room.HousekeepingStatus.values:
        messages.error(request, _("Geçersiz oda durumu; değişiklik yapılmadı."))
        return redirect("rooms")
    room.housekeeping_status = status
    room.housekeeping_updated_at = timezone.now()
    room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
    messages.success(request, _("Oda %(number)s %(status)s olarak güncellendi.") % {
        "number": room.number, "status": room.get_housekeeping_status_display(),
    })
    return redirect("rooms")


@login_required
@require_GET
def room_dashboard_sync(request):
    dashboard_response = rooms_dashboard(request)
    response = JsonResponse({
        "html": dashboard_response.content.decode(dashboard_response.charset),
    })
    response["Cache-Control"] = "no-store"
    return response


@login_required
@require_GET
def housekeeping_statuses(request):
    response = JsonResponse({
        "rooms": [
            {"id": room.pk, "status": room.housekeeping_status, "label": room.get_housekeeping_status_display()}
            for room in Room.objects.all()
        ],
    })
    response["Cache-Control"] = "no-store"
    return response


@login_required
def housekeeping(request):
    if request.method == "POST":
        action = request.POST.get("action", "")
        selected_ids = request.POST.getlist("room")
        status_actions = {
            "clean": Room.HousekeepingStatus.CLEAN,
            "dirty": Room.HousekeepingStatus.DIRTY,
            "dnd": Room.HousekeepingStatus.DND,
        }
        if action == "all_clean":
            updated = Room.objects.filter(
                housekeeping_status__in=[
                    Room.HousekeepingStatus.DIRTY,
                    Room.HousekeepingStatus.CLEAN,
                ]
            ).update(
                housekeeping_status=Room.HousekeepingStatus.CLEAN,
                housekeeping_updated_at=timezone.now(),
            )
            messages.success(
                request,
                _("%(count)s oda temiz olarak işaretlendi. DND odaları olduğu gibi bırakıldı.") % {"count": updated},
            )
            return redirect("housekeeping")

        if action not in status_actions:
            messages.error(request, _("Geçersiz oda durumu işlemi."))
            return redirect("housekeeping")
        if not selected_ids:
            messages.error(request, _("İşlem yapmak için en az bir oda seçin."))
            return redirect("housekeeping")
        if (
            len(selected_ids) > 100 or len(set(selected_ids)) != len(selected_ids)
            or any(not value.isascii() or not value.isdigit() or len(value) > 18 for value in selected_ids)
        ):
            messages.error(request, _("Geçerli oda seçimi yapın."))
            return redirect("housekeeping")

        rooms = list(
            Room.objects.filter(pk__in=selected_ids).prefetch_related("reservations")
        )
        if len(rooms) != len(selected_ids):
            messages.error(request, _("Seçilen odalardan biri bulunamadı; listeyi yenileyin."))
            return redirect("housekeeping")

        skipped_empty_rooms = 0
        if action == "dnd":
            business_date = current_business_day().date
            eligible_rooms = [
                room for room in rooms
                if room_reservation_for_today(room.reservations.all(), business_date)
            ]
            skipped_empty_rooms = len(rooms) - len(eligible_rooms)
            if not eligible_rooms:
                messages.error(request, _("Boş odalara DND uygulanamaz."))
                return redirect("housekeeping")
            rooms = eligible_rooms

        updated = Room.objects.filter(pk__in=[room.pk for room in rooms]).update(
            housekeeping_status=status_actions[action],
            housekeeping_updated_at=timezone.now(),
        )
        if skipped_empty_rooms:
            messages.warning(
                request,
                _("%(updated)s dolu oda DND olarak işaretlendi; %(skipped)s boş oda atlandı.") % {
                    "updated": updated, "skipped": skipped_empty_rooms,
                },
            )
        else:
            messages.success(request, _("%(count)s odanın durumu güncellendi.") % {"count": updated})
        return redirect("housekeeping")

    business_day = current_business_day()
    rooms = list(Room.objects.prefetch_related("reservations").all())
    room_rows = [
        {
            "room": room,
            "reservation": room_reservation_for_today(room.reservations.all(), business_day.date),
        }
        for room in rooms
    ]
    status_counts = {
        status: sum(room.housekeeping_status == status for room in rooms)
        for status, _label in Room.HousekeepingStatus.choices
    }
    return render(
        request,
        "hotel/housekeeping.html",
        {"room_rows": room_rows, "status_counts": status_counts},
    )



@login_required

@login_required
def housekeeping_manager_dashboard(request):
    """Department landing page for the housekeeping manager."""
    rooms = list(Room.objects.all())
    status_counts = {
        status: sum(room.housekeeping_status == status for room in rooms)
        for status, _label in Room.HousekeepingStatus.choices
    }
    open_work_orders = WorkOrder.objects.filter(completed=False).count()
    return render(request, "hotel/housekeeping_manager.html", {
        "room_total": len(rooms),
        "status_counts": status_counts,
        "open_work_orders": open_work_orders,
    })


def work_orders(request):
    selected_id = request.GET.get("id") or request.POST.get("work_order_id")
    selected = WorkOrder.objects.filter(pk=selected_id).select_related("room").first() if selected_id else None
    if selected is None and request.method == "GET" and request.GET.get("room"):
        room_orders = WorkOrder.objects.filter(
            room_id=request.GET.get("room"),
        ).select_related("room").order_by("-created_at", "-pk")
        selected = room_orders.filter(
            completed=False, service_status=WorkOrder.ServiceStatus.OOO,
        ).first() or room_orders.first()
    if request.method == "POST":
        room = get_object_or_404(Room, pk=request.POST.get("room"))
        start_date = parse_date(request.POST.get("start_date", ""))
        completed_requested = request.POST.get("completed") == "on"
        end_date = timezone.localdate() if completed_requested else parse_date(request.POST.get("end_date", ""))
        reported_at = parse_date(request.POST.get("reported_at", "")) or timezone.localdate()
        if not start_date or not end_date or end_date < start_date:
            messages.error(request, _("Başlama ve bitiş tarihlerini kontrol edin."))
            return redirect("work_orders")
        order = selected or WorkOrder(created_by=request.user)
        order.room = room
        order.service_status = request.POST.get("service_status", WorkOrder.ServiceStatus.OOO)
        order.work_type = request.POST.get("work_type", "")
        order.priority = request.POST.get("priority", WorkOrder.Priority.NORMAL)
        order.department = request.POST.get("department", "")
        order.document_number = request.POST.get("document_number", "").strip()
        order.description = request.POST.get("description", "").strip()
        order.reported_by = request.POST.get("reported_by", "").strip()
        order.reported_at = reported_at
        order.technician = request.POST.get("technician", "").strip()
        order.action_taken = request.POST.get("action_taken", "").strip()
        order.start_date = start_date
        was_completed = order.completed
        order.completed = completed_requested
        order.end_date = end_date
        if order.completed and not was_completed:
            order.completed_at = timezone.now()
        elif not order.completed:
            order.completed_at = None
        order.save()
        if order.completed and order.service_status == WorkOrder.ServiceStatus.OOO:
            order.room.housekeeping_status = Room.HousekeepingStatus.DIRTY
            order.room.housekeeping_updated_at = timezone.now()
            order.room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
        for uploaded in request.FILES.getlist("attachments"):
            WorkOrderAttachment.objects.create(work_order=order, file=uploaded, original_name=uploaded.name)
        messages.success(request, _("İş emri kaydedildi ve listeye eklendi."))
        return redirect("rooms" if order.completed else f"{reverse('work_orders')}?id={order.pk}")
    room_filter = request.GET.get("room")
    show_closed = request.GET.get("closed") == "1" or bool(room_filter)
    orders = WorkOrder.objects.select_related("room").prefetch_related("attachments")
    if room_filter:
        orders = orders.filter(room_id=room_filter)
    if not show_closed:
        orders = orders.filter(completed=False)
    rooms = Room.objects.all()
    selected_room = selected.room if selected else rooms.filter(pk=request.GET.get("room")).first()
    return render(request, "hotel/work_orders.html", {
        "orders": orders, "rooms": rooms, "selected": selected,
        "selected_room": selected_room, "show_closed": show_closed,
        "today": timezone.localdate(),
        "start_date_initial": (selected.start_date if selected and selected.start_date else timezone.localdate()).strftime("%Y-%m-%d"),
        "end_date_initial": (selected.end_date if selected and selected.end_date else timezone.localdate()).strftime("%Y-%m-%d"),
        "yesterday": timezone.localdate() - timedelta(days=1),
        "service_statuses": WorkOrder.ServiceStatus.choices,
        "work_types": WorkOrder.WorkType.choices,
        "priorities": WorkOrder.Priority.choices,
        "departments": WorkOrder.Department.choices,
    })


def _room_report_location(room):
    match = re.fullmatch(r"(\d+)([A-Za-z]?)", room.number.strip())
    if not match:
        return "", ""
    digits, block = match.groups()
    floor = digits[0] if len(digits) >= 2 else ""
    return block.upper(), floor


def ensure_daily_desk_folios(business_date):
    """Create the two independent desk folios once for each business date."""
    definitions = (
        (DeskFolio.Kind.CASH, "1-00", _("Peşin Folyo")),
        (DeskFolio.Kind.TELEPHONE, "2-00", _("Telefon Folyo")),
    )
    for kind, number, description in definitions:
        DeskFolio.objects.get_or_create(
            business_date=business_date,
            kind=kind,
            defaults={"number": number, "description": str(description)},
        )


@login_required
@require_POST
def desk_folio_create(request):
    business_day = current_business_day()
    opening_date = parse_date(request.POST.get("opening_date", "")) or business_day.date
    closing_date = parse_date(request.POST.get("closing_date", "")) or (business_day.date + timedelta(days=1))
    agency = request.POST.get("agency", "").strip()[:100]
    customer_id = request.POST.get("customer", "").strip()
    branch = request.POST.get("branch", "").strip()[:30]
    payment_type = request.POST.get("payment_type", "").strip()[:20]
    credit_type = request.POST.get("credit_type", "").strip()[:20]
    currency = request.POST.get("currency", "TRY").strip().upper()
    notes = request.POST.get("notes", "").strip()[:500]

    valid_sources = {value for value, _label in Reservation.Source.choices}
    valid_payments = {value for value, _label in Reservation.PaymentType.choices}
    valid_credits = {value for value, _label in Reservation.CreditType.choices}
    valid_currencies = {value for value, _label in CURRENCY_CHOICES}
    customer = None
    if customer_id:
        customer = get_object_or_404(Customer, pk=customer_id)
    if closing_date < opening_date:
        messages.error(request, _("Kapanış tarihi açılış tarihinden önce olamaz."))
        return redirect("active_folios")
    if branch and branch not in valid_sources:
        messages.error(request, _("Geçersiz şube/kaynak seçimi."))
        return redirect("active_folios")
    if payment_type and payment_type not in valid_payments:
        messages.error(request, _("Geçersiz ödeme tipi."))
        return redirect("active_folios")
    if credit_type and credit_type not in valid_credits:
        messages.error(request, _("Geçersiz kredi tipi."))
        return redirect("active_folios")
    if currency not in valid_currencies:
        messages.error(request, _("Geçersiz döviz seçimi."))
        return redirect("active_folios")

    with transaction.atomic():
        existing = DeskFolio.objects.filter(business_date=business_day.date)
        next_number = existing.count() + 1
        number = f"{next_number}-00"
        while DeskFolio.objects.filter(business_date=business_day.date, number=number).exists():
            next_number += 1
            number = f"{next_number}-00"
        folio = DeskFolio.objects.create(
            business_date=business_day.date, kind=DeskFolio.Kind.CUSTOM,
            number=number, description=(notes[:100] or "DESK FOLYO"),
            opening_date=opening_date, closing_date=closing_date,
            agency=agency, customer=customer, branch=branch,
            payment_type=payment_type, credit_type=credit_type,
            currency=currency, notes=notes,
        )
    messages.success(request, _("Desk folyo oluşturuldu."))
    return redirect("desk_folio_detail", folio_id=folio.pk)


@login_required
@require_http_methods(["GET", "POST"])
def desk_folio_detail(request, folio_id):
    with transaction.atomic():
        folio = get_object_or_404(DeskFolio.objects.select_for_update(), pk=folio_id)
        if request.method == "POST":
            description = request.POST.get("description", "").strip()
            account = request.POST.get("account", "").strip()
            direction = request.POST.get("direction", "debit")
            try:
                amount = Decimal(request.POST.get("amount", "").replace(",", "."))
            except (InvalidOperation, AttributeError):
                amount = Decimal("0")
            if direction not in DeskFolioMovement.Direction.values or not amount.is_finite() or amount <= 0 or amount >= Decimal("1000000000000"):
                messages.error(request, _("Geçerli ve sıfırdan büyük bir tutar girin."))
            elif len(description) > 500 or len(account) > 100:
                messages.error(request, _("Açıklama veya hesap alanı çok uzun."))
            else:
                DeskFolioMovement.objects.create(
                    folio=folio, direction=direction, account=account,
                    description=description, amount=amount, created_by=request.user,
                )
                messages.success(request, _("Folyo hareketi kaydedildi."))
            return redirect("desk_folio_detail", folio_id=folio.pk)
    movements = list(folio.movements.select_related("created_by").all())
    debit_total = sum((m.amount for m in movements if m.direction == DeskFolioMovement.Direction.DEBIT), Decimal("0"))
    credit_total = sum((m.amount for m in movements if m.direction == DeskFolioMovement.Direction.CREDIT), Decimal("0"))
    return render(request, "hotel/desk_folio_detail.html", {
        "folio": folio, "movements": movements,
        "debit_total": debit_total, "credit_total": credit_total,
        "balance": debit_total - credit_total,
        "currency_choices": CURRENCY_CHOICES,
    })


@login_required
@require_http_methods(["GET", "POST"])
def desk_folio_edit(request, folio_id):
    folio = get_object_or_404(DeskFolio, pk=folio_id)
    if request.method == "POST":
        closing_date = parse_date(request.POST.get("closing_date", ""))
        agency = request.POST.get("agency", "").strip()[:100]
        branch = request.POST.get("branch", "").strip()[:30]
        payment_type = request.POST.get("payment_type", "").strip()[:20]
        credit_type = request.POST.get("credit_type", "").strip()[:20]
        currency = request.POST.get("currency", "").strip().upper()
        notes = request.POST.get("notes", "").strip()[:500]
        valid_sources = {value for value, _label in Reservation.Source.choices}
        valid_payments = {value for value, _label in Reservation.PaymentType.choices}
        valid_credits = {value for value, _label in Reservation.CreditType.choices}
        valid_currencies = {value for value, _label in CURRENCY_CHOICES}
        if not closing_date or closing_date < folio.opening_date:
            messages.error(request, _("Kapanış tarihi açılış tarihinden önce olamaz."))
        elif branch and branch not in valid_sources:
            messages.error(request, _("Geçersiz şube/kaynak seçimi."))
        elif payment_type and payment_type not in valid_payments:
            messages.error(request, _("Geçersiz ödeme tipi."))
        elif credit_type and credit_type not in valid_credits:
            messages.error(request, _("Geçersiz kredi tipi."))
        elif currency not in valid_currencies:
            messages.error(request, _("Geçersiz döviz seçimi."))
        else:
            folio.closing_date = closing_date
            folio.agency = agency
            folio.branch = branch
            folio.payment_type = payment_type
            folio.credit_type = credit_type
            folio.currency = currency
            folio.notes = notes
            folio.description = (notes[:100] or folio.description)
            folio.save(update_fields=[
                "closing_date", "agency", "branch", "payment_type",
                "credit_type", "currency", "notes", "description",
            ])
            messages.success(request, _("Desk folyo bilgileri güncellendi."))
        return redirect("desk_folio_detail", folio_id=folio.pk)
    return redirect("desk_folio_detail", folio_id=folio.pk)


def active_folios(request):
    """Show active folios; log the full traceback if this view fails."""
    try:
        """Show the current business day's desk folios and active reservation folios."""
        business_day = current_business_day()
        reservations = Reservation.objects.filter(
            check_out__gte=business_day.date,
            status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN],
        ).select_related("room").prefetch_related(
            "room_plans__room", "additional_room_assignments__room",
        ).order_by("reservation_id", "pk")
        rows = []
        from .folio_services import master_folio_balance
        from .models import ReservationFolio
        for reservation in reservations:
            assigned_rooms = list(reservation.assigned_rooms)
            plans = list(
                reservation.room_plans.filter(room_id__isnull=False).select_related("room").order_by("position")
            )
            description = f"{reservation.guest_first_name} {reservation.guest_last_name}".strip()
            if plans:
                for plan in plans:
                    room_folio, room_folio_created = reservation.folios.get_or_create(
                        kind=ReservationFolio.Kind.ROOM,
                        room_plan=plan,
                        defaults={"agency": reservation.agency},
                    )
                    rows.append({
                        "reservation": reservation,
                        "folio_number": room_folio.folio_number,
                        "folio_type": "ODA",
                        "description": description,
                        "room_names": plan.room.number,
                        "check_in": plan.effective_check_in,
                        "check_out": plan.effective_check_out,
                        "room_count": 1,
                        "balance": room_plan_balance(plan),
                        "url": f"{reverse('room_folio', args=[reservation.pk])}?room_plan={plan.pk}",
                    })
            else:
                rows.append({
                    "reservation": reservation,
                    "folio_number": f"{reservation.reservation_id}-01",
                    "folio_type": "ODA",
                    "description": description,
                    "room_names": ", ".join(room.number for room in assigned_rooms),
                    "check_in": reservation.check_in,
                    "check_out": reservation.check_out,
                    "room_count": len(assigned_rooms) or reservation.room_count,
                    "balance": reservation_balance(reservation),
                    "url": reverse("room_folio", args=[reservation.pk]),
                })
    
            # MASTER must be listed only when it already exists.
            # Do not create one merely because a reservation has multiple rooms.
            master = reservation.folios.filter(
                kind=ReservationFolio.Kind.MASTER,
            ).first()
            if master:
                rows.append({
                    "reservation": reservation,
                    "folio_number": master.folio_number,
                    "folio_type": "MASTER",
                    "description": description,
                    "room_names": ", ".join(room.number for room in assigned_rooms),
                    "check_in": reservation.check_in,
                    "check_out": reservation.check_out,
                    "room_count": len(assigned_rooms) or reservation.room_count,
                    "balance": master_folio_balance(master),
                    "url": f"{reverse('room_folio', args=[reservation.pk])}?folio=master",
                })
        desk_folios = list(
            DeskFolio.objects.filter(business_date=business_day.date).order_by("kind")
        )
        for desk_folio in desk_folios:
            movements = list(desk_folio.movements.all())
            debit = sum((item.amount for item in movements if item.direction == DeskFolioMovement.Direction.DEBIT), Decimal("0"))
            credit = sum((item.amount for item in movements if item.direction == DeskFolioMovement.Direction.CREDIT), Decimal("0"))
            desk_folio.balance = debit - credit
            desk_folio.posting_total = debit
            desk_folio.payment_total = credit
            desk_folio.url = reverse("desk_folio_detail", args=[desk_folio.pk])
        return render(request, "hotel/active_folios.html", {
            "business_day": business_day,
            "desk_folios": desk_folios,
            "folio_rows": rows,
            "customers": Customer.objects.order_by("last_name", "first_name"),
            "agencies": sorted({name.strip() for name in list(Reservation.objects.exclude(agency="").values_list("agency", flat=True)) + list(DeskFolio.objects.exclude(agency="").values_list("agency", flat=True)) if name and name.strip()}, key=str.casefold),
            "currency_choices": CURRENCY_CHOICES,
            "source_choices": Reservation.Source.choices,
        })
    
    except Exception:
        logger.exception("ACTIVE_FOLIOS_FAILURE path=%s", request.path)
        raise

@login_required
@require_GET
def reports(request):
    business_date = current_business_day().date
    rooms = list(
        Room.objects.prefetch_related(
            "reservations__guests",
            "additional_reservations__reservation__guests",
        )
    )
    room_types = sorted({room.room_type for room in rooms})
    locations = {room.pk: _room_report_location(room) for room in rooms}
    blocks = sorted({block for block, _floor in locations.values() if block})
    floors = sorted(
        {floor for _block, floor in locations.values() if floor},
        key=lambda value: int(value),
    )
    report_name = request.GET.get("report", "")
    if request.GET.get("catalog") == "maliye-listesi":
        report_name = "finance_list"
    elif request.GET.get("catalog") == "gelecekler-listesi-raporu":
        report_name = "arrivals_list"
    elif request.GET.get("catalog") == "gidecekler-listesi-raporu":
        report_name = "departures_list"
    elif request.GET.get("catalog") == "adr-raporu":
        report_name = "adr"
    elif request.GET.get("catalog") == "gunluk-checkin-raporu":
        report_name = "daily_checkin"
    elif request.GET.get("catalog") == "gunluk-checkout-raporu":
        report_name = "daily_checkout"
    elif request.GET.get("catalog") == "oda-fiyat-listesi":
        report_name = "room_price_list"
    elif request.GET.get("catalog") == "kasa-raporu":
        report_name = "cash_report"
    ran_report = request.GET.get("run") == "1"
    form = HousekeepingReportForm(
        request.GET if report_name == "housekeeping" and ran_report else None,
        initial={"date": business_date},
        room_types=room_types,
        blocks=blocks,
        floors=floors,
    )
    report_rows = []
    filtered = []
    choices = {}
    selected = {}
    parking = ""
    hide_prices = request.GET.get("hide_prices") == "1"
    report_date = business_date
    finance_rows = []
    arrivals_rows = []
    arrivals_date = parse_date(request.GET.get("date", "")) or business_date
    arrivals_end_date = arrivals_date + timedelta(days=1)
    arrivals_companies = [value for value in request.GET.getlist("company") if value]
    arrivals_groups = [value for value in request.GET.getlist("group") if value]
    arrivals_company_choices = sorted({value.strip() for value in Reservation.objects.exclude(agency="").values_list("agency", flat=True) if value and value.strip()}, key=str.casefold)
    arrivals_group_choices = list(Reservation.ReservationGroup.choices)
    departures_rows = []
    departures_date = parse_date(request.GET.get("date", "")) or business_date
    departures_companies = [value for value in request.GET.getlist("company") if value]
    departures_groups = [value for value in request.GET.getlist("group") if value]
    departures_company_choices = arrivals_company_choices
    departures_group_choices = arrivals_group_choices
    if report_name == "arrivals_list" and ran_report:
        arrivals_queryset = Reservation.objects.filter(
            check_in__range=(arrivals_date, arrivals_end_date),
        ).exclude(status=Reservation.Status.CANCELLED).select_related("room").prefetch_related(
            "guests", "room_plans__room", "additional_room_assignments__room",
            "room_plans__guest_drafts",
        ).order_by("check_in", "reservation_id", "pk")
        for reservation in arrivals_queryset:
            if arrivals_companies and reservation.agency not in arrivals_companies:
                continue
            if arrivals_groups and str(reservation.reservation_group) not in arrivals_groups:
                continue
            guest_names = [
                " ".join(part for part in (guest.first_name, guest.last_name) if part).strip()
                for guest in reservation.guests.all()
            ]
            guest_names = [name for name in guest_names if name]
            if not guest_names:
                guest_names = [reservation.guest_name] if reservation.guest_name else []
            room_numbers = [
                str(plan.room.number) for plan in reservation.room_plans.all() if plan.room_id
            ]
            if not room_numbers:
                room_numbers = ([str(reservation.room.number)] if reservation.room_id else [])
                room_numbers += [str(item.room.number) for item in reservation.additional_room_assignments.all() if item.room_id]
            arrivals_rows.append({
                "reservation_no": reservation.reservation_id,
                "room_no": ", ".join(dict.fromkeys(room_numbers)) or "—",
                "guest": ", ".join(guest_names) or "—",
                "agency": reservation.agency or reservation.get_source_display(),
                "check_in": reservation.check_in,
                "check_out": reservation.check_out,
                "description": reservation.reservation_description or "",
            })

    room_price_rows = []
    room_price_date = parse_date(request.GET.get("date", "")) or business_date
    room_price_company = request.GET.get("company", "")
    room_price_vat_excluded = request.GET.get("vat_excluded", "1") == "1"
    room_price_company_choices = arrivals_company_choices
    if report_name == "room_price_list" and ran_report:
        price_reservations = Reservation.objects.exclude(
            status=Reservation.Status.CANCELLED,
        ).filter(check_in__lte=room_price_date, check_out__gt=room_price_date).select_related(
            "room",
        ).prefetch_related(
            "room_plans__room", "room_plans__folios",
            "room_type_plans", "nightly_rates",
            "additional_room_assignments__room", "folios",
        ).order_by("room__number", "reservation_id")
        for reservation in price_reservations:
            if room_price_company and reservation.agency != room_price_company:
                continue
            plans = list(reservation.room_plans.all())
            if plans:
                room_entries = [
                    (plan.room, plan, plan.room_type_plan, plan.folios.filter(kind=ReservationFolio.Kind.ROOM).first())
                    for plan in plans if plan.room_id
                ]
            else:
                room_entries = []
                assigned_rooms = ([reservation.room] if reservation.room_id else [])
                assigned_rooms += [item.room for item in reservation.additional_room_assignments.all() if item.room_id]
                for room in assigned_rooms:
                    room_entries.append((room, None, None, None))
            for room, plan, type_plan, folio in room_entries:
                nightly = reservation.nightly_rates.filter(
                    service_date=room_price_date,
                    room_type_plan=type_plan,
                ).first() if type_plan else reservation.nightly_rates.filter(
                    service_date=room_price_date, room_type_plan__isnull=True,
                ).first()
                amount = nightly.amount if nightly else (type_plan.price if type_plan else reservation.price)
                currency = (nightly.currency if nightly and nightly.currency else (type_plan.currency if type_plan else reservation.currency))
                exchange_rate = reservation.exchange_rate or Decimal("0")
                room_price_rows.append({
                    "room_no": room.number,
                    "folio": folio.folio_number if folio else "",
                    "adults": plan.planned_guest_count if plan and plan.planned_guest_count is not None else reservation.guest_count,
                    "children": reservation.children_count,
                    "babies": 0,
                    "company": reservation.agency or reservation.get_source_display() or "",
                    "guest": reservation.guest_name or "—",
                    "board": plan.effective_board if plan else reservation.board,
                    "check_in": plan.effective_check_in if plan else reservation.check_in,
                    "check_out": plan.effective_check_out if plan else reservation.check_out,
                    "currency": currency,
                    "rate": amount,
                    "exchange_rate": exchange_rate,
                    "total": (amount * exchange_rate).quantize(Decimal("0.01")) if exchange_rate else amount,
                    "reservation_no": reservation.reservation_id,
                })
        room_price_rows.sort(key=lambda row: (str(row["room_no"]).zfill(12), str(row["reservation_no"])))
        if request.GET.get("export") == "csv":
            output = StringIO()
            writer = csv.writer(output, delimiter=";")
            writer.writerow(["Oda No", "Folyo", "K", "Ç", "B", "Firma", "Müşteri", "P.an", "Check-in", "Checkout", "Döviz", "D. Tutar", "Kur", "Tutar"])
            for row in room_price_rows:
                writer.writerow([row["room_no"], row["folio"], row["adults"], row["children"], row["babies"], row["company"], row["guest"], row["board"], row["check_in"].strftime("%d.%m.%Y"), row["check_out"].strftime("%d.%m.%Y"), row["currency"], row["rate"], row["exchange_rate"], row["total"]])
            response = HttpResponse("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="otelsys-oda-fiyat-listesi.csv"'
            return response

    daily_checkin_rows = []
    daily_checkin_start = parse_date(request.GET.get("start_date", "")) or business_date
    daily_checkin_end = parse_date(request.GET.get("end_date", "")) or daily_checkin_start
    daily_checkin_companies = [value for value in request.GET.getlist("company") if value]
    daily_checkin_usernames = [value for value in request.GET.getlist("username") if value]
    daily_checkin_company_choices = arrivals_company_choices
    daily_checkin_user_choices = list(get_user_model().objects.filter(is_active=True).order_by("username").values_list("username", flat=True))

    if report_name == "daily_checkin" and ran_report and daily_checkin_end >= daily_checkin_start:
        # Audit events provide the exact operation time and operator where available.
        checkin_logs = ReservationActivityLog.objects.filter(
            created_at__date__range=(daily_checkin_start, daily_checkin_end),
            activity_code__iexact="ODA CHECKIN",
        ).select_related("reservation", "room", "user").prefetch_related(
            "reservation__guests", "reservation__room_plans__room",
        ).order_by("created_at", "pk")
        logged_keys = set()

        def append_daily_checkin_row(reservation, plan=None, room=None, log=None):
            room = room or (plan.room if plan and plan.room_id else reservation.room)
            key = (reservation.pk, plan.pk if plan else None, room.pk if room else None)
            if key in logged_keys:
                return
            logged_keys.add(key)
            guest_names = [
                " ".join(part for part in (guest.first_name, guest.last_name) if part).strip()
                for guest in reservation.guests.all()
            ]
            guest_name = ", ".join(name for name in guest_names if name) or reservation.guest_name or "—"
            amount = plan.room_type_plan.price if plan and plan.room_type_plan_id else reservation.price
            exchange_rate = reservation.exchange_rate or Decimal("0")
            checkin_day = (
                plan.checked_in_on if plan and plan.checked_in_on
                else reservation.checked_in_on if reservation.checked_in_on
                else log.created_at.date() if log else None
            )
            daily_checkin_rows.append({
                "reservation_no": reservation.reservation_id,
                "room_no": room.number if room else "—",
                "agency": reservation.agency or reservation.get_source_display() or "—",
                "group": reservation.get_reservation_group_display() or "—",
                "guest": guest_name,
                "currency": reservation.currency,
                "price": amount,
                "try_amount": (amount * exchange_rate).quantize(Decimal("0.01")) if exchange_rate else None,
                "people": plan.planned_guest_count if plan and plan.planned_guest_count is not None else reservation.guest_count,
                "time": timezone.localtime(log.created_at).strftime("%H:%M") if log else "—",
                "check_in": checkin_day,
                "payment": plan.effective_payment_type_display if plan else reservation.get_payment_type_display(),
                "check_out": plan.effective_check_out if plan else reservation.check_out,
                "username": (log.username if log else "") or "—",
            })

        for log in checkin_logs:
            reservation = log.reservation
            if not reservation:
                continue
            if daily_checkin_companies and reservation.agency not in daily_checkin_companies:
                continue
            if daily_checkin_usernames and log.username not in daily_checkin_usernames:
                continue
            plan = reservation.room_plans.filter(room_id=log.room_id).select_related(
                "room", "room_type_plan",
            ).first() if log.room_id else None
            append_daily_checkin_row(reservation, plan=plan, room=log.room, log=log)

        # Include persisted check-in dates as well. This covers older check-ins
        # and records whose audit event predates the activity-log implementation.
        checked_in_reservations = Reservation.objects.exclude(
            status=Reservation.Status.CANCELLED,
        ).filter(
            Q(checked_in_on__range=(daily_checkin_start, daily_checkin_end))
            | Q(room_plans__checked_in_on__range=(daily_checkin_start, daily_checkin_end))
        ).select_related("room").prefetch_related(
            "guests", "room_plans__room", "room_plans__room_type_plan",
        ).distinct().order_by("reservation_id", "pk")

        for reservation in checked_in_reservations:
            if daily_checkin_companies and reservation.agency not in daily_checkin_companies:
                continue
            plans = list(reservation.room_plans.all())
            dated_plans = [
                plan for plan in plans
                if plan.checked_in_on and daily_checkin_start <= plan.checked_in_on <= daily_checkin_end
            ]
            if dated_plans:
                for plan in dated_plans:
                    append_daily_checkin_row(reservation, plan=plan)
            elif reservation.checked_in_on and daily_checkin_start <= reservation.checked_in_on <= daily_checkin_end:
                # Legacy/group records can have the parent check-in date populated
                # while individual room-plan dates are blank. Include only room
                # plans that are actually checked in; never drop the whole booking.
                checked_in_plans = [
                    plan for plan in plans
                    if plan.effective_status == Reservation.Status.CHECKED_IN
                ]
                if checked_in_plans:
                    for plan in checked_in_plans:
                        append_daily_checkin_row(reservation, plan=plan)
                else:
                    append_daily_checkin_row(reservation)

        daily_checkin_rows.sort(key=lambda row: (str(row["room_no"]).zfill(12), str(row["reservation_no"])))
        if request.GET.get("export") == "csv":
            output = StringIO()
            writer = csv.writer(output, delimiter=";")
            writer.writerow(["Rez No", "Oda", "Acente", "Grup", "Misafir", "Döviz", "Fiyat", "TL", "Kişi", "Saat", "Check-in", "Ödeme", "Checkout", "Kullanıcı"])
            for row in daily_checkin_rows:
                writer.writerow([
                    row["reservation_no"], row["room_no"], row["agency"], row["group"],
                    row["guest"], row["currency"], row["price"], row["try_amount"] or "",
                    row["people"], row["time"], row["check_in"].strftime("%d.%m.%Y") if row["check_in"] else "",
                    row["payment"], row["check_out"].strftime("%d.%m.%Y") if row["check_out"] else "", row["username"],
                ])
            response = HttpResponse("\\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="otelsys-gunluk-checkin-raporu.csv"'
            return response
    if report_name == "departures_list" and ran_report:
        departure_reservations = Reservation.objects.exclude(
            status=Reservation.Status.CANCELLED,
        ).filter(
            Q(check_out=departures_date) | Q(room_plans__check_out=departures_date),
        ).select_related("room").prefetch_related(
            "guests", "folios", "room_plans__room", "room_plans__folios",
            "additional_room_assignments__room",
        ).distinct().order_by("room__number", "reservation_id", "pk")
        for reservation in departure_reservations:
            if departures_companies and reservation.agency not in departures_companies:
                continue
            if departures_groups and reservation.reservation_group not in departures_groups:
                continue
            plans = list(reservation.room_plans.all())
            if plans:
                for plan in plans:
                    if (
                        not plan.room_id
                        or plan.effective_check_out != departures_date
                        or plan.effective_status != Reservation.Status.CHECKED_IN
                    ):
                        continue
                    folio = plan.folios.filter(kind=ReservationFolio.Kind.ROOM).first()
                    departures_rows.append({
                        "reservation_no": reservation.reservation_id,
                        "room_no": plan.room.number,
                        "folio": folio.folio_number if folio else "",
                        "board": plan.effective_board or reservation.board or "",
                        "guest": reservation.guest_name or "—",
                        "group": reservation.get_reservation_group_display() or "—",
                        "agency": reservation.agency or reservation.get_source_display(),
                        "room_type": plan.room.room_type,
                        "check_in": plan.effective_check_in,
                        "check_out": plan.effective_check_out,
                        "time": reservation.check_out_time,
                        "balance": room_plan_balance(plan),
                        "people": plan.planned_guest_count if plan.planned_guest_count is not None else reservation.guest_count,
                    })
            else:
                if (
                    reservation.check_out != departures_date
                    or reservation.status != Reservation.Status.CHECKED_IN
                ):
                    continue
                assigned_rooms = ([reservation.room] if reservation.room_id else [])
                assigned_rooms += [
                    item.room for item in reservation.additional_room_assignments.all()
                    if item.room_id
                ]
                folio = reservation.folios.filter(
                    kind=ReservationFolio.Kind.ROOM, room_plan__isnull=True,
                ).first()
                for room in assigned_rooms:
                    departures_rows.append({
                        "reservation_no": reservation.reservation_id,
                        "room_no": room.number,
                        "folio": folio.folio_number if folio else "",
                        "board": reservation.board or "",
                        "guest": reservation.guest_name or "—",
                        "group": reservation.get_reservation_group_display() or "—",
                        "agency": reservation.agency or reservation.get_source_display(),
                        "room_type": room.room_type,
                        "check_in": reservation.check_in,
                        "check_out": reservation.check_out,
                        "time": reservation.check_out_time,
                        "balance": reservation_balance(reservation),
                        "people": reservation.guest_count,
                    })
        departures_rows.sort(key=lambda row: (str(row["room_no"]).zfill(12), str(row["reservation_no"])))


    daily_checkout_rows = []
    daily_checkout_payments = []
    daily_checkout_start = parse_date(request.GET.get("start_date", "")) or business_date
    daily_checkout_end = parse_date(request.GET.get("end_date", "")) or daily_checkout_start
    daily_checkout_companies = [value for value in request.GET.getlist("company") if value]
    daily_checkout_company_choices = arrivals_company_choices
    daily_checkout_zero_spend = request.GET.get("zero_spend") == "1"
    if report_name == "daily_checkout" and ran_report and daily_checkout_end >= daily_checkout_start:
        checkout_reservations = Reservation.objects.exclude(
            status=Reservation.Status.CANCELLED,
        ).filter(
            Q(checked_out_on__range=(daily_checkout_start, daily_checkout_end))
            | Q(room_plans__checked_out_on__range=(daily_checkout_start, daily_checkout_end))
        ).select_related("room").prefetch_related(
            "guests", "folios", "room_plans__room", "room_plans__folios",
            "room_plans__manual_postings", "additional_room_assignments__room",
            "manual_postings",
        ).distinct().order_by("room__number", "reservation_id", "pk")
        for reservation in checkout_reservations:
            if daily_checkout_companies and reservation.agency not in daily_checkout_companies:
                continue
            plans = list(reservation.room_plans.all())
            entries = []
            if plans:
                for plan in plans:
                    if plan.effective_status != Reservation.Status.CHECKED_OUT or not plan.checked_out_on or not (daily_checkout_start <= plan.checked_out_on <= daily_checkout_end) or not plan.room_id:
                        continue
                    entries.append((plan.room, plan, plan.folios.filter(kind=ReservationFolio.Kind.ROOM).first(), plan.checked_out_at or reservation.checked_out_at))
            elif reservation.status == Reservation.Status.CHECKED_OUT and reservation.checked_out_on and daily_checkout_start <= reservation.checked_out_on <= daily_checkout_end:
                assigned_rooms = ([reservation.room] if reservation.room_id else [])
                assigned_rooms += [item.room for item in reservation.additional_room_assignments.all() if item.room_id]
                folio = reservation.folios.filter(kind=ReservationFolio.Kind.ROOM, room_plan__isnull=True).first()
                entries.extend((room, None, folio, reservation.checked_out_at) for room in assigned_rooms)
            for room, plan, folio, checked_out_at in entries:
                checkout_at = timezone.localtime(checked_out_at) if checked_out_at else timezone.make_aware(datetime.combine(plan.checked_out_on if plan else reservation.checked_out_on, datetime.min.time()))
                postings = plan.manual_postings.all() if plan else reservation.manual_postings.filter(room_plan__isnull=True)
                spend = sum((posting.total_try for posting in postings), Decimal("0"))
                # Keep zero-spend completed check-outs in the report, matching
                # the legacy Daily Check-out report output.
                guest_names = [
                    " ".join(part for part in (guest.first_name, guest.last_name) if part).strip()
                    for guest in reservation.guests.all()
                ]
                daily_checkout_rows.append({
                    "checkout": checkout_at,
                    "room": room.number,
                    "checkin": plan.effective_check_in if plan else reservation.check_in,
                    "folio": folio.folio_number if folio else "",
                    "type": "ODA" if folio else "",
                    "reservation_no": reservation.reservation_id,
                    "group": reservation.get_reservation_group_display() or "",
                    "title": reservation.guest_name or "",
                    "room_type": room.room_type,
                    "spend": spend,
                    "customer": ", ".join(name for name in guest_names if name) or reservation.guest_name or "",
                    "people": plan.planned_guest_count if plan and plan.planned_guest_count is not None else reservation.guest_count,
                    "time": checkout_at.strftime("%H:%M"),
                    "reservation": reservation,
                    "room_plan": plan,
                })
        daily_checkout_rows.sort(key=lambda row: (str(row["room"]).zfill(12), row["checkout"]))
        for row in daily_checkout_rows:
            payments = RoomPayment.objects.filter(
                reservation=row["reservation"],
                room_plan=row["room_plan"],
                created_at__date__range=(daily_checkout_start, daily_checkout_end),
            ).select_related("created_by").order_by("created_at", "pk")
            for payment in payments:
                row_folio = row["folio"]
                daily_checkout_payments.append({
                    "folio": row_folio,
                    "folio_type": "ODA",
                    "invoice_no": payment.document_number or "",
                    "room": row["room"],
                    "group": row["group"],
                    "account": payment.get_method_display(),
                    "amount": payment.total_currency,
                    "checkout_date": row["checkout"].date(),
                    "currency": payment.currency,
                })
        if request.GET.get("export") == "csv":
            output = StringIO()
            writer = csv.writer(output, delimiter=";")
            writer.writerow(["Checkout", "Oda", "Checkin", "Folyo", "Tip", "Rez", "Grup", "Ünvan", "Ö.Tip", "Harcama", "Müşteri", "Kişi", "Saat"])
            for row in daily_checkout_rows:
                writer.writerow([
                    row["checkout"].strftime("%d.%m.%Y %H:%M"), row["room"],
                    row["checkin"].strftime("%d.%m.%Y") if row["checkin"] else "",
                    row["folio"], row["type"], row["reservation_no"], row["group"],
                    row["title"], row["room_type"], row["spend"], row["customer"],
                    row["people"], row["time"],
                ])
            writer.writerow([])
            writer.writerow(["Folyo", "Folyo Tip", "Fatura No", "Oda", "Grup", "Hesap", "Tutar", "Checkout Tarih", "Döviz"])
            for payment in daily_checkout_payments:
                writer.writerow([payment["folio"], payment["folio_type"], payment["invoice_no"], payment["room"], payment["group"], payment["account"], payment["amount"], payment["checkout_date"].strftime("%d.%m.%Y"), payment["currency"]])
            response = HttpResponse("\\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="otelsys-gunluk-checkout-raporu.csv"'
            return response

    finance_blocks = sorted({block for block, _floor in locations.values() if block})
    finance_selected_statuses = request.GET.getlist("price_status")
    finance_selected_blocks = request.GET.getlist("block")
    finance_totals = {
        "room_revenue": Decimal("0.00"), "free_revenue": Decimal("0.00"),
        "posted_revenue": Decimal("0.00"), "rooms": 0, "guests": 0,
        "children": 0, "babies": 0,
    }
    if report_name == "finance_list" and ran_report:
        report_date = parse_date(request.GET.get("date", "")) or business_date
        reservations = Reservation.objects.exclude(
            status=Reservation.Status.CANCELLED
        ).select_related("room").prefetch_related(
            "room_plans__room", "room_type_plans__nightly_rates",
            "nightly_rates", "folios",
        ).order_by("room__number", "reservation_id")
        for reservation in reservations:
            plans = list(reservation.room_plans.select_related("room").order_by("position"))
            assigned = []
            if plans:
                for plan in plans:
                    if not plan.room_id:
                        continue
                    if not (plan.effective_check_in <= report_date < plan.effective_check_out):
                        continue
                    if plan.effective_status in (Reservation.Status.CANCELLED, Reservation.Status.CHECKED_OUT):
                        continue
                    assigned.append((plan.room, plan))
            else:
                room_list = ([reservation.room] if reservation.room_id else [])
                room_list += [
                    item.room for item in reservation.additional_room_assignments.select_related("room").all()
                ]
                if reservation.check_in <= report_date < reservation.check_out:
                    assigned.extend((room, None) for room in room_list)
            if not assigned:
                continue
            for room, plan in assigned:
                block, _floor = locations.get(room.pk, ("", ""))
                if finance_selected_blocks and block not in finance_selected_blocks:
                    continue
                rate_qs = ReservationNightlyRate.objects.filter(
                    reservation=reservation, service_date=report_date,
                )
                if plan and plan.room_type_plan_id:
                    nightly_rate = rate_qs.filter(room_type_plan_id=plan.room_type_plan_id).first()
                else:
                    nightly_rate = rate_qs.filter(room_type_plan__isnull=True).first()
                if nightly_rate:
                    amount = nightly_rate.amount
                    is_free = nightly_rate.is_free
                else:
                    amount = reservation.price
                    is_free = bool(reservation.free_apply)
                description = reservation.reservation_description.casefold()
                status_key = (
                    "free" if is_free else
                    "internal" if "iç kullanım" in description else
                    "disaster" if any(word in description for word in ("afet", "afetzede")) else
                    "standard"
                )
                if finance_selected_statuses and status_key not in finance_selected_statuses:
                    continue
                folio = reservation.folios.filter(
                    kind=ReservationFolio.Kind.ROOM, room_plan=plan,
                ).first() if plan else reservation.folios.filter(kind=ReservationFolio.Kind.ROOM).first()
                finance_rows.append({
                    "room": room.number, "folio": folio.folio_number if folio else "",
                    "adults": reservation.guest_count, "children": reservation.children_count,
                    "babies": 0, "agency": reservation.agency or reservation.get_source_display(),
                    "board": reservation.board, "group": reservation.get_reservation_group_display(),
                    "guest": reservation.guest_name, "check_in": plan.effective_check_in if plan else reservation.check_in,
                    "check_out": plan.effective_check_out if plan else reservation.check_out,
                    "price": amount, "currency": nightly_rate.currency if nightly_rate and nightly_rate.currency else reservation.currency,
                })
                finance_totals["rooms"] += 1
                finance_totals["guests"] += reservation.guest_count
                finance_totals["children"] += reservation.children_count
                finance_totals["room_revenue"] += amount
                if is_free:
                    finance_totals["free_revenue"] += amount
                else:
                    finance_totals["posted_revenue"] += amount
        finance_rows.sort(key=lambda row: (row["room"].zfill(8), row["folio"]))
    adr_start = parse_date(request.GET.get("start_date", "")) or business_date.replace(day=1)
    adr_end = parse_date(request.GET.get("end_date", "")) or business_date
    adr_currency = (request.GET.get("currency") or "EUR").upper()
    adr_company = [value.strip() for value in request.GET.getlist("adr_company") if value.strip()]
    adr_sob = [value.strip() for value in request.GET.getlist("adr_sob") if value.strip()]
    adr_room_type = [value.strip() for value in request.GET.getlist("adr_room_type") if value.strip()]
    adr_block = [value.strip() for value in request.GET.getlist("adr_block") if value.strip()]
    adr_rows = []
    adr_totals_by_type = {}
    adr_room_rows = []
    adr_room_totals = {}
    adr_room_numbers = []
    adr_room_total_cells = []
    adr_room_types = sorted({room.room_type for room in rooms}, key=str.casefold)
    adr_companies = sorted({value.strip() for value in Reservation.objects.exclude(agency="").values_list("agency", flat=True) if value and value.strip()}, key=str.casefold)
    adr_sobs = [(value, label) for value, label in Reservation.Source.choices]
    adr_blocks = sorted({block for block, _floor in locations.values() if block})
    adr_type_order = [value for value in adr_room_types if not adr_room_type or value in adr_room_type]
    if report_name == "adr" and ran_report:
        if adr_end < adr_start:
            adr_start, adr_end = adr_end, adr_start
        if (adr_end - adr_start).days > 366:
            adr_end = adr_start + timedelta(days=366)

        # ADR is based on realized room revenue posted by Night Audit,
        # not the reservation's quoted/current nightly rate.
        posting_queryset = NightAuditPosting.objects.filter(
            audit__date__range=(adr_start, adr_end),
        ).select_related(
            "audit", "reservation__room", "room_plan__room", "room_type_plan",
        ).order_by("audit__date", "pk")

        day_buckets = {}
        room_block_by_number = {
            str(room.number): locations.get(room.pk, ("", ""))[0]
            for room in rooms
        }
        target_currency = "TL" if adr_currency in ("TRY", "TL") else adr_currency
        daily_target_rates = {}
        for posting in posting_queryset.iterator(chunk_size=500):
            reservation = posting.reservation
            if adr_company and reservation.agency not in adr_company:
                continue
            if adr_sob and reservation.source not in adr_sob:
                continue
            posting_currency = "TL" if posting.currency in ("TRY", "TL") else posting.currency
            # TL room revenue must also appear when the report is requested
            # in a foreign currency. Convert using the TCMB buying rate for
            # the actual night-audit date, not today's rate.
            realized_amount = posting.amount
            if posting_currency != target_currency:
                if posting_currency != "TL" or target_currency == "TL":
                    continue
                rate_key = (target_currency, posting.audit.date)
                if rate_key not in daily_target_rates:
                    # Report rendering must never make a synchronous archive
                    # request to TCMB: archive TLS/network stalls can exhaust
                    # web workers and turn the whole report into HTTP 500.
                    # Use the already cached/latest published TCMB rate.
                    try:
                        cached_rates = get_tcmb_rates()
                        daily_target_rates[rate_key] = cached_rates["rates"].get(target_currency)
                    except (TCMBRateUnavailable, KeyError, TypeError):
                        daily_target_rates[rate_key] = None
                target_rate = daily_target_rates[rate_key]
                if not target_rate:
                    logger.warning(
                        "ADR report skipped TL posting %s: no %s rate for %s",
                        posting.pk, target_currency, posting.audit.date,
                    )
                    continue
                realized_amount = (posting.total_try / target_rate).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            room_type = (
                posting.room_plan.room.room_type
                if posting.room_plan_id and posting.room_plan.room_id
                else (
                    posting.room_type_plan.room_type
                    if posting.room_type_plan_id
                    else (reservation.room.room_type if reservation.room_id else "")
                )
            )
            if not room_type or (adr_room_type and room_type not in adr_room_type):
                continue
            block = ""
            if posting.room_plan_id and posting.room_plan.room_id:
                block = locations.get(posting.room_plan.room_id, ("", ""))[0]
            elif posting.room_number:
                block = room_block_by_number.get(str(posting.room_number), "")
            if adr_block and block not in adr_block:
                continue

            day = posting.audit.date
            by_type = day_buckets.setdefault(day, {})
            bucket = by_type.setdefault(
                room_type, {"revenue": Decimal("0.00"), "count": 0}
            )
            room_count = max(1, int(posting.room_count or 1))
            bucket["revenue"] += realized_amount
            bucket["count"] += room_count

            # Keep the same realized Night Audit posting, but expose it at
            # physical-room level as well as the room-type summary above.
            room_number = (
                posting.room_plan.room.number
                if posting.room_plan_id and posting.room_plan.room_id
                else (posting.room_number or (reservation.room.number if reservation.room_id else ""))
            )
            room_key = (posting.audit.date, str(room_number))
            room_bucket = adr_room_totals.setdefault(
                room_key, {"date": posting.audit.date, "room_number": str(room_number),
                           "room_type": room_type, "revenue": Decimal("0.00"), "count": 0}
            )
            room_bucket["revenue"] += realized_amount
            room_bucket["count"] += room_count

        adr_room_rows = sorted(
            adr_room_totals.values(),
            key=lambda item: (item["date"], item["room_number"].casefold(), item["room_type"].casefold()),
        )
        for room_row in adr_room_rows:
            room_row["adr"] = (
                room_row["revenue"] / room_row["count"] if room_row["count"] else None
            )
        adr_room_numbers = sorted(
            {row["room_number"] for row in adr_room_rows if row["room_number"]},
            key=lambda value: (not value.isdigit(), int(value) if value.isdigit() else value.casefold()),
        )
        room_totals = {
            number: {"revenue": Decimal("0.00"), "count": 0}
            for number in adr_room_numbers
        }
        room_by_day = {}
        for item in adr_room_rows:
            cell = room_by_day.setdefault(
                (item["date"], item["room_number"]),
                {"revenue": Decimal("0.00"), "count": 0},
            )
            cell["revenue"] += item["revenue"]
            cell["count"] += item["count"]

        for offset in range((adr_end - adr_start).days + 1):
            day = adr_start + timedelta(days=offset)
            by_type = day_buckets.get(day, {})
            day_row = {"date": day, "types": {}, "cells": [], "room_cells": []}
            for room_number in adr_room_numbers:
                bucket = room_by_day.get(
                    (day, room_number), {"revenue": Decimal("0.00"), "count": 0}
                )
                cell = {
                    "revenue": bucket["revenue"], "count": bucket["count"],
                    "adr": bucket["revenue"] / bucket["count"] if bucket["count"] else None,
                }
                day_row["room_cells"].append(cell)
                room_totals[room_number]["revenue"] += bucket["revenue"]
                room_totals[room_number]["count"] += bucket["count"]
            for room_type in adr_type_order:
                bucket = by_type.get(
                    room_type, {"revenue": Decimal("0.00"), "count": 0}
                )
                cell = {
                    "revenue": bucket["revenue"],
                    "count": bucket["count"],
                    "adr": (bucket["revenue"] / bucket["count"]) if bucket["count"] else None,
                }
                day_row["types"][room_type] = cell
                day_row["cells"].append(cell)
                total = adr_totals_by_type.setdefault(
                    room_type, {"revenue": Decimal("0.00"), "count": 0}
                )
                total["revenue"] += bucket["revenue"]
                total["count"] += bucket["count"]
            adr_rows.append(day_row)

        adr_room_totals = room_totals
        for room_number, total in adr_room_totals.items():
            total["adr"] = total["revenue"] / total["count"] if total["count"] else None
            adr_room_total_cells.append(total)
        for room_type, total in adr_totals_by_type.items():
            total["adr"] = total["revenue"] / total["count"] if total["count"] else None
        if request.GET.get("export") == "csv":
            output = StringIO()
            writer = csv.writer(output)
            header = ["Tarih"]
            for room_type in adr_type_order:
                header.extend([f"{room_type} Oda Döviz", f"{room_type} ADR Döviz", f"{room_type} Adet"])
            writer.writerow(header)
            for row in adr_rows:
                values = [row["date"].isoformat()]
                for cell in row["cells"]:
                    values.extend([
                        cell["revenue"] if cell["count"] else "",
                        cell["adr"] if cell["count"] else "",
                        cell["count"] if cell["count"] else "",
                    ])
                writer.writerow(values)
            totals = ["Genel Toplam"]
            for room_type in adr_type_order:
                total = adr_totals_by_type[room_type]
                totals.extend([total["revenue"], total["adr"] or "", total["count"]])
            writer.writerow(totals)
            response = HttpResponse("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="adr-raporu.csv"'
            return response

    if report_name == "housekeeping" and ran_report:
        if form.is_valid():
            report_date = form.cleaned_data["date"]
            filters = form.cleaned_data
            filtered_rows = []
            for room in rooms:
                block, floor = locations[room.pk]
                if filters["room_type"] and room.room_type != filters["room_type"]:
                    continue
                if filters["block"] and block != filters["block"]:
                    continue
                if filters["floor"] and floor != filters["floor"]:
                    continue
                if filters["room_status"] and room.housekeeping_status != filters["room_status"]:
                    continue

                reservations = {
                    reservation.pk: reservation
                    for reservation in (
                        *room.reservations.all(),
                        *(assignment.reservation for assignment in room.additional_reservations.all()),
                    )
                }.values()
                reservations = list(reservations)
                in_house = [
                    reservation for reservation in reservations
                    if reservation.status == Reservation.Status.CHECKED_IN
                    and reservation.check_in <= report_date <= reservation.check_out
                ]
                arrivals = [
                    reservation for reservation in reservations
                    if reservation.status == Reservation.Status.RESERVED
                    and reservation.check_in == report_date
                ]
                departures = [
                    reservation for reservation in reservations
                    if reservation.check_out == report_date
                    and reservation.status in (
                        Reservation.Status.CHECKED_IN,
                        Reservation.Status.CHECKED_OUT,
                    )
                ]
                reservation = next(iter(in_house or arrivals or departures), None)
                occupied = bool(in_house)
                if filters["occupancy"] == "occupied" and not occupied:
                    continue
                if filters["occupancy"] == "vacant" and occupied:
                    continue
                if filters["checkout_status"] == "arrivals" and not arrivals:
                    continue
                if filters["checkout_status"] == "departures" and not departures:
                    continue
                if filters["checkout_status"] == "in_house" and not in_house:
                    continue
                if filters["reservation_status"] and (
                    reservation is None or reservation.status != filters["reservation_status"]
                ):
                    continue
                guests = list(reservation.guests.all()) if reservation else []
                age_7_12 = sum(7 <= ((report_date - guest.birth_date).days // 365) <= 12 for guest in guests)
                age_0_6 = sum(((report_date - guest.birth_date).days // 365) <= 6 for guest in guests)
                adults = max(0, len(guests) - age_7_12 - age_0_6) if guests else (reservation.guest_count if reservation else 0)
                filtered_rows.append({
                    "room": room, "block": block or "—", "floor": floor or "—",
                    "reservation": reservation, "occupied": occupied,
                    "guest_names": ", ".join(f"{guest.first_name} {guest.last_name}".strip() for guest in guests) or (reservation.guest_name if reservation else "—"),
                    "nationality": guests[0].nationality if guests else "—",
                    "adults": adults, "age_7_12": age_7_12, "age_0_6": age_0_6,
                    "check_in_time": reservation.check_in_time if reservation else None,
                    "group": reservation.get_reservation_group_display() if reservation and reservation.reservation_group else (reservation.source if reservation else ""),
                })
            report_rows = filtered_rows
            maintenance_rows = list(WorkOrder.objects.filter(
                start_date__lte=report_date, end_date__gte=report_date,
                completed=False, service_status=WorkOrder.ServiceStatus.OOO,
            ).select_related("room").order_by("room__number", "start_date"))
            room_count = len(report_rows)
            occupied_count = sum(row["occupied"] for row in report_rows)
            vacant_count = room_count - occupied_count
            people_count = sum(row["adults"] + row["age_7_12"] + row["age_0_6"] for row in report_rows)
            if request.GET.get("export") == "csv":
                output = StringIO()
                writer = csv.writer(output)
                writer.writerow([
                    _("Oda"), _("Oda Tipi"), _("Blok"), _("Kat"), _("Oda Durum"),
                    _("Dolu/Boş"), _("Rezervasyon No"), _("Misafir"), _("Kişi"),
                    _("Uyruk"), _("Check-in"), _("Checkout"), _("Acente"),
                ])
                for row in report_rows:
                    reservation = row["reservation"]
                    values = [
                        row["room"].number,
                        row["room"].room_type,
                        row["block"],
                        row["floor"],
                        row["room"].get_housekeeping_status_display(),
                        _("Dolu") if row["occupied"] else _("Boş"),
                        reservation.reservation_id if reservation else "—",
                        row["guest_names"],
                        reservation.guest_count if reservation else 0,
                        row["nationality"],
                        reservation.check_in.isoformat() if reservation else "—",
                        reservation.check_out.isoformat() if reservation else "—",
                        reservation.agency if reservation else "—",
                    ]
                    writer.writerow([
                        f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r"))
                        else value
                        for value in values
                    ])
                response = HttpResponse(
                    "\ufeff" + output.getvalue(),
                    content_type="text/csv; charset=utf-8",
                )
                response["Content-Disposition"] = 'attachment; filename="housekeeping-report.csv"'
                return response


    if report_name == "inside":
        reservations = Reservation.objects.exclude(
            status=Reservation.Status.CANCELLED
        ).select_related("room").prefetch_related(
            "additional_room_assignments__room"
        ).order_by("reservation_id")
        choices = {
            "companies": sorted({v for v in Reservation.objects.exclude(agency="").values_list("agency", flat=True) if v}),
            "sobs": list(Reservation.Source.choices),
            "countries": sorted({v for v in Reservation.objects.exclude(origin_country="").values_list("origin_country", flat=True) if v}),
            "boards": sorted({v for v in Reservation.objects.exclude(board="").values_list("board", flat=True) if v}),
            "price_statuses": list(Reservation.BookingStatus.choices),
            "groups": list(Reservation.ReservationGroup.choices),
        }
        selected = {key: request.GET.getlist(key) for key in choices}
        parking = request.GET.get("parking", "")
        for reservation in reservations:
            if selected["companies"] and reservation.agency not in selected["companies"]: continue
            if selected["sobs"] and reservation.source not in selected["sobs"]: continue
            if selected["countries"] and reservation.origin_country not in selected["countries"]: continue
            if selected["boards"] and reservation.board not in selected["boards"]: continue
            if selected["price_statuses"] and reservation.booking_status not in selected["price_statuses"]: continue
            if selected["groups"] and reservation.reservation_group not in selected["groups"]: continue
            if parking in ("yes", "no") and reservation.parking_used != (parking == "yes"): continue
            assigned = ([reservation.room] if reservation.room_id else [])
            assigned += [item.room for item in reservation.additional_room_assignments.all()]
            if not assigned: assigned = [None]
            for room in assigned:
                filtered.append({"reservation": reservation, "room_number": room.number if room else "—", "room_type": room.room_type if room else reservation.room_type})
        if request.GET.get("export") == "csv" and ran_report:
            output = StringIO()
            writer = csv.writer(output)
            include_price = not hide_prices
            headers = ["Rezervasyon No", "Misafir", "Oda", "Oda Tipi", "Şirket", "Şube", "Ülke", "Pansiyon", "Fiyat Statüsü", "Grup", "Otopark", "Check-in", "Checkout"]
            if include_price: headers += ["Fiyat", "Para Birimi"]
            writer.writerow(headers)
            for row in filtered:
                r = row["reservation"]
                values = [r.reservation_id, r.guest_name, row["room_number"], row["room_type"], r.agency, r.get_source_display(), r.origin_country, r.board, r.get_booking_status_display(), r.get_reservation_group_display(), "Evet" if r.parking_used else "Hayır", r.check_in.isoformat(), r.check_out.isoformat()]
                if include_price: values += [str(r.price), r.currency]
                writer.writerow(values)
            response = HttpResponse("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="iceridekiler-raporu.csv"'.replace(" ", "")
            return response


    cash_report_start_date = parse_date(request.GET.get("start_date", "")) or parse_date(request.GET.get("date", "")) or business_date
    cash_report_end_date = parse_date(request.GET.get("end_date", "")) or cash_report_start_date
    cash_report_monthly = request.GET.get("monthly") == "1"
    if cash_report_monthly:
        cash_report_start_date = cash_report_start_date.replace(day=1)
        next_month = (cash_report_start_date.replace(day=28) + timedelta(days=4)).replace(day=1)
        cash_report_end_date = next_month - timedelta(days=1)
    if cash_report_end_date < cash_report_start_date:
        cash_report_end_date = cash_report_start_date
    cash_report_date = cash_report_start_date
    cash_report_username = request.GET.get("username", "")
    cash_report_cari = request.GET.get("cari", "").strip()
    cash_report_collections_only = request.GET.get("collections_only") == "1"
    cash_report_users = get_user_model().objects.filter(is_active=True).order_by("username")
    cash_report_payments = RoomPayment.objects.filter(business_date__range=(cash_report_start_date, cash_report_end_date)).select_related(
        "reservation__room", "created_by",
    ).prefetch_related("reservation__additional_room_assignments__room").order_by("created_at", "pk")
    cash_report_vouchers = CashVoucher.objects.filter(business_date__range=(cash_report_start_date, cash_report_end_date)).select_related(
        "created_by",
    ).order_by("created_at", "pk")
    if report_name != "cash_report":
        cash_report_payments = RoomPayment.objects.none()
        cash_report_vouchers = CashVoucher.objects.none()
    if cash_report_username:
        cash_report_payments = cash_report_payments.filter(created_by__username=cash_report_username)
        cash_report_vouchers = cash_report_vouchers.filter(created_by__username=cash_report_username)
    if cash_report_cari:
        cash_report_payments = cash_report_payments.filter(reservation__agency__icontains=cash_report_cari)
        cash_report_vouchers = cash_report_vouchers.filter(Q(group_name__icontains=cash_report_cari) | Q(account_name__icontains=cash_report_cari))
    if cash_report_collections_only:
        cash_report_vouchers = cash_report_vouchers.filter(direction=CashVoucher.Direction.IN)
    cash_report_rows = []
    cash_report_card_rows = []
    cash_report_currency_totals = defaultdict(lambda: {"collection": Decimal("0"), "payment": Decimal("0"), "balance": Decimal("0")})
    cash_report_method_totals = {"cash": Decimal("0"), "card": Decimal("0"), "bank": Decimal("0")}
    cash_report_in = Decimal("0")
    cash_report_out = Decimal("0")
    cash_report_tl_total = Decimal("0")
    for payment in cash_report_payments:
        room_numbers = [str(room.number) for room in payment.reservation.assigned_rooms]
        cash_report_rows.append({
            "time": timezone.localtime(payment.created_at).strftime("%H:%M"), "date": payment.business_date,
            "type": payment.get_method_display(), "document": payment.document_number or "—",
            "description": payment.description or _("Oda ödemesi"), "currency": payment.currency,
            "amount": payment.total_currency, "try_amount": payment.total_try, "direction": "in",
            "user": payment.created_by.get_username(), "room": ", ".join(room_numbers) or "—",
            "reservation": payment.reservation.reservation_id,
        })
        if payment.method == RoomPayment.Method.CARD:
            cash_report_card_rows.append({
                "date": payment.business_date, "reservation": payment.reservation.reservation_id,
                "room": ", ".join(room_numbers) or "—", "guest": payment.reservation.guest_name or "—",
                "currency": payment.currency, "amount": payment.total_currency, "user": payment.created_by.get_username(),
            })
        bucket = cash_report_currency_totals[payment.currency]
        bucket["collection"] += payment.total_currency
        cash_report_in += payment.total_try
        cash_report_tl_total += payment.total_try
        method_key = {RoomPayment.Method.CASH: "cash", RoomPayment.Method.CARD: "card", RoomPayment.Method.BANK: "bank"}.get(payment.method)
        if method_key:
            cash_report_method_totals[method_key] += payment.total_try
    for voucher in cash_report_vouchers:
        direction_in = voucher.direction == CashVoucher.Direction.IN
        signed_amount = voucher.amount if direction_in else -voucher.amount
        signed_try = voucher.total_try if direction_in else -voucher.total_try
        cash_report_rows.append({
            "time": timezone.localtime(voucher.created_at).strftime("%H:%M"), "date": voucher.business_date,
            "type": voucher.get_direction_display(), "document": voucher.document_number or "—",
            "description": voucher.description or voucher.group_name or _("Kasa işlemi"),
            "currency": voucher.currency, "amount": voucher.amount, "try_amount": voucher.total_try,
            "direction": "in" if direction_in else "out", "user": voucher.created_by.get_username(),
            "room": "—", "reservation": "—",
        })
        bucket = cash_report_currency_totals[voucher.currency]
        if direction_in:
            bucket["collection"] += voucher.amount
            cash_report_in += voucher.total_try
        else:
            bucket["payment"] += voucher.amount
            cash_report_out += voucher.total_try
        bucket["balance"] += signed_amount
        cash_report_tl_total += signed_try
    cash_report_rows.sort(key=lambda row: (row["date"], row["time"]))
    for bucket in cash_report_currency_totals.values():
        bucket["balance"] = bucket["collection"] - bucket["payment"]
    if report_name == "cash_report" and ran_report and request.GET.get("export") == "csv":
        output = StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["Tarih", "Saat", "İşlem Tipi", "Belge No", "Açıklama", "Döviz", "Borç", "Alacak", "TL Tutar", "Kullanıcı", "Rezervasyon"])
        for row in cash_report_rows:
            writer.writerow([row["date"].strftime("%d.%m.%Y"), row["time"], row["type"], row["document"], row["description"], row["currency"], row["amount"] if row["direction"] == "out" else "", row["amount"] if row["direction"] == "in" else "", row["try_amount"], row["user"], row["reservation"]])
        response = HttpResponse("\ufeff" + output.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="kasa-gunluk-bakiye-raporu.csv"'
        return response

    return render(request, "hotel/reports.html", {
        "standalone_cash_report": request.GET.get("standalone") == "1",
        "report_name": report_name,
        "cash_report_date": cash_report_date,
        "cash_report_start_date": cash_report_start_date,
        "cash_report_end_date": cash_report_end_date,
        "cash_report_monthly": cash_report_monthly,
        "cash_report_cari": cash_report_cari,
        "cash_report_collections_only": cash_report_collections_only,
        "cash_report_method_totals": cash_report_method_totals,
        "cash_report_username": cash_report_username,
        "cash_report_users": cash_report_users,
        "cash_report_rows": cash_report_rows,
        "cash_report_card_rows": cash_report_card_rows,
        "cash_report_currency_totals": dict(cash_report_currency_totals),
        "cash_report_in": cash_report_in,
        "cash_report_out": cash_report_out,
        "cash_report_tl_total": cash_report_tl_total,
        "finance_rows": finance_rows,
        "room_price_rows": room_price_rows,
        "room_price_date": room_price_date,
        "room_price_company": room_price_company,
        "room_price_vat_excluded": room_price_vat_excluded,
        "room_price_company_choices": room_price_company_choices,
        "adr_rows": adr_rows,
        "adr_totals_by_type": adr_totals_by_type,
        "adr_room_rows": adr_room_rows,
        "adr_room_numbers": adr_room_numbers,
        "adr_room_total_cells": adr_room_total_cells,
        "adr_start": adr_start,
        "adr_end": adr_end,
        "adr_currency": adr_currency,
        "adr_company": adr_company,
        "adr_sob": adr_sob,
        "adr_room_type": adr_room_type,
        "adr_block": adr_block,
        "adr_room_types": adr_room_types,
        "adr_companies": adr_companies,
        "adr_sobs": adr_sobs,
        "adr_blocks": adr_blocks,
        "arrivals_rows": arrivals_rows,
        "arrivals_date": arrivals_date,
        "arrivals_end_date": arrivals_end_date,
        "arrivals_company_choices": arrivals_company_choices,
        "arrivals_group_choices": arrivals_group_choices,
        "arrivals_companies": arrivals_companies,
        "arrivals_groups": arrivals_groups,
        "departures_rows": departures_rows,
        "daily_checkin_rows": daily_checkin_rows,
        "daily_checkout_rows": daily_checkout_rows,
        "daily_checkout_payments": daily_checkout_payments,
        "daily_checkout_start": daily_checkout_start,
        "daily_checkout_end": daily_checkout_end,
        "daily_checkout_company_choices": daily_checkout_company_choices,
        "daily_checkout_companies": daily_checkout_companies,
        "daily_checkout_zero_spend": daily_checkout_zero_spend,
        "daily_checkin_start": daily_checkin_start,
        "daily_checkin_end": daily_checkin_end,
        "daily_checkin_companies": daily_checkin_companies,
        "daily_checkin_usernames": daily_checkin_usernames,
        "daily_checkin_company_choices": daily_checkin_company_choices,
        "daily_checkin_user_choices": daily_checkin_user_choices,
        "departures_date": departures_date,
        "departures_company_choices": departures_company_choices,
        "departures_group_choices": departures_group_choices,
        "departures_companies": departures_companies,
        "departures_groups": departures_groups,
        "finance_blocks": finance_blocks,
        "finance_selected_statuses": finance_selected_statuses,
        "finance_selected_blocks": finance_selected_blocks,
        "finance_totals": finance_totals,
        "inside_rows": filtered if report_name == "inside" and ran_report else [],
        "inside_filter_fields": [("companies", "Şirket", [(v, v) for v in choices.get("companies", [])]), ("sobs", "Sob", choices.get("sobs", [])), ("countries", "Ülke", [(v, v) for v in choices.get("countries", [])]), ("boards", "Pansiyon", [(v, v) for v in choices.get("boards", [])]), ("price_statuses", "Fiyat Statü", choices.get("price_statuses", [])), ("groups", "Grup Adı", choices.get("groups", []))],
        "inside_selected": selected,
        "inside_parking": parking,
        "hide_prices": hide_prices,
        "report_form": form,
        "report_rows": report_rows,
        "report_date": report_date,
        "ran_report": (ran_report if report_name in ("inside", "finance_list", "arrivals_list", "departures_list", "adr", "daily_checkin", "daily_checkout", "cash_report") else ran_report and form.is_valid()),
        "room_count": len(report_rows),
        "occupied_count": sum(row["occupied"] for row in report_rows),
        "vacant_count": sum(not row["occupied"] for row in report_rows),
        "people_count": sum(row.get("adults", 0) + row.get("age_7_12", 0) + row.get("age_0_6", 0) for row in report_rows),
        "maintenance_rows": maintenance_rows if report_name == "housekeeping" and ran_report and form.is_valid() else [],
        "report_generated_at": timezone.localtime(),
    })



@login_required
def cash_report(request):
    """Open the dedicated cash report without the general report catalogue."""
    params = request.GET.copy()
    params["catalog"] = "kasa-raporu"
    params["standalone"] = "1"
    request.GET = params
    return reports(request)

def _reservation_plan_daily_statistics(start, end):
    rooms = list(Room.objects.order_by("number"))
    capacity = len(rooms)
    reservations = list(
        Reservation.objects.filter(check_in__lte=end, check_out__gt=start)
        .exclude(status=Reservation.Status.CANCELLED)
        .select_related("room")
        .prefetch_related("room_plans", "additional_room_assignments__room")
    )
    locks = list(
        RoomDateLock.objects.filter(date__gte=start, date__lte=end)
        .select_related("room", "reservation")
    )
    locks_by_day = defaultdict(set)
    for lock in locks:
        if lock.reservation.status != Reservation.Status.CANCELLED:
            locks_by_day[lock.date].add(lock.room_id)

    rows = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        occupied_room_ids = set()
        arrivals = departures = people = guaranteed = optional = waitlist = quota = 0
        unassigned_guaranteed_demand = 0

        for reservation in reservations:
            plans = list(reservation.room_plans.all())
            additional = list(reservation.additional_room_assignments.all())
            assigned_ids = set()
            if reservation.room_id:
                assigned_ids.add(reservation.room_id)
            assigned_ids.update(item.room_id for item in additional)

            if plans:
                active_plans = [plan for plan in plans if _room_plan_occupies(plan, day)]
                for plan in plans:
                    if plan.effective_status == Reservation.Status.CANCELLED:
                        continue
                    if plan.effective_check_in == day:
                        arrivals += 1
                    if plan.effective_check_out == day:
                        departures += 1
                active_units = len(active_plans)
                plan_room_ids = {plan.room_id for plan in active_plans if plan.room_id}
                occupied_room_ids.update(plan_room_ids)
                # Additional room assignments are active for the parent stay unless a room plan
                # explicitly controls that room's dates.
                planned_room_ids = {plan.room_id for plan in plans if plan.room_id}
                occupied_room_ids.update(assigned_ids - planned_room_ids)
                planned_people = [
                    plan.planned_guest_count for plan in active_plans
                    if plan.planned_guest_count is not None
                ]
                if active_units:
                    people += sum(planned_people) if planned_people else reservation.guest_count
            else:
                active = reservation.check_in <= day < reservation.check_out
                active_units = max(1, reservation.room_count) if active else 0
                if reservation.check_in == day:
                    arrivals += max(1, reservation.room_count)
                if reservation.check_out == day:
                    departures += max(1, reservation.room_count)
                if active:
                    occupied_room_ids.update(assigned_ids)
                    people += reservation.guest_count

            status = reservation.booking_status
            if status == Reservation.BookingStatus.GUARANTEED:
                guaranteed += active_units
                unassigned_guaranteed_demand += max(0, active_units - len(assigned_ids))
            elif status == Reservation.BookingStatus.OPTIONAL:
                optional += active_units
            elif status == Reservation.BookingStatus.WAITLIST:
                waitlist += active_units
            if reservation.quota:
                quota += active_units

        occupied_room_ids.update(locks_by_day[day])
        occupied_count = min(capacity, len(occupied_room_ids) + unassigned_guaranteed_demand)
        free_count = max(0, capacity - occupied_count)
        rows.append({
            "date": day,
            "special_day": "",
            "capacity": capacity,
            "occupied": occupied_count,
            "free": free_count,
            "occupancy_percent": round(occupied_count * 100 / capacity, 2) if capacity else 0,
            "guaranteed": guaranteed,
            "optional": optional,
            "waitlist": waitlist,
            "quota": quota,
            "bkon": None,
            "kkon": None,
            "arrivals": arrivals,
            "departures": departures,
            "people": people,
            "early_booking_remaining": None,
            "ooo": None,
            "oos": None,
        })
    return rows

def reservation_plan(request):
    business_date = current_business_day().date
    has_dates = "start" in request.GET or "end" in request.GET
    form = ReservationPlanDateForm(
        request.GET if has_dates else None,
        initial={"start": business_date, "end": business_date + timedelta(days=31)},
    )
    dates = []
    selected_date = business_date
    if not has_dates or form.is_valid():
        start = form.cleaned_data["start"] if has_dates else business_date
        end = form.cleaned_data["end"] if has_dates else business_date + timedelta(days=31)
        selected_date = start
        dates = _reservation_plan_daily_statistics(start, end)

    def month_range(year, month):
        first = date(year, month, 1)
        last = date(year, month, calendar.monthrange(year, month)[1])
        return {"first": first.isoformat(), "last": last.isoformat(), "date": first}

    totals = {
        "capacity": sum(day["capacity"] for day in dates),
        "occupied": sum(day["occupied"] for day in dates),
        "free": sum(day["free"] for day in dates),
        "guaranteed": sum(day["guaranteed"] for day in dates),
        "optional": sum(day["optional"] for day in dates),
        "waitlist": sum(day["waitlist"] for day in dates),
        "quota": sum(day["quota"] for day in dates),
        "arrivals": sum(day["arrivals"] for day in dates),
        "departures": sum(day["departures"] for day in dates),
        "people": sum(day["people"] for day in dates),
    }
    totals["occupancy_percent"] = round(
        totals["occupied"] * 100 / totals["capacity"], 2
    ) if totals["capacity"] else 0

    return render(request, "hotel/reservation_plan.html", {
        "date_form": form,
        "dates": dates,
        "totals": totals,
        "empty_columns": range(17),
        "selected_date": selected_date,
        "years": [month_range(year, selected_date.month) for year in range(max(1, selected_date.year - 3), min(9999, selected_date.year + 4) + 1)],
        "months": [month_range(selected_date.year, month) for month in range(1, 13)],
        "agencies": [name for name in Reservation.objects.exclude(agency="").values_list("agency", flat=True).distinct().order_by("agency") if name.strip()],
        "room_types": Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type"),
    })


@login_required
@require_GET
@xframe_options_sameorigin
def reservation_day_list(request, day):
    try:
        selected_day = date.fromisoformat(day)
    except ValueError:
        raise Http404

    reservations = Reservation.objects.filter(
        Q(check_in=selected_day)
        | Q(check_out=selected_day)
        | Q(check_in__lt=selected_day, check_out__gt=selected_day)
    ).select_related(
        "room",
    ).prefetch_related(
        "additional_room_assignments__room",
    ).order_by("reservation_id")

    return render(request, "hotel/reservation_day_list.html", {
        "selected_day": selected_day,
        "reservations": reservations,
        "modal": request.GET.get("modal") == "1",
    })



@login_required
@require_GET
def guest_name_change_activity(request):
    """Read-only report of existing guest-name edits made in Folio Detail."""
    start_raw = request.GET.get("start", "").strip()
    end_raw = request.GET.get("end", "").strip()
    try:
        start_day = date.fromisoformat(start_raw) if start_raw else None
    except ValueError:
        start_day = None
    try:
        end_day = date.fromisoformat(end_raw) if end_raw else None
    except ValueError:
        end_day = None

    rows = ReservationActivityLog.objects.filter(
        activity_code="guest_name_changed",
    ).select_related("reservation", "room", "user")
    if start_day:
        rows = rows.filter(created_at__date__gte=start_day)
    if end_day:
        rows = rows.filter(created_at__date__lte=end_day)

    records = []
    for item in rows[:2000]:
        reservation = item.reservation
        records.append({
            "room": item.room_number,
            "old": item.old_value,
            "new": item.new_value,
            "date": timezone.localtime(item.created_at),
            "user": item.username,
            "reservation": item.reservation_number,
            "title": reservation.agency if reservation else "",
            "group": reservation.get_reservation_group_display() if reservation else "",
        })
    return render(request, "hotel/guest_name_change_activity.html", {
        "records": records, "start": start_raw, "end": end_raw,
    })


@login_required
def activity_log(request):
    """Vista Palace-inspired operational log report; read-only."""
    today = timezone.localdate()
    start_raw = request.GET.get("start", "")
    end_raw = request.GET.get("end", "")
    reservation_no = request.GET.get("reservation", "").strip()
    room_no = request.GET.get("room", "").strip()
    activity_code = request.GET.get("activity", "").strip()
    username = request.GET.get("user", "").strip()
    query = request.GET.get("q", "").strip()

    def parse_day(value):
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            return None

    start_day = parse_day(start_raw)
    end_day = parse_day(end_raw)
    selected_period = request.GET.get("period") or "today"
    if selected_period == "today":
        start_day = end_day = today
    elif selected_period == "yesterday":
        start_day = end_day = today - timedelta(days=1)
    elif selected_period == "tomorrow":
        start_day = end_day = today + timedelta(days=1)

    activity_qs = ReservationActivityLog.objects.select_related(
        "reservation", "room", "user",
    )
    if start_day:
        activity_qs = activity_qs.filter(created_at__date__gte=start_day)
    if end_day:
        activity_qs = activity_qs.filter(created_at__date__lte=end_day)
    if reservation_no:
        activity_qs = activity_qs.filter(reservation_number__icontains=reservation_no)
    if room_no:
        activity_qs = activity_qs.filter(room_number__icontains=room_no)
    if activity_code:
        activity_qs = activity_qs.filter(activity_code=activity_code)
    if username:
        activity_qs = activity_qs.filter(username__icontains=username)
    if query:
        activity_qs = activity_qs.filter(
            Q(description__icontains=query) | Q(old_value__icontains=query)
            | Q(new_value__icontains=query) | Q(reason__icontains=query)
            | Q(reservation_number__icontains=query) | Q(room_number__icontains=query)
        )
    activity_rows = list(activity_qs[:2000])

    # Split the shared immutable audit stream into reservation-level and
    # room-detail events for the three-section report.
    room_activity_codes = {
        "ODA CHECKIN", "folio_room_changed", "folio_checkout_changed",
        "folio_note_changed", "folio_movement_transfer_out",
        "folio_movement_transfer_in",
    }
    room_activity_rows = [
        item for item in activity_rows if item.activity_code in room_activity_codes
    ]
    reservation_activity_rows = [
        item for item in activity_rows if item.activity_code not in room_activity_codes
    ]

    posting_rows = []
    manual_qs = ManualPosting.objects.select_related(
        "reservation", "room_plan__room", "created_by",
    )
    payment_qs = RoomPayment.objects.select_related(
        "reservation", "room_plan__room", "created_by",
    )
    audit_qs = NightAuditPosting.objects.select_related(
        "reservation", "room_plan__room", "audit__completed_by",
    )
    if start_day:
        manual_qs = manual_qs.filter(created_at__date__gte=start_day)
        payment_qs = payment_qs.filter(created_at__date__gte=start_day)
        audit_qs = audit_qs.filter(audit__completed_at__date__gte=start_day)
    if end_day:
        manual_qs = manual_qs.filter(created_at__date__lte=end_day)
        payment_qs = payment_qs.filter(created_at__date__lte=end_day)
        audit_qs = audit_qs.filter(audit__completed_at__date__lte=end_day)
    if reservation_no:
        manual_qs = manual_qs.filter(reservation__reservation_id__icontains=reservation_no)
        payment_qs = payment_qs.filter(reservation__reservation_id__icontains=reservation_no)
        audit_qs = audit_qs.filter(reservation__reservation_id__icontains=reservation_no)
    if room_no:
        manual_qs = manual_qs.filter(Q(room_plan__room__number__icontains=room_no) | Q(reservation__room__number__icontains=room_no))
        payment_qs = payment_qs.filter(Q(room_plan__room__number__icontains=room_no) | Q(reservation__room__number__icontains=room_no))
        audit_qs = audit_qs.filter(Q(room_plan__room__number__icontains=room_no) | Q(room_number__icontains=room_no))
    for item in manual_qs[:2000]:
        posting_rows.append({
            "created_at": item.created_at, "reservation_number": item.reservation.reservation_id,
            "room_number": item.room_plan.room.number if item.room_plan_id and item.room_plan.room_id else item.reservation.room.number if item.reservation.room_id else "",
            "account": item.get_account_display(), "source": "MANUEL",
            "description": item.description or item.get_account_display(),
            "foreign_amount": item.total_currency, "currency": item.currency,
            "rate": item.exchange_rate, "amount": item.total_try,
            "username": item.created_by.get_username(),
        })
    for item in payment_qs[:2000]:
        posting_rows.append({
            "created_at": item.created_at, "reservation_number": item.reservation.reservation_id,
            "room_number": item.room_plan.room.number if item.room_plan_id and item.room_plan.room_id else item.reservation.room.number if item.reservation.room_id else "",
            "account": item.get_method_display(), "source": "MANUEL",
            "description": item.description or item.get_method_display(),
            "foreign_amount": item.total_currency, "currency": item.currency,
            "rate": item.exchange_rate, "amount": item.total_try,
            "username": item.created_by.get_username(),
        })
    for item in audit_qs[:2000]:
        posting_rows.append({
            "created_at": item.audit.completed_at, "reservation_number": item.reservation.reservation_id,
            "room_number": item.room_number, "account": _("Konaklama Bedeli / Accommodation"),
            "source": "AUDIT",
            "description": f"{item.room_number} · {item.amount} {item.currency}",
            "foreign_amount": item.amount, "currency": item.currency,
            "rate": item.exchange_rate, "amount": item.total_try,
            "username": item.audit.completed_by.get_username(),
        })
    posting_rows.sort(key=lambda row: row["created_at"], reverse=True)
    if username:
        posting_rows = [row for row in posting_rows if username.casefold() in row["username"].casefold()]
    if query:
        posting_rows = [row for row in posting_rows if query.casefold() in " ".join(str(row.get(k, "")) for k in ("account", "source", "description", "reservation_number", "room_number", "username")).casefold()]

    export = request.GET.get("export")
    if export in {"activity", "posting"}:
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="otelsys-{export}-log.csv"'
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        if export == "activity":
            writer.writerow(["Tarih", "Saat", "Rez No", "Oda", "Kod", "Açıklama", "Eski", "Yeni", "Kullanıcı", "Neden"])
            for item in activity_rows:
                stamp = timezone.localtime(item.created_at)
                writer.writerow([stamp.strftime("%d.%m.%Y"), stamp.strftime("%H:%M:%S"), item.reservation_number, item.room_number, item.activity_code, item.description, item.old_value, item.new_value, item.username, item.reason])
        else:
            writer.writerow(["Tarih", "Saat", "Rez No", "Oda", "Hesap", "Kaynak", "Açıklama", "D.Tutar", "Döviz", "Kur", "Tutar", "Kullanıcı"])
            for item in posting_rows:
                stamp = timezone.localtime(item["created_at"])
                writer.writerow([stamp.strftime("%d.%m.%Y"), stamp.strftime("%H:%M:%S"), item["reservation_number"], item["room_number"], item["account"], item["source"], item["description"], item["foreign_amount"], item["currency"], item["rate"], item["amount"], item["username"]])
        return response

    codes = ReservationActivityLog.objects.order_by().values_list("activity_code", flat=True).distinct()
    return render(request, "hotel/activity_log.html", {
        "reservation_activity_rows": reservation_activity_rows,
        "room_activity_rows": room_activity_rows,
        "posting_rows": posting_rows[:2000],
        "activity_codes": codes,
        "filters": {
            "start": start_raw, "end": end_raw, "reservation": reservation_no,
            "room": room_no, "activity": activity_code, "user": username,
            "q": query, "period": selected_period,
        },
        "reservation_activity_count": len(reservation_activity_rows),
        "activity_count": len(room_activity_rows),
        "posting_count": len(posting_rows),
    })


def reservation_list(request):
    reservations = Reservation.objects.select_related("room").prefetch_related(
        "guests", "payments", "additional_room_assignments__room",
    )
    guest_rows = []
    for reservation in reservations:
        saved_guests = list(reservation.guests.all())
        if saved_guests:
            guest_rows.extend(
                {"guest": guest, "reservation": reservation}
                for guest in saved_guests
            )
        else:
            # Before check-in, the lead guest is the only available person record.
            guest_rows.append({
                "guest": {
                    "first_name": reservation.guest_first_name,
                    "last_name": reservation.guest_last_name,
                },
                "reservation": reservation,
            })
    return render(request, "hotel/reservation_list.html", {"guest_rows": guest_rows})


@login_required
@require_GET
def reservation_room_search(request):
    check_in_value = request.GET.get("check_in", "")
    check_out_value = request.GET.get("check_out", "")
    try:
        check_in = date.fromisoformat(check_in_value)
        check_out = date.fromisoformat(check_out_value)
    except ValueError:
        return JsonResponse({"error": _("Geçerli giriş ve çıkış tarihleri seçin.")}, status=400)
    if check_out <= check_in:
        return JsonResponse({"error": _("Çıkış tarihi giriş tarihinden sonra olmalıdır.")}, status=400)

    all_rooms = request.GET.get("all") == "1"
    ignore_reservation_id = request.GET.get("reservation")
    if ignore_reservation_id:
        if not ignore_reservation_id.isascii() or not ignore_reservation_id.isdigit() or len(ignore_reservation_id) > 18:
            return JsonResponse({"error": _("Geçersiz rezervasyon.")}, status=400)
        reservation = get_object_or_404(Reservation, pk=ignore_reservation_id, status=Reservation.Status.RESERVED)
        ignore_reservation_id = reservation.pk
    room_type = request.GET.get("room_type", "ECO")
    known_types = set(Room.objects.values_list("room_type", flat=True).distinct())
    if not all_rooms and room_type not in known_types:
        return JsonResponse({"error": _("Geçerli bir oda tipi seçin.")}, status=400)

    # For a specific search, calculate availability from that requested type.
    # "All rooms" uses the lowest-ranked known type, whose availability result
    # includes every higher-ranked room category as well.
    search_type = (
        min(known_types, key=lambda value: ROOM_TYPE_RANKS.get(value.upper(), 0))
        if all_rooms else room_type
    )
    available_numbers = {
        number
        for option in availability_options(
            search_type, check_in, check_out, include_tariffs=False,
            ignore_reservation_id=ignore_reservation_id,
        )["options"]
        for number in option["room_numbers"]
    }
    rooms = Room.objects.filter(number__in=available_numbers)
    if not all_rooms:
        rooms = rooms.filter(room_type=room_type)

    results = []
    for room in rooms.order_by("number"):
        if room.number.startswith("100") and len(room.number) > 3 and room.number[3].isalpha():
            floor = _("A Katı")
        else:
            floor = _("%(number)s. Kat") % {"number": room.number[0]}
        if room.housekeeping_status == Room.HousekeepingStatus.DIRTY:
            dirty_days = (
                max(0, (timezone.localdate() - timezone.localtime(room.housekeeping_updated_at).date()).days)
                if room.housekeeping_updated_at else None
            )
        else:
            dirty_days = 0
        status = {
            Room.HousekeepingStatus.CLEAN: _("Temiz"),
            Room.HousekeepingStatus.DIRTY: _("Kirli"),
            Room.HousekeepingStatus.DND: "DND",
        }[room.housekeeping_status]
        results.append({
            "id": room.pk,
            "number": room.number,
            "room_type": room.room_type,
            "floor": floor,
            "dirty_days": dirty_days,
            "person_count": 0,
            "status": status,
        })
    return JsonResponse({"rooms": results})


@login_required
@xframe_options_sameorigin
def reservation_create(request):
    business_day = current_business_day()
    walk_in = "room" in request.GET
    modal = request.GET.get("modal") == "1"
    # Walk-in renders the extended reservation fields too (stay length, payment,
    # credit, checkout time, booking status, and reservation metadata).
    form_class = ReservationEntryForm
    post_data = request.POST.copy() if request.method == "POST" else None
    if walk_in and post_data is not None:
        count_fields = ("adult_count", "infant_count", "elderly_count", "children_count", "child2_count", "child3_count")
        counts = {}
        for field_name in count_fields:
            raw = post_data.get(field_name, "1" if field_name == "adult_count" else "0")
            try:
                value = int(raw)
            except (TypeError, ValueError):
                value = -1
            minimum = 1 if field_name == "adult_count" else 0
            if not minimum <= value <= 50:
                value = minimum
            counts[field_name] = value
        post_data["guest_count"] = str(sum(counts.values()))
        post_data["children_count"] = str(counts["children_count"] + counts["child2_count"] + counts["child3_count"])
    guest_drafts, guest_draft_error = _new_guest_drafts(post_data)
    room_type_rows = None
    room_type_error = None
    if post_data is not None and not walk_in:
        room_type_rows, room_type_error = _parse_room_type_plan_rows(post_data)
        if room_type_rows:
            _apply_room_type_plan_totals(post_data, room_type_rows)
    form = form_class(
        post_data,
        business_date=business_day.date,
    )
    if walk_in:
        form.fields["guest_first_name"].required = False
        form.fields["guest_last_name"].required = False
        form.fields["price"].required = False
    guest_form = GuestForm(post_data if walk_in and request.method == "POST" else None, prefix="guest", allow_partial=True) if walk_in else None
    if request.method == "GET" and not walk_in:
        customer_id = request.GET.get("customer", "")
        if customer_id:
            if not customer_id.isascii() or not customer_id.isdecimal() or len(customer_id) > 18:
                raise Http404
            selected_customer = get_object_or_404(Customer, pk=customer_id)
            form.initial.update({
                "guest_first_name": selected_customer.first_name,
                "guest_last_name": selected_customer.last_name,
                "phone": selected_customer.phone or "",
                "email": selected_customer.email or "",
                "credit_type": selected_customer.credit_type or Reservation.CreditType.STANDARD,
            })
    if request.method == "GET" and walk_in:
        room_id = request.GET["room"]
        room = Room.objects.filter(pk=room_id).first() if room_id.isascii() and room_id.isdigit() and len(room_id) <= 18 else None
        if room is None:
            messages.error(request, _("Seçilen oda bulunamadı."))
            return redirect("rooms")
        form.fields["room"].initial = room.pk
        form.fields["room_type"].initial = room.room_type
        form.fields["check_in"].initial = business_day.date
        form.fields["check_out"].initial = business_day.date + timedelta(days=1)
        # WALKIN is the editable default in the walk-in name/group field.
        # The saved guest_name is what the folio detail's "Grup" row displays;
        # do not populate the separate "Rezervasyon Grup" classification.
        form.fields["guest_first_name"].initial = "WALKIN"
        form.fields["guest_last_name"].initial = ""
    block_room = None
    if not walk_in:
        block_room_id = request.GET.get("block_room", "") if request.method == "GET" else request.POST.get("room", "")
        if block_room_id.isascii() and block_room_id.isdecimal() and len(block_room_id) <= 18:
            block_room = Room.objects.filter(pk=int(block_room_id)).first()
        if request.method == "GET" and block_room_id and not block_room:
            messages.error(request, _("Seçilen oda bulunamadı."))
        if request.method == "GET" and block_room:
            try:
                block_date = date.fromisoformat(request.GET.get("block_date", ""))
                stay_days_raw = request.GET.get("stay_days", "1")
                if not stay_days_raw.isascii() or not stay_days_raw.isdecimal() or len(stay_days_raw) > 3:
                    raise ValueError
                stay_days = int(stay_days_raw)
                if not 1 <= stay_days <= 365:
                    raise ValueError
                block_checkout = block_date + timedelta(days=stay_days)
            except (ValueError, OverflowError):
                messages.error(request, _("Geçerli oda tarihi ve konaklama gün sayısı seçin."))
            else:
                form.fields["room"].initial = block_room.pk
                form.fields["room_type"].initial = block_room.room_type
                form.fields["check_in"].initial = block_date
                form.fields["check_out"].initial = block_checkout
                form.fields["stay_days"].initial = stay_days
    if request.method == "POST":
        exchange_rate, exchange_rate_date, rate_error = None, None, None
        if form.is_valid():
            try:
                exchange_rate, exchange_rate_date = get_tcmb_rate(form.cleaned_data["currency"])
            except TCMBRateUnavailable as error:
                rate_error = str(error)
        room_id = request.POST.get("room")
        with transaction.atomic():
            business_day = lock_business_day()
            Room.objects.select_for_update().order_by("pk").first()
            if room_id and room_id.isdecimal() and Room.objects.filter(pk=room_id).exists():
                # Serialize reference allocation and same-room availability checks.
                Room.objects.select_for_update().get(pk=room_id)
            if walk_in:
                count_fields = ("adult_count", "infant_count", "elderly_count", "children_count", "child2_count", "child3_count")
                count_values = {}
                for field_name in count_fields:
                    try:
                        value = int(post_data.get(field_name, "1" if field_name == "adult_count" else "0"))
                    except (TypeError, ValueError):
                        value = -1
                    minimum = 1 if field_name == "adult_count" else 0
                    if not minimum <= value <= 50:
                        value = minimum
                    count_values[field_name] = value
                post_data["guest_count"] = str(sum(count_values.values()))
                post_data["children_count"] = str(count_values["children_count"] + count_values["child2_count"] + count_values["child3_count"])
            form = form_class(post_data, business_date=business_day.date)
            if walk_in:
                form.fields["guest_first_name"].required = False
                form.fields["guest_last_name"].required = False
                form.fields["price"].required = False
            guest_form = GuestForm(post_data, prefix="guest", allow_partial=True) if walk_in else None
            if room_type_error:
                form.add_error(None, room_type_error)
            if guest_draft_error and not walk_in:
                form.add_error(None, guest_draft_error)
            if form.is_valid() and exchange_rate is None:
                form.add_error("currency", rate_error or _("Rezervasyon değişti; lütfen tekrar deneyin."))
            walkin_duplicate_room = None
            walkin_room = None
            if walk_in and form.is_valid():
                walkin_room = Room.objects.select_for_update().filter(pk=room_id).first()
                if walkin_room is None:
                    form.add_error("room", _("Seçilen oda bulunamadı."))
                elif guest_form.has_changed() and guest_form.is_valid():
                    guest_candidate = guest_form.save(commit=False)
                    customer_candidate = Customer(**{
                        field: getattr(guest_candidate, field) for field in CUSTOMER_GUEST_FIELDS
                    })
                    walkin_duplicate_room = _find_active_room_for_customer(customer_candidate, walkin_room)
                    if walkin_duplicate_room:
                        form.add_error(
                            None,
                            _("İşlem yapılamadı. Bu rezervasyondaki müşteri aşağıdaki odada check-in durumundadır. %(room)s: %(guest)s")
                            % {
                                "room": walkin_duplicate_room.number,
                                "guest": f"{guest_candidate.first_name} {guest_candidate.last_name}".strip(),
                            },
                        )
            if walk_in and form.is_valid() and walkin_room is not None:
                if not room_available_for_stay(
                    walkin_room, form.cleaned_data["check_in"], form.cleaned_data["check_out"],
                ):
                    form.add_error("room", _("Seçilen oda bu tarihlerde müsait değil."))
            if form.is_valid() and (not walk_in or not guest_form.has_changed() or guest_form.is_valid()):
                if not walk_in and room_type_rows is None:
                    room_type_rows, room_type_error = _parse_room_type_plan_rows(
                        post_data, fallback=form.cleaned_data,
                    )
                    if room_type_error:
                        form.add_error(None, room_type_error)
                new_room_rows = []
                if not walk_in and form.is_valid():
                    new_room_rows, new_room_error = _parse_new_room_rows(
                        post_data, room_type_rows, 0, business_day.date,
                    )
                    if new_room_error:
                        form.add_error(None, new_room_error)
                if not walk_in and not form.is_valid():
                    pass
                else:
                    reservation = form.save(commit=False)
                    if walk_in:
                        reservation.booking_status = Reservation.BookingStatus.GUARANTEED
                        reservation.source = Reservation.Source.WALK_IN
                        reservation.status = Reservation.Status.CHECKED_IN
                        reservation.checked_in_on = business_day.date
                        reservation.check_in_time = timezone.localtime().time()
                        reservation.room = walkin_room
                    if reservation.booking_status == Reservation.BookingStatus.CANCELLED:
                        reservation.status = Reservation.Status.CANCELLED
                    reservation.exchange_rate = exchange_rate
                    reservation.exchange_rate_date = exchange_rate_date
                    existing_ids = Reservation.objects.values_list("reservation_id", flat=True)
                    numeric_ids = [int(value) for value in existing_ids if value.isascii() and value.isdigit()]
                    reservation.reservation_id = str(max([999, *numeric_ids]) + 1)
                    reservation.save()
                    if walk_in:
                        walkin_guest_total = reservation.guest_count
                        walkin_plan = ReservationRoomPlan.objects.create(
                            reservation=reservation, room=walkin_room, position=1,
                            planned_guest_count=walkin_guest_total,
                            check_in=reservation.check_in, check_out=reservation.check_out,
                            status=Reservation.Status.CHECKED_IN,
                        )
                        # Persist the entered room price for every occupied night.
                        # A zero price intentionally creates no nightly-rate rows.
                        if reservation.price and reservation.price > 0:
                            ReservationNightlyRate.objects.bulk_create([
                                ReservationNightlyRate(
                                    reservation=reservation,
                                    service_date=reservation.check_in + timedelta(days=night),
                                    amount=reservation.price,
                                    currency=reservation.currency,
                                )
                                for night in range((reservation.check_out - reservation.check_in).days)
                            ])
                        walkin_has_primary_guest = bool(
                            guest_form.has_changed() and guest_form.is_valid()
                        )
                        first_draft_slot = 2 if walkin_has_primary_guest else 1
                        if walkin_guest_total >= first_draft_slot:
                            ReservationGuestDraft.objects.bulk_create([
                                ReservationGuestDraft(room_plan=walkin_plan, slot_number=slot)
                                for slot in range(first_draft_slot, walkin_guest_total + 1)
                            ])
                    if walk_in and guest_form.has_changed() and guest_form.is_valid():
                        walkin_guest = guest_form.save(commit=False)
                        walkin_guest.reservation = reservation
                        walkin_guest.room = walkin_room
                        walkin_guest.room_plan = walkin_plan
                        existing_customer_id = request.POST.get("guest_customer_id", "").strip()
                        if existing_customer_id.isascii() and existing_customer_id.isdecimal():
                            walkin_guest.customer = get_object_or_404(Customer, pk=existing_customer_id)
                        else:
                            walkin_guest.customer = customer_from_guest(walkin_guest)
                        walkin_guest.save()
                    _log_reservation_snapshot(reservation=reservation, user=request.user, created=True)
                    if not walk_in and room_type_rows:
                        _save_room_type_plans(reservation, room_type_rows)
                    new_room_error = _save_new_room_rows(reservation, new_room_rows)
                    if not new_room_error and not walk_in:
                        new_room_error = _save_new_guest_drafts(reservation, guest_drafts)
                    if new_room_error:
                        transaction.set_rollback(True)
                        form.add_error(None, new_room_error)
                    else:
                        _log_reservation_room_changes(reservation=reservation, user=request.user, created=True)
                        messages.success(request, _("Rezervasyon oluşturuldu."))
                        if modal:
                            return render(request, "hotel/walk_in_saved.html", {"reservation": reservation})
                        return redirect("rooms")
    if walk_in:
        return render(request, "hotel/walk_in.html", {
            "form": form, "room": Room.objects.filter(pk=(request.GET.get("room") or request.POST.get("room"))).first(),
            "business_day": business_day.date, "business_time": timezone.localtime().time(),
            "reservation_number": "",
            "guest_form": guest_form,
        })
    return render(request, "hotel/reservation_form.html", {
        "form": form, "modal": modal, "block_room": block_room, "is_new_reservation": True,
        "new_room_values": _new_room_values(post_data),
        "new_guest_draft_values": _new_guest_drafts(post_data)[0],
        "room_type_plan_rows": _room_type_plan_context(form=form, rows=room_type_rows),
        "room_type_choices": _reservation_room_type_choices(),
        "currency_choices": CURRENCY_CHOICES,
        "guest_detail_labels": (
            _("Uyruk"), _("TC Kimlik No"), _("Kimlik No"), _("Kimlik Tip"), _("Ünvan"), _("Soyad"),
            _("Ad"), _("Doğum Tarihi"), _("Medeni Hal"), _("Cinsiyet"), _("İkamet"), _("Doğum Yeri"),
            _("Nüfus İl"), _("Nüfus İlçe"),
        ),
    })


@login_required
@require_POST
def room_block_quick_check_in(request, room_id):
    raw_nights = request.POST.get("nights", "")
    if not raw_nights.isascii() or not raw_nights.isdecimal() or len(raw_nights) > 3:
        return JsonResponse({"error": _("Geçerli bir gün sayısı girin.")}, status=400)
    nights = int(raw_nights)
    if not 1 <= nights <= 365:
        return JsonResponse({"error": _("Gün sayısı 1 ile 365 arasında olmalıdır.")}, status=400)

    room = get_object_or_404(Room, pk=room_id)
    business_date = current_business_day().date
    try:
        check_out = business_date + timedelta(days=nights)
    except OverflowError:
        return JsonResponse({"error": _("Geçerli bir çıkış tarihi oluşturulamadı.")}, status=400)

    # This action opens the ordinary new-reservation form; it must not create
    # or check in a reservation before the user completes and saves that form.
    redirect_url = reverse("reservation_create") + (
        f"?block_room={room.pk}&block_date={business_date.isoformat()}&stay_days={nights}"
    )
    return JsonResponse({"redirect_url": redirect_url})

@login_required
@require_POST
def reservation_room_options(request, pk):
    target = reverse(
        "reservation_screen" if request.POST.get("return_screen") == "1" else "reservation_edit",
        args=[pk],
    )
    target += f'?tab=rooms{"&modal=1" if request.POST.get("modal") == "1" else ""}'
    ajax_save = request.headers.get("x-requested-with") == "XMLHttpRequest"
    save_succeeded = False
    save_message = _("Oda bilgileri kaydedilemedi; seçimleri kontrol edin.")
    with transaction.atomic():
        day = lock_business_day()
        Room.objects.select_for_update().order_by("pk").first()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        plans = list(
            reservation.room_plans.select_for_update(of=("self",)).select_related("room").order_by("position")
        )
        type_plans = list(reservation.room_type_plans.select_for_update().order_by("position"))
        rate_mapping = _room_rate_mapping(plans, type_plans)
        try:
            snapshot = signing.loads(
                request.POST.get("signature", ""), salt="hotel.room-options", max_age=3600,
            )
        except signing.BadSignature:
            snapshot = None
        ids = request.POST.getlist("room_plan_id")
        boards = request.POST.getlist("board")
        credits = request.POST.getlist("credit_type")
        payments = request.POST.getlist("payment_type")
        check_ins = request.POST.getlist("check_in")
        check_outs = request.POST.getlist("check_out")
        prices = request.POST.getlist("room_price")
        currencies = request.POST.getlist("room_currency")
        assigned_rooms = request.POST.getlist("assigned_room_id")
        room_types = request.POST.getlist("room_type")
        guest_counts = request.POST.getlist("room_guest_count")
        daily_rates = request.POST.getlist("room_daily_rates")
        allowed_boards = {"", "RO", "BB", reservation.board} | {
            plan.board for plan in plans if plan.board
        }
        allowed_credits = {"", *Reservation.CreditType.values}
        allowed_payments = {"", *Reservation.PaymentType.values}
        if (
            reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
            or len(plans) != reservation.room_count
            or snapshot != _room_options_snapshot(reservation, plans)
            or ids != [str(plan.pk) for plan in plans]
            or not len(boards) == len(credits) == len(payments) == len(check_ins) == len(check_outs) == len(plans)
            or any(value not in allowed_boards for value in boards)
            or any(value not in allowed_credits for value in credits)
            or any(value not in allowed_payments for value in payments)
            or ((prices or currencies) and (
                len(prices) != len(plans) or len(currencies) != len(plans) or not rate_mapping
            ))
            or (assigned_rooms and len(assigned_rooms) != len(plans))
            or (room_types and len(room_types) != len(plans))
            or (guest_counts and len(guest_counts) != len(plans))
            or (daily_rates and len(daily_rates) != len(plans))
        ):
            save_message = _("Oda bilgileri geçersiz veya değişmiş; sayfayı yenileyip tekrar deneyin.")
            messages.error(request, save_message)
        else:
            dates = []
            error = None
            parsed_prices = []
            new_assignments = []
            for plan, board, credit, payment in zip(plans, boards, credits, payments):
                if plan.effective_status == Reservation.Status.CHECKED_OUT and (
                    board != plan.effective_board
                    or credit != plan.effective_credit_type
                    or payment != plan.effective_payment_type
                ):
                    error = _("Check-out yapılmış odanın pansiyon, kredi ve ödeme bilgileri değiştirilemez.")
                    break
            selected_ids = [value for value in assigned_rooms if value] if assigned_rooms else []
            if assigned_rooms and (
                any(not value.isascii() or not value.isdecimal() or len(value) > 18 for value in selected_ids)
                or len(selected_ids) != len(set(selected_ids))
            ):
                error = _("Her oda satırı için farklı ve geçerli bir oda seçin.")
            selected = {
                str(room.pk): room for room in Room.objects.select_for_update().filter(
                    pk__in=selected_ids,
                ).order_by("pk")
            } if assigned_rooms else {}
            allowed_room_types = {value for value in Room.objects.values_list("room_type", flat=True) if value}
            parsed_guest_counts = []
            parsed_room_types = []
            if not error and (room_types or guest_counts):
                for index, plan in enumerate(plans):
                    source = rate_mapping.get(plan.pk)
                    room_type = room_types[index].strip() if room_types else (source.room_type if source else reservation.room_type)
                    try:
                        guest_count = int(guest_counts[index]) if guest_counts else int(plan.planned_guest_count or (source.guest_count if source else 1))
                    except (TypeError, ValueError):
                        error = _("Her oda için geçerli kişi sayısı girin.")
                        break
                    actual_guests = reservation.guests.filter(room_plan=plan).count()
                    draft_max = plan.guest_drafts.order_by("-slot_number").values_list("slot_number", flat=True).first() or 0
                    if (
                        room_type not in allowed_room_types or guest_count < 1 or guest_count > 99
                        or guest_count < max(actual_guests, draft_max)
                        or reservation.status != Reservation.Status.RESERVED and (
                            room_type != (source.room_type if source else reservation.room_type)
                            or guest_count != (plan.planned_guest_count or (source.guest_count if source else guest_count))
                        )
                    ):
                        error = _("Oda tipi veya kişi sayısı geçersiz; kayıtlı misafir sayısının altına inemez.")
                        break
                    parsed_room_types.append(room_type)
                    parsed_guest_counts.append(guest_count)
            if not error and parsed_room_types:
                for index, plan in enumerate(plans):
                    selected_type = parsed_room_types[index]
                    selected_id = assigned_rooms[index] if assigned_rooms else str(plan.room_id or "")
                    if plan.room_id and selected_id == str(plan.room_id) and plan.room.room_type.upper() != selected_type.upper():
                        error = _("Oda tipi değişikliği için aynı satırda uyumlu bir oda numarası da seçin.")
                        break
            if assigned_rooms and not error:
                for index, (plan, selected_id) in enumerate(zip(plans, assigned_rooms)):
                    new_type = parsed_room_types[index] if parsed_room_types else (
                        rate_mapping[plan.pk].room_type if plan.pk in rate_mapping else reservation.room_type
                    )
                    if selected_id == str(plan.room_id or ""):
                        if plan.room_id and plan.room.room_type.upper() != new_type.upper():
                            error = _("Seçilen oda numarası yeni oda tipiyle uyumlu değil.")
                            break
                        continue
                    if (
                        reservation.status != Reservation.Status.RESERVED
                        or selected_id not in selected
                        or selected[selected_id].room_type.upper() != new_type.upper()
                        or not room_available_for_stay(
                            selected[selected_id], plan.effective_check_in, plan.effective_check_out,
                            ignore_reservation_id=reservation.pk,
                        )
                    ):
                        error = _("Oda numarası değişikliği geçersiz veya seçilen oda müsait değil.")
                        break
                    plan.room = selected[selected_id]
                    new_assignments.append(plan)
            if prices:
                for plan, raw_price, currency in zip(plans, prices, currencies):
                    if error:
                        break
                    try:
                        price = Decimal(raw_price)
                    except InvalidOperation:
                        error = _("Her oda için geçerli bir fiyat girin.")
                        break
                    if (
                        not price.is_finite() or price < 0 or price >= Decimal("100000000")
                        or price != price.quantize(Decimal("0.01"))
                        or currency not in {code for code, _label in CURRENCY_CHOICES}
                    ):
                        error = _("Oda fiyatı veya döviz bilgisi geçersiz.")
                        break
                    source = rate_mapping[plan.pk]
                    changed = price != source.price or currency != source.currency
                    if changed and plan.effective_status == Reservation.Status.CHECKED_OUT:
                        error = _("Check-out yapılmış odanın fiyatı değiştirilemez.")
                        break
                    parsed_prices.append((price, currency, changed))
            list(Room.objects.select_for_update().filter(
                pk__in=[plan.room_id for plan in plans if plan.room_id],
            ).order_by("pk"))
            for plan, raw_in, raw_out in zip(plans, check_ins, check_outs):
                if error:
                    break
                try:
                    check_in, check_out = date.fromisoformat(raw_in), date.fromisoformat(raw_out)
                except ValueError:
                    error = _("Her oda için geçerli giriş ve çıkış tarihi girin.")
                    break
                if check_out <= check_in:
                    error = _("Oda çıkış tarihi giriş tarihinden sonra olmalıdır.")
                elif plan.effective_status == Reservation.Status.CHECKED_OUT and (
                    check_in != plan.effective_check_in or check_out != plan.effective_check_out
                ):
                    error = _("Check-out yapılmış odanın tarihleri değiştirilemez.")
                elif plan.effective_status == Reservation.Status.CHECKED_IN and check_in != plan.effective_check_in:
                    error = _("Check-in yapılmış odanın giriş tarihi değiştirilemez.")
                elif plan.effective_status == Reservation.Status.RESERVED and (
                    check_in < day.date and check_in != plan.effective_check_in
                ):
                    error = _("Rezervasyon oda giriş tarihi geçmiş olamaz.")
                elif plan.audit_postings.filter(audit__date__gte=check_out).exists():
                    error = _("İşlenmiş geceleri dışarıda bırakan çıkış tarihi seçilemez.")
                elif plan.room_id and plan.effective_status != Reservation.Status.CHECKED_OUT and not room_available_for_stay(
                    plan.room, check_in, check_out, ignore_reservation_id=reservation.pk,
                ):
                    error = _("Seçilen oda bu tarihlerde müsait değil.")
                elif RoomDateLock.objects.filter(
                    reservation=reservation, room_id=plan.room_id,
                ).exists() and (check_in != plan.effective_check_in or check_out != plan.effective_check_out):
                    error = _("Kilitli odanın tarihleri değiştirilemez.")
                if error:
                    break
                dates.append((check_in, check_out))
            parsed_daily_rates = []
            if not error and daily_rates:
                for plan, raw, (check_in, check_out) in zip(plans, daily_rates, dates):
                    payload, error = _parse_room_daily_rates(
                        raw, check_in, check_out, {source.room_type for source in type_plans},
                    )
                    if not error and payload is not None:
                        if plan.effective_status == Reservation.Status.CHECKED_OUT:
                            error = _("Check-out yapılmış odanın fiyatı değiştirilemez.")
                        else:
                            error = _room_rate_split_error(plan, plans, rate_mapping)
                    if error:
                        break
                    parsed_daily_rates.append(payload)
            if error:
                save_message = str(error)
                messages.error(request, error)
            else:
                for index, plan in enumerate(plans):
                    price_change = parsed_prices[index] if parsed_prices else None
                    source = rate_mapping.get(plan.pk)
                    if (parsed_room_types or parsed_guest_counts) and source is None:
                        error = _("Oda tipi ve kişi sayısını değiştirmeden önce oda fiyat planlarını eşleştirin.")
                        break
                    target_type = parsed_room_types[index] if parsed_room_types else (source.room_type if source else reservation.room_type)
                    target_guests = parsed_guest_counts[index] if parsed_guest_counts else plan.planned_guest_count
                    plan_changed = bool(source and (
                        target_type != source.room_type or target_guests != plan.planned_guest_count
                    ))
                    price_changed = bool(price_change and price_change[2])
                    if plan_changed or price_changed:
                        # Split shared type/price data before editing this room.
                        source = _isolate_room_rate_plan(reservation, plan, plans, rate_mapping, source.pk)
                    if source:
                        fields = []
                        if plan_changed:
                            source.room_type = target_type
                            source.guest_count = target_guests
                            fields.extend(["room_type", "guest_count"])
                            plan.planned_guest_count = target_guests
                        if price_changed:
                            price, currency, _changed = price_change
                            source.price, source.currency = price, currency
                            source.nightly_rates.all().delete()
                            source.daily_rate_enabled = False
                            fields.extend(["price", "currency", "daily_rate_enabled"])
                        if fields:
                            source.save(update_fields=list(dict.fromkeys(fields)))
                for plan, payload in zip(plans, parsed_daily_rates):
                    if payload is not None:
                        _save_room_daily_rates(reservation, plan, plans, rate_mapping, payload)
                date_overrides = any(
                    plan.check_in is not None or plan.check_out is not None
                    or check_in != plan.effective_check_in or check_out != plan.effective_check_out
                    for plan, (check_in, check_out) in zip(plans, dates)
                )
                for plan, board, credit, payment, (check_in, check_out) in zip(
                    plans, boards, credits, payments, dates,
                ):
                    plan.board, plan.credit_type, plan.payment_type = board, credit, payment
                    if date_overrides:
                        plan.check_in, plan.check_out = check_in, check_out
                ReservationRoomPlan.objects.bulk_update(
                    plans, ["room", "board", "credit_type", "payment_type", "check_in", "check_out", "room_type_plan", "planned_guest_count"],
                )
                reservation.check_in = min(item[0] for item in dates)
                reservation.check_out = max(item[1] for item in dates)
                # Keep the reservation-level guest total aligned with the
                # per-room guest distribution. Reservation and Folio Detail
                # both read this aggregate, so changing a room's planned
                # occupancy must not leave the reservation tab stale.
                reservation.guest_count = sum(
                    max(0, int(plan.planned_guest_count or 0)) for plan in plans
                )
                _sync_reservation_room_assignments(reservation, plans)
                reservation.save(update_fields=["room", "check_in", "check_out", "guest_count"])
                for plan in plans:
                    if plan.room_id:
                        Guest.objects.filter(reservation=reservation, room_plan=plan).update(room_id=plan.room_id)
                save_succeeded = True
                save_message = _("Oda bilgileri kaydedildi.")
                messages.success(request, save_message)
    if ajax_save:
        return JsonResponse({"success": save_succeeded, "message": str(save_message)}, status=200 if save_succeeded else 400)
    return redirect(target)


@login_required
@require_POST
def reservation_room_type_mapping(request, pk):
    return_screen = request.POST.get("return_screen") == "1"
    modal = request.POST.get("modal") == "1"
    target = reverse("reservation_screen" if return_screen else "reservation_edit", args=[pk])
    target += f"?tab=rooms{'&modal=1' if modal else ''}"
    with transaction.atomic():
        lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        room_plans = list(
            reservation.room_plans.select_for_update().order_by("position")
        )
        type_plans = list(
            reservation.room_type_plans.select_for_update().order_by("position")
        )
        try:
            snapshot = signing.loads(
                request.POST.get("signature", ""), salt="hotel.room-rate-mapping", max_age=3600,
            )
        except signing.BadSignature:
            snapshot = None
        room_ids = request.POST.getlist("room_plan_id")
        type_ids = request.POST.getlist("type_plan_id")
        valid_types = {str(plan.pk): plan for plan in type_plans}
        counts = Counter(type_ids)
        if (
            reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
            or reservation.room_count < 2 or len(type_plans) < 2
            or len(room_plans) != reservation.room_count
            or snapshot != _room_mapping_snapshot(room_plans, type_plans)
            or room_ids != [str(plan.pk) for plan in room_plans]
            or len(type_ids) != len(room_plans)
            or set(type_ids) != set(valid_types)
            or any(counts[str(plan.pk)] != plan.room_count for plan in type_plans)
        ):
            messages.error(request, _("Oda fiyat eşleştirmesi geçersiz veya değişmiş; sayfayı yenileyip tekrar deneyin."))
        else:
            for room_plan, type_id in zip(room_plans, type_ids):
                room_plan.room_type_plan = valid_types[type_id]
            ReservationRoomPlan.objects.bulk_update(room_plans, ["room_type_plan"])
            messages.success(request, _("Oda fiyat planları eşleştirildi."))
    return redirect(target)


@login_required
@xframe_options_sameorigin
@require_http_methods(["GET", "POST"])
def reservation_edit(request, pk):
    reservation = get_object_or_404(Reservation.objects.select_related("room"), pk=pk)
    original_room_count = reservation.room_count
    editable_statuses = (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN, Reservation.Status.CANCELLED)
    if reservation.status not in editable_statuses:
        messages.error(request, _("Bu durumdaki rezervasyon düzenlenemez."))
        return redirect("reservation_screen", pk=pk)
    modal = request.GET.get("modal") == "1"
    close_on_save = request.GET.get("close_on_save") == "1"
    old_currency = reservation.currency
    post_data = request.POST.copy() if request.method == "POST" else None
    guest_drafts, guest_draft_error = _new_guest_drafts(post_data)
    room_type_rows = None
    room_type_error = None
    cancelling_reservation = (
        post_data is not None
        and post_data.get("booking_status") == Reservation.BookingStatus.CANCELLED
    )
    if post_data is not None and post_data.get("action") != "save_daily_rates" and not cancelling_reservation:
        room_type_rows, room_type_error = _parse_room_type_plan_rows(
            post_data, reservation=reservation,
        )
        if room_type_rows:
            _apply_room_type_plan_totals(post_data, room_type_rows)
    form = ReservationEntryForm(
        post_data if post_data is not None and post_data.get("action") != "save_daily_rates" else None,
        instance=reservation, business_date=current_business_day().date,
    )
    if room_type_error:
        form.add_error(None, room_type_error)
    if guest_draft_error and post_data and post_data.get("action") != "save_daily_rates":
        form.add_error(None, guest_draft_error)
    # For a single-room reservation, the room plan is the operational
    # source of truth. A legacy parent date can be stale while the room plan
    # is already due for checkout, so show the room-plan date on entry.
    if request.method == "GET" and reservation.room_count == 1:
        single_room_plan = reservation.room_plans.select_related("room").order_by("position").first()
        if single_room_plan:
            form.initial["check_out"] = single_room_plan.effective_check_out
    # Arrival date alone is locked for every reservation edit.
    form.fields["check_in"].disabled = True

    if request.method == "POST" and request.POST.get("action") == "save_daily_rates":
        raw_plan_id = request.POST.get("room_type_plan", "").strip()
        try:
            plan_id = int(raw_plan_id) if raw_plan_id else None
        except (TypeError, ValueError):
            plan_id = None
        plan = reservation.room_type_plans.filter(pk=plan_id).first() if plan_id else None
        create_legacy_plan = (
            not raw_plan_id
            and plan_id is None
            and reservation.status == Reservation.Status.CHECKED_IN
            and not reservation.room_type_plans.exists()
        )
        return_screen = request.POST.get("return_screen") == "on"
        rate_url = (
            f'{reverse("reservation_edit", args=[pk])}?daily_rate_plan={plan_id or ""}'
            f'&return_screen={int(return_screen)}&modal={int(modal)}'
        )
        return_url = reverse("reservation_screen", args=[pk]) if return_screen else (
            f'{reverse("reservation_edit", args=[pk])}?modal={int(modal)}'
        )
        raw_room_plan = request.POST.get("room_plan", "")
        if raw_room_plan:
            if not raw_room_plan.isascii() or not raw_room_plan.isdecimal() or len(raw_room_plan) > 18:
                messages.error(request, _("Geçerli bir oda planı seçin."))
                return redirect(return_url)
            rate_url += f"&daily_rate_room={raw_room_plan}"
        if (plan is None and not create_legacy_plan) or reservation.status not in editable_statuses:
            messages.error(request, _("Günlük fiyat planı bulunamadı veya artık düzenlenemiyor."))
            return redirect(f'{reverse("reservation_edit", args=[pk])}?modal={int(modal)}')

        enabled = request.POST.get("daily_rate_enabled") == "on"
        with transaction.atomic():
            locked = get_object_or_404(
                Reservation.objects.select_for_update(), pk=pk,
            )
            if create_legacy_plan:
                locked_plan = locked.room_type_plans.select_for_update().order_by("position").first()
                if locked_plan is None:
                    locked_plan = ReservationRoomTypePlan.objects.create(
                        reservation=locked, position=1,
                        room_type=locked.room_type,
                        room_count=locked.room_count,
                        guest_count=locked.guest_count,
                        price=locked.price,
                        currency=locked.currency,
                        channel_room_type=locked.room_type,
                    )
                rate_url = (
                    f'{reverse("reservation_edit", args=[pk])}?daily_rate_plan={locked_plan.pk}'
                    f'&return_screen={int(return_screen)}&modal={int(modal)}'
                )
            else:
                locked_plan = get_object_or_404(
                    ReservationRoomTypePlan.objects.select_for_update(),
                    pk=plan.pk, reservation=locked,
                )
            rate_start, rate_end = locked.check_in, locked.check_out
            room_plan = None
            if raw_room_plan:
                room_plans = list(
                    locked.room_plans.select_for_update().select_related("room").order_by("position")
                )
                type_plans = list(
                    locked.room_type_plans.select_for_update().order_by("position")
                )
                mapping = _room_rate_mapping(room_plans, type_plans)
                room_plan = next((item for item in room_plans if item.pk == int(raw_room_plan)), None)
                if (
                    room_plan is None
                    or mapping.get(room_plan.pk) is None
                    or mapping[room_plan.pk].pk != locked_plan.pk
                    or room_plan.effective_status == Reservation.Status.CHECKED_OUT
                ):
                    messages.error(request, _("Oda fiyat planı değişti; sayfayı yenileyip tekrar deneyin."))
                    return redirect(return_url)
                split_error = _room_rate_split_error(room_plan, room_plans, mapping)
                if split_error:
                    messages.error(request, split_error)
                    return redirect(return_url)
                try:
                    room_snapshot = signing.loads(
                        request.POST.get("room_signature", ""), salt="hotel.room-options", max_age=3600,
                    )
                except signing.BadSignature:
                    room_snapshot = None
                if room_snapshot != _room_options_snapshot(locked, room_plans):
                    messages.error(request, _("Oda fiyat bilgileri değişti; sayfayı yenileyip tekrar deneyin."))
                    return redirect(return_url)
                locked_plan = mapping[room_plan.pk]
                rate_start, rate_end = room_plan.effective_check_in, room_plan.effective_check_out
            channel_room_type = (
                request.POST.get("channel_room_type")
                or locked_plan.channel_room_type
                or locked_plan.room_type
            )
            allowed_channel_types = set(
                locked.room_type_plans.values_list("room_type", flat=True)
            )
            if channel_room_type not in allowed_channel_types:
                messages.error(request, _("Kanal oda tipi bu rezervasyonda bulunmuyor."))
                return redirect(rate_url)
            if not enabled:
                if room_plan:
                    locked_plan = _isolate_room_rate_plan(locked, room_plan, room_plans, mapping)
                locked_plan.nightly_rates.all().delete()
                locked_plan.daily_rate_enabled = False
                locked_plan.channel_room_type = channel_room_type
                locked_plan.save(update_fields=["daily_rate_enabled", "channel_room_type"])
                messages.success(request, _("Günlük fiyatlar kaldırıldı."))
                return redirect(return_url)

            dates = request.POST.getlist("service_date")
            currencies = request.POST.getlist("rate_currency")
            amounts = request.POST.getlist("rate_amount")
            free_values = request.POST.getlist("rate_is_free")
            parsed_rates, error = _parse_nightly_rows(
                rate_start, rate_end, dates, currencies, amounts, free_values,
            )
            if error:
                messages.error(request, error)
                return redirect(rate_url)

            if room_plan:
                locked_plan = _isolate_room_rate_plan(locked, room_plan, room_plans, mapping)
            if raw_room_plan:
                locked_plan.nightly_rates.filter(
                    service_date__gte=rate_start, service_date__lt=rate_end,
                ).delete()
            else:
                locked_plan.nightly_rates.all().delete()
            ReservationNightlyRate.objects.bulk_create([
                ReservationNightlyRate(
                    reservation=locked,
                    room_type_plan=locked_plan,
                    service_date=service_date,
                    currency=currency,
                    amount=amount,
                    is_free=is_free,
                )
                for service_date, currency, amount, is_free in parsed_rates
            ])
            # Keep the reservation's displayed/base nightly price aligned with
            # the first night in G.Fiyat. The dated rates remain authoritative
            # for each stay night (including nights with different prices).
            first_rate = parsed_rates[0]
            locked_plan.price, locked_plan.currency = first_rate[2], first_rate[1]
            locked_plan.daily_rate_enabled = True
            locked_plan.channel_room_type = channel_room_type
            locked_plan.save(update_fields=["price", "currency", "daily_rate_enabled", "channel_room_type"])
            # Reservation-level price is displayed across the reservation,
            # room folio, detail and check-in screens. Keep it synchronized
            # for reserved and checked-in stays alike, but only when the
            # first nightly rate uses the reservation currency.
            if locked_plan.position == 1 and first_rate[1] == locked.currency:
                locked.price = first_rate[2]
                locked.save(update_fields=["price"])
        messages.success(request, _("Günlük fiyatlar kaydedildi."))
        return redirect(return_url)

    if request.method == "POST" and cancelling_reservation:
        with transaction.atomic():
            locked = get_object_or_404(
                Reservation.objects.select_for_update(), pk=pk,
            )
            if locked.status not in editable_statuses:
                messages.error(request, _("Bu durumdaki rezervasyon iptal edilemez."))
            elif locked.status == Reservation.Status.RESERVED and locked.payments.exists():
                messages.error(request, _("Ödemesi bulunan rezervasyon iptal edilemez."))
            elif locked.room_plans.filter(status__isnull=False).exists():
                messages.error(request, _("Oda bazlı giriş veya çıkışı bulunan rezervasyon topluca iptal edilemez."))
            else:
                Reservation.objects.filter(pk=locked.pk).update(
                    booking_status=Reservation.BookingStatus.CANCELLED,
                    status=Reservation.Status.CANCELLED,
                )
                messages.success(request, _("Rezervasyon iptal edildi."))
                if modal:
                    return render(request, "hotel/walk_in_saved.html", {"reservation": locked, "rooms_changed": True})
                return redirect("reservation_screen", pk=pk)
        return redirect("reservation_screen", pk=pk)

    if request.method == "POST" and form.is_valid():
        if room_type_rows is None:
            room_type_rows, room_type_error = _parse_room_type_plan_rows(
                post_data, fallback=form.cleaned_data, reservation=reservation,
            )
            if room_type_error:
                form.add_error(None, room_type_error)
        requested_currency = form.cleaned_data["currency"]
        rate = rate_date = rate_error = None
        if form.is_valid() and requested_currency != old_currency:
            try:
                rate, rate_date = get_tcmb_rate(requested_currency)
            except TCMBRateUnavailable as error:
                rate_error = str(error)
        with transaction.atomic():
            day = lock_business_day()
            Room.objects.select_for_update().order_by("pk").first()
            locked = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            old_price, locked_currency, locked_status = locked.price, locked.currency, locked.status
            old_checkin = locked.check_in
            old_checkout = locked.check_out
            locked_room_count = locked.room_count
            if locked.status not in editable_statuses or locked.status != reservation.status:
                form.add_error(None, _("Rezervasyon durumu değişti; düzenleme kaydedilmedi."))
            elif locked_currency != old_currency or locked_room_count != original_room_count:
                form.add_error(None, _("Rezervasyon değişti; sayfayı yenileyip tekrar deneyin."))
            else:
                form = ReservationEntryForm(post_data, instance=locked, business_date=day.date)
                if room_type_error:
                    form.add_error(None, room_type_error)
                # Arrival date is the sole locked field, regardless of stay status.
                form.fields["check_in"].disabled = True
                if form.is_valid():
                    if requested_currency != locked_currency and rate is None:
                        form.add_error("currency", rate_error or _("Döviz kuru alınamadı."))
                    if (locked_status == Reservation.Status.RESERVED
                            and form.cleaned_data["booking_status"] == Reservation.BookingStatus.CANCELLED
                            and locked.payments.exists()):
                        form.add_error("booking_status", _("Ödemesi bulunan rezervasyon iptal edilemez."))
                    if (
                        form.cleaned_data.get("booking_status") == Reservation.BookingStatus.CANCELLED
                        and locked.room_plans.filter(status__isnull=False).exists()
                    ):
                        form.add_error("booking_status", _("Oda bazlı giriş veya çıkışı bulunan rezervasyon topluca iptal edilemez."))
                if form.is_valid():
                    if form.cleaned_data["booking_status"] == Reservation.BookingStatus.CANCELLED:
                        new_room_rows, new_room_error = [], None
                    else:
                        new_room_rows, new_room_error = _parse_new_room_rows(
                            post_data, room_type_rows, locked_room_count, day.date,
                        )
                        if new_room_error:
                            form.add_error(None, new_room_error)
                if form.is_valid():
                    old_reservation_snapshot = _reservation_log_snapshot(locked)
                    old_room_assignment_snapshot = _reservation_room_log_snapshot(locked)
                    updated = form.save(commit=False)
                    if updated.booking_status == Reservation.BookingStatus.CANCELLED:
                        if not post_data.get("price", "").strip():
                            updated.price = locked.price
                        updated.status = Reservation.Status.CANCELLED
                    elif locked_status == Reservation.Status.CANCELLED:
                        updated.status = Reservation.Status.RESERVED
                    if requested_currency != locked_currency:
                        updated.exchange_rate, updated.exchange_rate_date = rate, rate_date
                    updated.save()
                    _log_reservation_snapshot(
                        reservation=updated, user=request.user,
                        old_snapshot=old_reservation_snapshot,
                    )
                    # Propagate reservation-level date edits to room plans that
                    # still inherit the original reservation dates. Capture the old
                    # dates before form.save(): it mutates the same locked instance
                    # that is returned as updated. Compare against the snapshots,
                    # not the already-updated model instance. Keep explicit room-level
                    # date overrides intact; NULL dates inherit the reservation dates.
                    if updated.check_in != old_checkin:
                        locked.room_plans.filter(
                            Q(check_in=old_checkin) | Q(check_in__isnull=True)
                        ).update(check_in=updated.check_in)
                    if locked.room_count == 1:
                        # A single room has no independent sibling dates: keep
                        # its room-plan checkout exactly aligned with the
                        # reservation field, even when legacy data contains a
                        # stale explicit room-plan override.
                        locked.room_plans.update(check_out=updated.check_out)
                    elif updated.check_out != old_checkout:
                        # Multi-room reservations retain intentional per-room
                        # date overrides; only inherited dates follow the
                        # reservation-level checkout.
                        locked.room_plans.filter(
                            Q(check_out=old_checkout) | Q(check_out__isnull=True)
                        ).update(check_out=updated.check_out)
                    if updated.booking_status != Reservation.BookingStatus.CANCELLED:
                        _save_room_type_plans(updated, room_type_rows)
                        if updated.check_out > old_checkout:
                            _populate_extension_nightly_rates(updated, old_checkout, updated.check_out)
                    new_room_error = _save_new_room_rows(updated, new_room_rows)
                    if not new_room_error:
                        new_room_error = _save_new_guest_drafts(updated, guest_drafts)
                    if not new_room_error:
                        _log_reservation_room_changes(
                            reservation=updated, user=request.user,
                            old_snapshot=old_room_assignment_snapshot,
                        )
                    if new_room_error:
                        transaction.set_rollback(True)
                        form.add_error(None, new_room_error)
                    else:
                        if updated.currency != locked_currency:
                            updated.nightly_rates.filter(room_type_plan__isnull=True).delete()
                        messages.success(request, _("Rezervasyon kaydedildi."))
                        if modal or close_on_save:
                            return render(request, "hotel/reservation_saved.html", {
                                "reservation": updated,
                                "close_window": close_on_save and not modal,
                                "return_url": (
                                    reverse("night_audit")
                                    if request.GET.get("return_to") == "night_audit"
                                    else reverse("room_folio", args=[pk])
                                ),
                            })
                        if request.GET.get("return_to") == "night_audit":
                            return redirect("night_audit")
                        target = reverse("reservation_screen", args=[pk])
                    return redirect(f"{target}?modal=1" if modal else target)
    room_type_plans = _room_type_plan_context(reservation)
    if room_type_error and room_type_rows:
        room_type_plans = _room_type_plan_context(rows=room_type_rows)
    try:
        reservation_context = {
            "form": form, "reservation": reservation, "edit_mode": True, "modal": modal,
            "new_room_values": _new_room_values(post_data),
            "new_guest_draft_values": guest_drafts,
            "room_type_plan_rows": room_type_plans,
            "room_type_plans_readonly": reservation.status != Reservation.Status.RESERVED,
            "room_type_choices": _reservation_room_type_choices(),
            "currency_choices": CURRENCY_CHOICES,
            "channel_room_type_choices": _channel_room_type_choices(reservation),
            "daily_rate_plan_id": request.GET.get("daily_rate_plan", ""),
            "daily_rate_room_id": request.GET.get("daily_rate_room", ""),
            "return_screen": request.GET.get("return_screen") == "1",
            **_reservation_customer_context(reservation),
            **_room_mapping_context(reservation),
            **_room_options_context(reservation),
        }
        return render(request, "hotel/reservation_form.html", reservation_context)
    except Exception:
        import traceback
        print("OTELSYS reservation_edit diagnostic traceback:\\n" + traceback.format_exc(), flush=True)
        raise


def _room_plan_for_guest(reservation, guest):
    plans = ReservationRoomPlan.objects.filter(reservation=reservation)
    if guest.room_plan_id:
        return plans.filter(pk=guest.room_plan_id).first()
    if guest.room_id:
        return plans.filter(room_id=guest.room_id).first()
    if reservation.room_count != 1:
        return None
    return plans.first() if plans.count() == 1 else None


def _room_plan_guest_queryset(plan):
    matches = Q(room_plan=plan)
    if plan.room_id:
        matches |= Q(room_plan__isnull=True, room_id=plan.room_id)
    if plan.reservation.room_count == 1:
        matches |= Q(room_plan__isnull=True, room__isnull=True)
    return Guest.objects.filter(reservation=plan.reservation).filter(matches).order_by(
        "created_at", "pk",
    )


def _unique_active_room_guests(queryset):
    """Keep one active room row per person, including duplicate customer records."""
    unique = {}
    for guest in queryset:
        first_name = " ".join((guest.first_name or "").split()).casefold()
        last_name = " ".join((guest.last_name or "").split()).casefold()
        if first_name or last_name:
            # The same person can have separate Customer/Guest rows after a
            # transfer. Name + date of birth + gender links those stale rows
            # even when one record has no identity number or a different
            # customer_id.
            key = (
                "person",
                first_name,
                last_name,
                guest.birth_date,
                (guest.gender or "").strip().casefold(),
            )
        else:
            identity_number = (guest.turkish_identity_number or "").strip().casefold()
            document_number = (guest.document_number or "").strip().casefold()
            if identity_number:
                key = ("identity", identity_number)
            elif document_number:
                key = ("document", (guest.document_type or "").strip().casefold(), document_number)
            elif guest.customer_id:
                key = ("customer", guest.customer_id)
            else:
                key = ("guest", guest.pk)
        current = unique.get(key)
        if current is None or (guest.created_at, guest.pk) > (current.created_at, current.pk):
            unique[key] = guest
    return sorted(unique.values(), key=lambda guest: (guest.created_at, guest.pk))


def _find_active_room_for_customer(customer, target_room, exclude_guest_id=None):
    """Return the other occupied room for this person, if one exists."""
    if target_room is None:
        return None
    active_guests = Guest.objects.filter(
        reservation__status=Reservation.Status.CHECKED_IN,
    ).exclude(room=target_room).select_related("room")
    if exclude_guest_id:
        active_guests = active_guests.exclude(pk=exclude_guest_id)

    identity_number = (customer.turkish_identity_number or "").strip()
    document_number = (customer.document_number or "").strip()
    document_type = (customer.document_type or "").strip().casefold()
    first_name = " ".join((customer.first_name or "").split()).casefold()
    last_name = " ".join((customer.last_name or "").split()).casefold()
    gender = (customer.gender or "").strip().casefold()

    for active in active_guests.iterator():
        same_person = bool(customer.pk and active.customer_id == customer.pk)
        active_identity = (active.turkish_identity_number or "").strip()
        same_person = same_person or bool(
            identity_number and active_identity and identity_number == active_identity
        )
        active_document = (active.document_number or "").strip()
        same_person = same_person or bool(
            document_number and active_document
            and document_number.casefold() == active_document.casefold()
            and document_type == (active.document_type or "").strip().casefold()
        )
        same_person = same_person or bool(
            first_name and last_name and customer.birth_date == active.birth_date
            and first_name == " ".join((active.first_name or "").split()).casefold()
            and last_name == " ".join((active.last_name or "").split()).casefold()
            and gender == (active.gender or "").strip().casefold()
        )
        if same_person:
            return active.room
    return None


def _customer_is_staying_in_another_room(customer, target_room, exclude_guest_id=None):
    """Prevent one identified person from being assigned to two occupied rooms."""
    return _find_active_room_for_customer(customer, target_room, exclude_guest_id) is not None


def _reservation_customer_context(reservation):
    customer_rows = []
    room_plans = []
    room_distribution_complete = False
    room_guest_rows_ready = False
    unassigned_guests = []
    room_plan_sections = []
    if reservation.room_count == 1:
        single_room_plan = reservation.room_plans.prefetch_related("guest_drafts").order_by("position").first()
        drafts = {
            draft.slot_number: draft for draft in single_room_plan.guest_drafts.all()
        } if single_room_plan else {}
        guests = list(reservation.guests.select_related("customer").order_by("created_at", "pk"))
        if single_room_plan:
            single_room_plan.guest_minimum = max(len(guests), max(drafts, default=0))
        customer_rows = [{
            "guest": guest,
            "can_remove": (
                reservation.status == Reservation.Status.RESERVED
                and reservation.guest_count > 1
                and len(guests) <= reservation.guest_count
            ),
            "vehicle_plate": (
                guest.vehicle_plate if guest.vehicle_plate is not None
                else guest.customer.vehicle_plate if guest.customer_id else ""
            ),
        } for guest in guests]
        customer_rows.extend(
            {
                "guest": None,
                "draft": drafts.get(len(guests) + index + 1),
                "room_plan": single_room_plan,
                "reservation_holder": not guests and index == 0,
                "can_open_detail": reservation.status in (
                    Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                ),
                "can_remove": (
                    reservation.status in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
                    and reservation.guest_count > 1
                ),
            }
            for index in range(max(0, reservation.guest_count - len(guests)))
        )
    else:
        # Load guests and drafts in batches. Resolving a guest's room plan with
        # _room_plan_for_guest() here caused one or more SQL queries per guest.
        room_plans = list(
            reservation.room_plans.select_related("room")
            .prefetch_related("guest_drafts").order_by("position")
        )
        guests = list(
            reservation.guests.select_related("customer", "room")
            .order_by("created_at", "pk")
        )
        plans_by_id = {plan.pk: plan for plan in room_plans}
        plans_by_room_id = {plan.room_id: plan for plan in room_plans if plan.room_id}

        def resolve_plan(guest):
            if guest.room_plan_id:
                return plans_by_id.get(guest.room_plan_id)
            if guest.room_id:
                return plans_by_room_id.get(guest.room_id)
            return room_plans[0] if len(room_plans) == 1 else None

        guests_by_plan = {plan.pk: [] for plan in room_plans}
        for guest in guests:
            plan = resolve_plan(guest)
            if plan:
                guests_by_plan[plan.pk].append(guest)
            else:
                unassigned_guests.append(guest)
        room_distribution_complete = reservation.has_complete_room_guest_distribution
        room_guest_rows_ready = not unassigned_guests

        # Older reservations may have room plans without planned_guest_count.
        # Keep the customer grid populated per room: honor saved per-room counts,
        # then distribute only the unallocated reservation guests across plans
        # that do not yet have a saved count.
        missing_count_plans = [plan for plan in room_plans if plan.planned_guest_count is None]
        assigned_count = sum(
            plan.planned_guest_count for plan in room_plans
            if plan.planned_guest_count is not None
        )
        remaining_count = max(0, reservation.guest_count - assigned_count)
        fallback_counts = {}
        if missing_count_plans:
            base_count, extra_count = divmod(remaining_count, len(missing_count_plans))
            for index, plan in enumerate(missing_count_plans):
                fallback_counts[plan.pk] = base_count + (1 if index < extra_count else 0)

        for plan in room_plans:
            plan_guests = guests_by_plan[plan.pk]
            drafts = {draft.slot_number: draft for draft in plan.guest_drafts.all()}
            planned_count = (
                plan.planned_guest_count
                if plan.planned_guest_count is not None
                else fallback_counts.get(plan.pk, 0)
            )
            planned_count = max(len(plan_guests), planned_count, max(drafts, default=0))
            plan.guest_minimum = planned_count
            rows = [
                {
                    "guest": guest,
                    "slot_number": index,
                    "vehicle_plate": (
                        guest.vehicle_plate if guest.vehicle_plate is not None
                        else guest.customer.vehicle_plate if guest.customer_id else ""
                    ),
                    "can_remove": (
                        reservation.status == Reservation.Status.RESERVED
                        and reservation.guest_count > 1
                    ),
                }
                for index, guest in enumerate(plan_guests, start=1)
            ]
            rows.extend(
                {
                    "guest": None,
                    "draft": drafts.get(index),
                    "slot_number": index,
                    "can_open_detail": reservation.status in (
                        Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                    ),
                    "can_remove": (
                        reservation.status in (
                            Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN
                        ) and reservation.guest_count > 1
                    ),
                }
                for index in range(len(plan_guests) + 1, planned_count + 1)
            )
            room_plan_sections.append({"plan": plan, "rows": rows})
    return {
        "customer_rows": customer_rows, "room_plans": room_plans,
        "room_distribution_complete": room_distribution_complete,
        "room_guest_rows_ready": room_guest_rows_ready,
        "unassigned_guests": unassigned_guests,
        "room_plan_sections": room_plan_sections,
        "single_room_plan": single_room_plan if reservation.room_count == 1 else None,
    }

@login_required
@xframe_options_sameorigin
def reservation_screen(request, pk):
    modal = request.GET.get("modal") == "1" or request.POST.get("modal") == "1"
    reservation = get_object_or_404(Reservation.objects.select_related("room"), pk=pk)
    if request.method == "POST":
        if request.POST.get("action") == "assign_guest_room_plans":
            error = None
            with transaction.atomic():
                reservation = get_object_or_404(
                    Reservation.objects.select_for_update(), pk=pk,
                )
                plans = list(
                    ReservationRoomPlan.objects.select_for_update()
                    .filter(reservation=reservation).order_by("position")
                )
                guests = list(
                    Guest.objects.select_for_update()
                    .filter(reservation=reservation).order_by("pk")
                )
                unassigned_guests = [
                    guest for guest in guests
                    if _room_plan_for_guest(reservation, guest) is None
                ]
                guest_ids = request.POST.getlist("guest_id")
                plan_ids = request.POST.getlist("guest_room_plan_id")
                if (
                    reservation.room_count < 2
                    or reservation.status not in (
                        Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                    )
                    or len(plans) != reservation.room_count
                    or guest_ids != [str(guest.pk) for guest in unassigned_guests]
                    or len(plan_ids) != len(unassigned_guests)
                ):
                    error = _("Misafir oda planı değişti; sayfayı yenileyip yeniden deneyin.")
                else:
                    plans_by_id = {str(plan.pk): plan for plan in plans}
                    proposed_assignments = []
                    for guest, plan_id in zip(unassigned_guests, plan_ids):
                        plan = plans_by_id.get(plan_id)
                        if plan is None:
                            error = _("Misafir için geçerli bir oda planı seçin.")
                            break
                        proposed_assignments.append((guest, plan))
                    if error is None and reservation.has_complete_room_guest_distribution:
                        assigned_counts = {plan.pk: 0 for plan in plans}
                        for guest in guests:
                            existing_plan = _room_plan_for_guest(reservation, guest)
                            target_plan = existing_plan or next(
                                plan for candidate, plan in proposed_assignments
                                if candidate.pk == guest.pk
                            )
                            assigned_counts[target_plan.pk] += 1
                        if any(
                            assigned_counts[plan.pk] > plan.planned_guest_count
                            for plan in plans
                        ):
                            error = _("Bir odadaki kayıtlı misafir sayısı planlanan kişi sayısından fazla.")
                    if error is None:
                        for guest, plan in proposed_assignments:
                            guest.room_plan = plan
                            guest.room = plan.room
                        Guest.objects.bulk_update(
                            [guest for guest, _plan in proposed_assignments],
                            ["room_plan", "room"],
                        )
            if error:
                messages.error(request, error)
            else:
                messages.success(request, _("Kayıtlı misafirler oda planlarına bağlandı."))
            return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')

        if request.POST.get("action") == "save_room_distribution":
            error = None
            with transaction.atomic():
                reservation = get_object_or_404(
                    Reservation.objects.select_for_update(), pk=pk,
                )
                plans = list(
                    ReservationRoomPlan.objects.select_for_update()
                    .filter(reservation=reservation).order_by("position")
                )
                submitted_ids = request.POST.getlist("plan_id")
                submitted_counts = request.POST.getlist("planned_guest_count")
                expected_ids = [str(plan.pk) for plan in plans]
                if (
                    reservation.room_count < 2
                    or reservation.status not in (
                        Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                    )
                    or len(plans) != reservation.room_count
                    or submitted_ids != expected_ids
                    or len(submitted_counts) != len(plans)
                ):
                    error = _("Oda dağılımı değişti; sayfayı yenileyip yeniden deneyin.")
                else:
                    counts = []
                    for value in submitted_counts:
                        if not value.isascii() or not value.isdecimal() or len(value) > 5:
                            error = _("Her oda için geçerli bir kişi sayısı girin.")
                            break
                        count = int(value)
                        if count > 65535:
                            error = _("Kişi sayısı izin verilen sınırı aşıyor.")
                            break
                        counts.append(count)
                    if error is None and sum(counts) != reservation.guest_count:
                        error = _("Oda kişi sayılarının toplamı rezervasyondaki kişi sayısına eşit olmalı.")
                    assigned_room_ids = {room.pk for room in reservation.assigned_rooms}
                    planned_room_ids = {plan.room_id for plan in plans if plan.room_id}
                    if error is None and not assigned_room_ids.issubset(planned_room_ids):
                        error = _("Oda atamaları değişmiş; sayfayı yenileyip yeniden deneyin.")
                    guest_room_ids = set(
                        Guest.objects.filter(
                            reservation=reservation, room__isnull=False,
                        ).values_list("room_id", flat=True)
                    )
                    if error is None and not guest_room_ids.issubset(planned_room_ids):
                        error = _("Kayıtlı misafirlerin oda atamaları rezervasyon planıyla eşleşmiyor.")
                    if error is None:
                        if any(
                            _room_plan_guest_queryset(plan).count() > count
                            for plan, count in zip(plans, counts)
                        ):
                            error = _("Bir odadaki kayıtlı misafir sayısı planlanan kişi sayısından fazla.")
                    if error is None and any(
                        plan.guest_drafts.filter(slot_number__gt=count).exists()
                        for plan, count in zip(plans, counts)
                    ):
                        error = _("Bilgi girilmiş müşteri satırları oda dağılımı azaltılmadan önce kaldırılmalıdır.")
                    if error is None:
                        for plan, count in zip(plans, counts):
                            plan.planned_guest_count = count
                        ReservationRoomPlan.objects.bulk_update(
                            plans, ["planned_guest_count"],
                        )
            if error:
                messages.error(request, error)
            else:
                messages.success(request, _("Oda başına kişi dağılımı kaydedildi."))
            return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')

        status_form = ReservationStatusForm(request.POST)
        if status_form.is_valid():
            with transaction.atomic():
                lock_business_day()
                reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
                selected = status_form.cleaned_data["booking_status"]
                if reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CANCELLED):
                    status_form.add_error("booking_status", _("Yalnızca bekleyen veya iptal edilmiş rezervasyonların durumu değiştirilebilir."))
                elif selected == Reservation.BookingStatus.CANCELLED and reservation.payments.exists():
                    status_form.add_error("booking_status", _("Ödemesi bulunan rezervasyon iptal edilemez."))
                elif selected == Reservation.BookingStatus.CANCELLED and reservation.room_plans.filter(status__isnull=False).exists():
                    status_form.add_error("booking_status", _("Oda bazlı giriş veya çıkışı bulunan rezervasyon topluca iptal edilemez."))
                else:
                    reservation.booking_status = selected
                    reservation.status = (
                        Reservation.Status.CANCELLED
                        if selected == Reservation.BookingStatus.CANCELLED
                        else Reservation.Status.RESERVED
                    )
                    reservation.save(update_fields=["booking_status", "status"])
                    messages.success(request, _("Rezervasyon durumu kaydedildi."))
                    target = reverse("reservation_screen", args=[pk])
                    return redirect(f"{target}?modal=1" if modal else target)
    else:
        initial_status = reservation.booking_status
        if reservation.status == Reservation.Status.CANCELLED:
            initial_status = Reservation.BookingStatus.CANCELLED
        status_form = ReservationStatusForm(initial={"booking_status": initial_status})
        if not initial_status:
            status_form.fields["booking_status"].choices = [("", "—"), *Reservation.BookingStatus.choices]
    form = ReservationEntryForm(instance=reservation, business_date=current_business_day().date)
    if reservation.status != Reservation.Status.RESERVED:
        for field in form.fields.values():
            field.disabled = True
    if reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CANCELLED):
        status_form.fields["booking_status"].disabled = True
    return render(request, "hotel/reservation_form.html", {
        "form": form, "reservation": reservation, "status_form": status_form, "modal": modal,
        "booking_cancelled": (
            reservation.status == Reservation.Status.CANCELLED
            or reservation.booking_status == Reservation.BookingStatus.CANCELLED
        ),
        **_reservation_customer_context(reservation),
        "room_type_plan_rows": _room_type_plan_context(reservation),
        "room_type_choices": _reservation_room_type_choices(),
        "currency_choices": CURRENCY_CHOICES,
        "channel_room_type_choices": _channel_room_type_choices(reservation),
        "room_type_plans_readonly": reservation.status != Reservation.Status.RESERVED,
        **_room_mapping_context(reservation),
        **_room_options_context(reservation),
    })


@login_required
@require_POST
def reservation_guest_slot_add(request, pk, room_plan_id=None):
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
            messages.error(request, _("Bu rezervasyona yeni kişi eklenemez."))
            return redirect("room_folio", pk=pk)

        if room_plan_id is not None:
            plan = get_object_or_404(
                ReservationRoomPlan.objects.select_for_update(),
                pk=room_plan_id, reservation=reservation,
            )
            if reservation.room_count > 1 and not reservation.has_complete_room_guest_distribution:
                messages.error(request, _("Önce oda kişi dağılımını tamamlayın."))
                return redirect("room_folio", pk=pk)
        else:
            if reservation.room_count > 1:
                messages.error(request, _("Yeni kişiyi eklemek için oda folyosunu açın."))
                return redirect("room_folio", pk=pk)
            plan = ReservationRoomPlan.objects.select_for_update().filter(
                reservation=reservation,
            ).order_by("position").first()

        if plan is None:
            messages.error(request, _("Kişi satırı için oda planı bulunamadı."))
            return redirect("room_folio", pk=pk)

        existing_guest_count = _room_plan_guest_queryset(plan).count()
        slot_number = max(existing_guest_count, plan.planned_guest_count or 0) + 1
        workday = lock_business_day()
        ReservationGuestDraft.objects.create(
            room_plan=plan,
            slot_number=slot_number,
            check_in_date=workday.date,
            check_out_date=plan.effective_check_out,
        )
        if plan.planned_guest_count is not None:
            plan.planned_guest_count += 1
            plan.save(update_fields=["planned_guest_count"])
        else:
            plan.planned_guest_count = reservation.guest_count + 1
            plan.save(update_fields=["planned_guest_count"])
        reservation.guest_count += 1
        reservation.save(update_fields=["guest_count"])

    if room_plan_id is not None:
        return redirect(f'{reverse("room_folio", args=[pk])}?room_plan={room_plan_id}')
    return redirect("room_folio", pk=pk)


@login_required
@require_POST
def reservation_room_guest_draft(request, pk, room_plan_id, slot_number):
    allowed_fields = {"first_name": 100, "last_name": 100, "vehicle_plate": 30}
    field = request.POST.get("field", "")
    value = request.POST.get("value", "").strip()
    expected = request.POST.get("expected", "")
    if field not in allowed_fields or len(value) > allowed_fields[field]:
        return JsonResponse({"error": _("Geçerli bir müşteri bilgisi girin.")}, status=400)
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        plan = get_object_or_404(
            ReservationRoomPlan.objects.select_for_update(), pk=room_plan_id, reservation=reservation,
        )
        if (
            reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
            or not reservation.has_complete_room_guest_distribution
            or slot_number <= _room_plan_guest_queryset(plan).count()
            or slot_number > plan.planned_guest_count
        ):
            return JsonResponse({"error": _("Bu müşteri satırı artık kullanılamıyor.")}, status=409)
        draft = plan.guest_drafts.filter(slot_number=slot_number).first()
        if (getattr(draft, field) if draft else "") != expected:
            return JsonResponse({"error": _("Bilgi başka bir işlemle değişti; sayfayı yenileyin.")}, status=409)
        if draft is None:
            draft = ReservationGuestDraft(
                room_plan=plan,
                slot_number=slot_number,
                check_in_date=current_business_day().date,
                check_out_date=plan.effective_check_out,
            )
        setattr(draft, field, value)
        if draft.first_name or draft.last_name or draft.vehicle_plate:
            draft.save()
        elif draft.pk:
            draft.delete()
    return JsonResponse({"value": value})


@login_required
@require_POST
def reservation_guest_field(request, pk, guest_pk):
    allowed_fields = {"first_name": 100, "last_name": 100, "vehicle_plate": 30}
    date_fields = {"check_in_date", "check_out_date"}
    field = request.POST.get("field", "")
    value = request.POST.get("value", "").strip()
    expected = request.POST.get("expected", "")
    if field in date_fields:
        try:
            parsed_value = date.fromisoformat(value) if value else None
            parsed_expected = date.fromisoformat(expected) if expected else None
        except ValueError:
            return JsonResponse({"error": _("Geçerli bir tarih seçin.")}, status=400)
    elif field not in allowed_fields or len(value) > allowed_fields.get(field, 0) or any(
        ord(char) < 32 or ord(char) == 127 for char in value
    ) or (field in ("first_name", "last_name") and not value):
        return JsonResponse({"error": _("Geçerli bir müşteri bilgisi girin.")}, status=400)
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
            return JsonResponse({"error": _("Bu müşteri kaydı düzenlenemez.")}, status=409)
        guest = get_object_or_404(
            Guest.objects.select_for_update(of=("self",)).select_related("customer"),
            pk=guest_pk, reservation=reservation,
        )
        if reservation.room_count != 1 and (
            not reservation.has_complete_room_guest_distribution
            or _room_plan_for_guest(reservation, guest) is None
        ):
            return JsonResponse({"error": _("Bu müşteri kaydı düzenlenemez.")}, status=409)
        current = getattr(guest, field)
        old_guest_name = f"{guest.first_name} {guest.last_name}".strip()
        if field in date_fields:
            if current != parsed_expected:
                return JsonResponse({"error": _("Bilgi başka bir işlemle değişti; sayfayı yenileyin.")}, status=409)
            if field == "check_out_date" and parsed_value and guest.check_in_date and parsed_value <= guest.check_in_date:
                return JsonResponse({"error": _("Check-out tarihi Check-in tarihinden sonra olmalıdır.")}, status=400)
            if field == "check_in_date" and parsed_value and guest.check_out_date and parsed_value >= guest.check_out_date:
                return JsonResponse({"error": _("Check-in tarihi Check-out tarihinden önce olmalıdır.")}, status=400)
            setattr(guest, field, parsed_value)
            guest.save(update_fields=[field])
            return JsonResponse({"value": parsed_value.isoformat() if parsed_value else ""})
        if field == "vehicle_plate" and current is None:
            current = guest.customer.vehicle_plate if guest.customer_id else ""
        if current != expected:
            return JsonResponse({"error": _("Bilgi başka bir işlemle değişti; sayfayı yenileyin.")}, status=409)
        setattr(guest, field, value)
        guest.save(update_fields=[field])
        if field in ("first_name", "last_name") and current != value:
            _log_reservation_activity(
                reservation=reservation,
                user=request.user,
                activity_code="guest_name_changed",
                description=_("Oda müşteri ismi değiştirildi."),
                room=guest.room or reservation.room,
                old_value=old_guest_name,
                new_value=f"{guest.first_name} {guest.last_name}".strip(),
            )
    return JsonResponse({"value": value})

@login_required
@require_POST
def reservation_guest_customer(request, pk, guest_pk):
    customer_id = request.POST.get("customer", "")
    if not customer_id.isascii() or not customer_id.isdecimal() or len(customer_id) > 18:
        return JsonResponse({"error": _("Kayıtlı müşteri seçin.")}, status=400)
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if reservation.status not in (
            Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
        ):
            return JsonResponse({"error": _("Bu müşteri kaydı düzenlenemez.")}, status=409)
        guest = get_object_or_404(
            Guest.objects.select_for_update(of=("self",)), pk=guest_pk, reservation=reservation,
        )
        if reservation.room_count != 1 and (
            not reservation.has_complete_room_guest_distribution
            or _room_plan_for_guest(reservation, guest) is None
        ):
            return JsonResponse({"error": _("Bu müşteri kaydı düzenlenemez.")}, status=409)
        customer = get_object_or_404(Customer, pk=customer_id)
        guest.customer = customer
        for field in CUSTOMER_GUEST_FIELDS:
            setattr(guest, field, getattr(customer, field))
        guest.vehicle_plate = customer.vehicle_plate
        guest.citizenship = Guest.Citizenship.TURKISH if customer.nationality == "TC" else Guest.Citizenship.FOREIGN
        try:
            guest.full_clean()
        except ValidationError:
            return JsonResponse({
                "error": _("Müşteri kaydında konaklama için zorunlu bilgiler eksik."),
            }, status=400)
        guest.save(update_fields=["customer", *CUSTOMER_GUEST_FIELDS, "vehicle_plate", "citizenship"])
    return JsonResponse({
        "redirect_url": f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers',
    })


@login_required
@require_POST
def reservation_guest_slot_customer(request, pk, slot_number, room_plan_id=None):
    customer_id = request.POST.get("customer", "")
    if not customer_id.isascii() or not customer_id.isdecimal() or len(customer_id) > 18:
        return JsonResponse({"error": _("Kayıtlı müşteri seçin.")}, status=400)
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
            return JsonResponse({"error": _("Bu müşteri satırı kaldırılamaz.")}, status=409)
        room_plan = None
        if room_plan_id is None:
            if (
                reservation.room_count != 1
                or slot_number < 1
                or slot_number > reservation.guest_count
            ):
                return JsonResponse({"error": _("Bu müşteri satırı kaldırılamaz.")}, status=409)
            guest_count = reservation.guests.count()
            room = reservation.room
        else:
            room_plan = get_object_or_404(
                ReservationRoomPlan.objects.select_for_update(),
                pk=room_plan_id, reservation=reservation,
            )
            if (
                not reservation.has_complete_room_guest_distribution
                or slot_number < 1
                or slot_number > room_plan.planned_guest_count
            ):
                return JsonResponse({"error": _("Bu müşteri satırı kaldırılamaz.")}, status=409)
            guest_count = _room_plan_guest_queryset(room_plan).count()
            room = room_plan.room
        if slot_number != guest_count + 1:
            return JsonResponse({"error": _("Yalnızca ilk boş müşteri satırı kullanılabilir.")}, status=409)
        if room_plan is None:
            room_plan = reservation.room_plans.select_for_update().order_by("position").first()
        draft = (
            room_plan.guest_drafts.select_for_update().filter(slot_number=slot_number).first()
            if room_plan else None
        )
        customer = get_object_or_404(Customer, pk=customer_id)
        if _customer_is_staying_in_another_room(customer, room):
            return JsonResponse({"error": _("Bu misafir şu anda başka bir odada konaklıyor; aynı misafir başka odaya eklenemez.")}, status=409)
        guest = Guest(
            reservation=reservation,
            customer=customer,
            room=room,
            room_plan=room_plan,
            vehicle_plate=customer.vehicle_plate,
            citizenship=Guest.Citizenship.TURKISH if customer.nationality == "TC" else Guest.Citizenship.FOREIGN,
            check_in_date=(
                draft.check_in_date if draft and draft.check_in_date
                else lock_business_day().date
            ),
            check_out_date=(
                draft.check_out_date if draft and draft.check_out_date
                else room_plan.effective_check_out if room_plan else reservation.check_out
            ),
            **{field: getattr(customer, field) for field in CUSTOMER_GUEST_FIELDS},
        )
        try:
            guest.full_clean()
        except ValidationError:
            return JsonResponse({
                "error": _("Müşteri kaydında konaklama için zorunlu bilgiler eksik."),
            }, status=400)
        guest.save()
        if draft:
            draft.delete()
    return JsonResponse({
        "redirect_url": f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers',
    })


@login_required
@require_POST
def reservation_guest_remove(request, pk, guest_pk):
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        guest = get_object_or_404(
            Guest.objects.select_for_update(of=("self",)),
            pk=guest_pk, reservation=reservation,
        )
        room_plan = _room_plan_for_guest(reservation, guest)
        if reservation.room_count != 1 and (
            not reservation.has_complete_room_guest_distribution
            or room_plan is None
        ):
            messages.error(request, _("Bu müşteri kaydı düzenlenemez."))
        elif (
            reservation.status != Reservation.Status.RESERVED
            or reservation.guest_count <= 1
        ):
            messages.error(request, _("Bu misafir rezervasyondan kaldırılamaz."))
        else:
            first_name, last_name = guest.first_name, guest.last_name
            if room_plan:
                room_plan.planned_guest_count -= 1
                room_plan.save(update_fields=["planned_guest_count"])
                _shift_room_guest_drafts(room_plan, 0)
            guest.delete()
            reservation.guest_count -= 1
            reservation.save(update_fields=["guest_count"])
            messages.success(
                request,
                _("%(first_name)s %(last_name)s rezervasyon satırından kaldırıldı; müşteri profili korundu.") % {
                    "first_name": first_name, "last_name": last_name,
                },
            )
    return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')


@login_required
@require_POST
def reservation_guest_slot_remove(request, pk, row_number, room_plan_id=None):
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if room_plan_id is not None:
            room_plan = get_object_or_404(
                ReservationRoomPlan.objects.select_for_update(),
                pk=room_plan_id, reservation=reservation,
            )
            guest_count = _room_plan_guest_queryset(room_plan).count()
            valid = (
                reservation.room_count > 1
                and reservation.has_complete_room_guest_distribution
                and reservation.status in (
                    Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                )
                and row_number > guest_count
                and row_number <= room_plan.planned_guest_count
                and reservation.guest_count > 1
            )
            if not valid:
                messages.error(request, _("Bu müşteri satırı kaldırılamaz."))
            else:
                _shift_room_guest_drafts(room_plan, row_number)
                room_plan.planned_guest_count -= 1
                room_plan.save(update_fields=["planned_guest_count"])
                reservation.guest_count -= 1
                reservation.save(update_fields=["guest_count"])
                messages.success(request, _("Boş müşteri satırı kaldırıldı."))
        elif (
            reservation.room_count != 1
            or reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
            or row_number < 1
            or reservation.guest_count <= 1
            or row_number > reservation.guest_count
        ):
            messages.error(request, _("Bu müşteri satırı kaldırılamaz."))
        else:
            guest_count = reservation.guests.count()
            if row_number <= guest_count or guest_count >= reservation.guest_count:
                messages.error(request, _("Kayıtlı müşteri satırı silinemez."))
            else:
                room_plan = reservation.room_plans.order_by("position").first()
                if room_plan:
                    _shift_room_guest_drafts(room_plan, row_number)
                reservation.guest_count -= 1
                reservation.save(update_fields=["guest_count"])
                messages.success(request, _("Boş müşteri satırı kaldırıldı."))
    return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')


def _shift_room_guest_drafts(plan, removed_slot):
    if removed_slot:
        plan.guest_drafts.filter(slot_number=removed_slot).delete()
    for draft in plan.guest_drafts.filter(slot_number__gt=removed_slot).order_by("slot_number"):
        draft.slot_number -= 1
        draft.save(update_fields=["slot_number"])


@login_required
def reservation_detail(request, pk):
    get_object_or_404(Reservation, pk=pk)
    return redirect("reservation_screen", pk=pk)


def folio_movements(reservation):
    payments = list(reservation.payments.select_related("room_plan__room"))
    postings = list(reservation.audit_postings.select_related("room_plan__room"))
    manual_postings = list(reservation.manual_postings.select_related("room_plan__room"))
    movements = [
        {"kind": "payment", "date": payment.business_date, "timestamp": payment.created_at,
         "payment": payment, "room_plan": payment.room_plan}
        for payment in payments
    ] + [
        {"kind": "posting", "date": posting.audit.date, "timestamp": posting.audit.completed_at,
         "posting": posting, "room_plan": posting.room_plan}
        for posting in postings
    ] + [
        {"kind": "manual", "date": posting.business_date, "timestamp": posting.created_at,
         "posting": posting, "room_plan": posting.room_plan}
        for posting in manual_postings
    ]
    movements.sort(key=lambda row: (row["date"], row["timestamp"]), reverse=True)
    return payments, postings, manual_postings, movements


@login_required
@require_GET
def registration_card(request, pk, room_id=None):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "guests__customer", "additional_room_assignments__room",
        ), pk=pk,
    )
    if reservation.room_count == 1:
        if room_id is not None and room_id != reservation.room_id:
            raise Http404
        card_room = reservation.room
        if reservation.status == Reservation.Status.CHECKED_IN and card_room:
            # Show everyone physically staying in this room, including a guest
            # transferred here from another reservation.
            guests = list(Guest.objects.filter(
                room=card_room,
                reservation__status=Reservation.Status.CHECKED_IN,
            ).select_related("customer").order_by("created_at", "pk"))
            owner_first = reservation.guest_first_name.strip()
            owner_last = reservation.guest_last_name.strip()
            owner_guest = next((
                guest for guest in guests
                if guest.first_name.strip().casefold() == owner_first.casefold()
                and guest.last_name.strip().casefold() == owner_last.casefold()
            ), None)
            if owner_guest:
                guest_rows = [owner_guest, *(
                    guest for guest in guests if guest.pk != owner_guest.pk
                )]
            else:
                guest_rows = [None, *guests]
            lead_guest = owner_guest
            guest_count = len(guest_rows)
        else:
            guests = list(reservation.guests.all())
            guest_rows = guests if guests else [None]
            guest_rows += [None] * max(0, reservation.guest_count - len(guest_rows))
            lead_guest = guests[0] if guests else None
            guest_count = reservation.guest_count
    else:
        guests = registration_card_room_guests(reservation, room_id)
        if guests is None:
            raise Http404
        card_room = next(room for room in reservation.assigned_rooms if room.pk == room_id)
        guest_rows = guests
        lead_guest = guests[0] if guests else None
        guest_count = len(guests)
    context = {
        "reservation": reservation,
        "guest_rows": guest_rows,
        "lead_guest": lead_guest,
        "card_room": card_room,
        "guest_count": guest_count,
        "printed_at": timezone.localtime(),
    }
    if request.GET.get("format") == "pdf":
        try:
            pdf = registration_card_pdf(context, request.user.get_username())
        except UnsupportedCardText:
            response = HttpResponse(
                _("PDF, bu formdaki bazı karakterleri desteklemiyor. Yazdır menüsünden PDF olarak kaydedin."),
                status=422, content_type="text/plain; charset=utf-8",
            )
        else:
            response = HttpResponse(pdf, content_type="application/pdf")
            response["Content-Disposition"] = f'attachment; filename="registration-card-{reservation.pk}.pdf"'
    else:
        response = render(request, "hotel/registration_card.html", context)
    patch_cache_control(response, private=True, no_store=True)
    return response


def master_folio_movements(reservation):
    """Return the MASTER folio and only movements explicitly transferred to it."""
    from .models import ReservationFolio, FolioMovementTransfer
    from .folio_services import master_folio_balance

    master_folio, _created = ReservationFolio.objects.get_or_create(
        reservation=reservation,
        kind=ReservationFolio.Kind.MASTER,
        defaults={"room_plan": None, "agency": reservation.agency},
    )
    transfers = list(
        FolioMovementTransfer.objects.filter(master_folio=master_folio)
        .select_related("payment__created_by", "manual_posting__created_by",
                        "audit_posting__audit__completed_by", "source_room_plan__room")
    )
    movements = []
    for transfer in transfers:
        if transfer.payment_id:
            item = transfer.payment
            movements.append({"kind": "payment", "payment": item,
                              "date": item.created_at.date(), "timestamp": item.created_at})
        elif transfer.manual_posting_id:
            item = transfer.manual_posting
            movements.append({"kind": "manual", "posting": item,
                              "date": item.created_at.date(), "timestamp": item.created_at})
        elif transfer.audit_posting_id:
            item = transfer.audit_posting
            movements.append({"kind": "posting", "posting": item,
                              "date": item.audit.date, "timestamp": item.audit.completed_at})
    movements.sort(key=lambda row: (row["timestamp"], row["kind"]))
    return master_folio, movements, master_folio_balance(master_folio)


@login_required
@xframe_options_sameorigin
@require_GET
def folio_preview(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "guests", "payments__created_by", "audit_postings__audit__completed_by",
            "manual_postings__created_by", "additional_room_assignments__room",
        ), pk=pk,
    )
    is_master_folio = request.GET.get("folio") == "master" and reservation.room_count > 1
    if is_master_folio:
        _master_folio, movements, balance = master_folio_movements(reservation)
        payments = [row["payment"] for row in movements if row["kind"] == "payment"]
        postings = [row["posting"] for row in movements if row["kind"] == "posting"]
        manual_postings = [row["posting"] for row in movements if row["kind"] == "manual"]
        folio_guests = reservation.guests.all()
    else:
        payments, postings, manual_postings, movements = folio_movements(reservation)
    selected_plan = None
    plan_value = request.GET.get("room_plan", "")
    if plan_value and not is_master_folio:
        if not plan_value.isascii() or not plan_value.isdecimal() or len(plan_value) > 18:
            raise Http404
        selected_plan = get_object_or_404(reservation.room_plans.select_related("room"), pk=int(plan_value))
        payments = [payment for payment in payments if payment.room_plan_id == selected_plan.pk]
        postings = [posting for posting in postings if posting.room_plan_id == selected_plan.pk]
        manual_postings = [posting for posting in manual_postings if posting.room_plan_id == selected_plan.pk]
        movements = [row for row in movements if row["room_plan"] and row["room_plan"].pk == selected_plan.pk]
        balance = room_plan_balance(selected_plan)
        folio_guests = reservation.guests.filter(room_plan=selected_plan).select_related("customer")
    elif not is_master_folio:
        balance = reservation_balance(reservation)
        folio_guests = reservation.guests.all()
    preview_folio = (
        reservation.folios.filter(kind="master").first() if is_master_folio else
        selected_plan.folios.filter(kind="room").first() if selected_plan else
        reservation.folios.filter(kind="room").first()
    )
    return render(request, "hotel/folio_preview.html", {
        "reservation": reservation,
        "selected_plan": selected_plan,
        "is_master_folio": is_master_folio,
        "folio_number": preview_folio.folio_number if preview_folio else "",
        "folio_guests": folio_guests,
        "movements": reversed(movements),
        "payment_total": sum((payment.total_try for payment in payments), Decimal("0")),
        "posting_total": sum((posting.total_try for posting in postings + manual_postings), Decimal("0")),
        "balance": balance,
        "modal": request.GET.get("modal") == "1",
    })


@login_required
@xframe_options_sameorigin
@require_http_methods(["GET", "POST"])
@_log_view_exceptions
def room_folio(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "guests", "payments__created_by", "audit_postings__audit", "manual_postings",
            "additional_room_assignments__room",
        ), pk=pk,
    )
    if request.method == "POST" and request.POST.get("action") == "customer_checkout":
        guest_value = request.POST.get("guest_id", "")
        if not guest_value.isascii() or not guest_value.isdecimal():
            messages.error(request, _("Önce çıkış yapılacak misafiri seçin."))
            return redirect("room_folio", pk=pk)
        with transaction.atomic():
            locked_reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            guest = get_object_or_404(Guest.objects.select_for_update(), pk=int(guest_value), reservation=locked_reservation)
            if guest.checked_out_at:
                messages.info(request, _("Bu misafirin çıkışı daha önce kaydedilmiş."))
            elif locked_reservation.status != Reservation.Status.CHECKED_IN:
                messages.error(request, _("Müşteri Checkout yalnızca check-in yapılmış rezervasyonda kullanılabilir."))
            else:
                workday = lock_business_day()
                guest.check_out_date = workday.date
                guest.checked_out_at = timezone.now()
                guest.save(update_fields=["check_out_date", "checked_out_at"])
                messages.success(request, _("%(name)s için Müşteri Checkout kaydedildi.") % {"name": guest.first_name + " " + guest.last_name})
        return redirect(f"{reverse('room_folio', args=[pk])}?{request.GET.urlencode()}" if request.GET else reverse("room_folio", args=[pk]))
    if request.method == "POST" and request.POST.get("action") == "save_reservation_description":
        if reservation.status == Reservation.Status.CANCELLED:
            return JsonResponse({"ok": False, "error": _("İptal edilmiş rezervasyon düzenlenemez.")}, status=400)
        description = request.POST.get("reservation_description", "")
        if len(description) > 10000:
            return JsonResponse({"ok": False, "error": _("Açıklama en fazla 10.000 karakter olabilir.")}, status=400)
        Reservation.objects.filter(pk=reservation.pk).update(reservation_description=description)
        return JsonResponse({"ok": True})
    payments, postings, manual_postings, movements = folio_movements(reservation)
    selected_plan = None
    shared_folio = request.GET.get("folio") == "shared" and reservation.room_count > 1
    master_folio_selected = request.GET.get("folio") == "master"
    master_folio = reservation.folios.filter(kind=ReservationFolio.Kind.MASTER).first()
    master_transfers = []
    plan_value = request.GET.get("room_plan", "")
    if plan_value:
        if not plan_value.isascii() or not plan_value.isdecimal() or len(plan_value) > 18:
            raise Http404
        selected_plan = get_object_or_404(
            reservation.room_plans.select_related("room"), pk=int(plan_value),
        )
        shared_folio = False
        master_folio_selected = False
    if master_folio_selected:
        from .folio_services import master_folio_balance
        master_folio, movements, balance = master_folio_movements(reservation)
        master_transfers = []
        payments = []
        postings = []
        manual_postings = []
        payment_total = sum((-row["payment"].total_try for row in movements if row["kind"] == "payment"), Decimal("0"))
        posting_total = sum((row["posting"].total_try for row in movements if row["kind"] != "payment"), Decimal("0"))
    scope_active = selected_plan is not None or shared_folio or master_folio_selected
    type_plans = list(reservation.room_type_plans.order_by("position"))
    displayed_price = None
    displayed_currency = None
    if not scope_active or (selected_plan and not type_plans):
        displayed_price, displayed_currency = reservation.price, reservation.currency
    elif selected_plan:
        selected_type_plan = next(
            (plan for plan in type_plans if plan.pk == selected_plan.room_type_plan_id), None,
        )
        if selected_type_plan is None and len(type_plans) == 1:
            selected_type_plan = type_plans[0]
        if selected_type_plan:
            displayed_price, displayed_currency = selected_type_plan.price, selected_type_plan.currency
    if master_folio_selected:
        # MASTER is a collection folio, never a room or accommodation-rate source.
        displayed_price = Decimal("0.00")
        displayed_currency = reservation.currency
    if scope_active and not master_folio_selected:
        plan_id = selected_plan.pk if selected_plan else None
        payments = [payment for payment in payments if payment.room_plan_id == plan_id]
        postings = [posting for posting in postings if posting.room_plan_id == plan_id]
        manual_postings = [posting for posting in manual_postings if posting.room_plan_id == plan_id]
        movements = [
            row for row in movements
            if (row["room_plan"].pk if row["room_plan"] else None) == plan_id
        ]
    if not master_folio_selected:
        balance = (
            room_plan_balance(selected_plan) if selected_plan else
            unassigned_reservation_balance(reservation) if shared_folio else
            reservation_balance(reservation)
        )
    room_value = request.GET.get("room", "")
    room_id = int(room_value) if room_value.isascii() and room_value.isdecimal() and len(room_value) <= 18 else None
    selected_room = selected_plan.room if selected_plan else None
    if room_id:
        selected_room = get_object_or_404(Room, pk=room_id)
        if (
            selected_room not in reservation.assigned_rooms
            and not reservation.guests.filter(room=selected_room).exists()
        ):
            raise Http404(_("Bu oda rezervasyona ait değil."))
    # Sum every occupied night using its own daily rate. Posted nights use
    # the exact TL amount recorded by night audit; unposted nights use the
    # applicable TCMB buying rate (with the reservation rate as fallback).
    daily_rows = _room_daily_price_rows(reservation)["room_daily_price_rows"]
    if selected_plan:
        daily_rows = [row for row in daily_rows if row["room_plan_id"] == selected_plan.pk]
    elif selected_room:
        daily_rows = [row for row in daily_rows if row["room_number"] == selected_room.number]
    if not daily_rows and reservation.room_count == 1:
        legacy_rates = {
            rate.service_date: rate
            for rate in reservation.nightly_rates.filter(room_type_plan__isnull=True)
        }
        daily_rows = []
        for offset in range(max((reservation.check_out - reservation.check_in).days, 0)):
            service_date = reservation.check_in + timedelta(days=offset)
            rate = legacy_rates.get(service_date)
            daily_rows.append({
                "room_plan_id": None,
                "service_date": service_date,
                "amount": rate.amount if rate else reservation.price,
                "currency_code": (rate.currency if rate and rate.currency else reservation.currency),
                "room_number": reservation.room.number if reservation.room else "",
            })
    audit_postings_by_day = {
        (posting.room_plan_id, posting.audit.date): posting
        for posting in reservation.audit_postings.select_related("audit")
    }
    total_revenue_try = Decimal("0")
    total_revenue_eur = Decimal("0")
    revenue_complete = bool(daily_rows)
    rate_cache = {}

    def folio_rate(currency_code, service_date):
        if currency_code == "TRY":
            return Decimal("1")
        cache_key = (currency_code, service_date)
        if cache_key not in rate_cache:
            # Folyo ekranı açılırken her konaklama günü için TCMB arşivine
            # ayrı HTTPS isteği göndermek web worker'ını bloke edebiliyor.
            # Ekran toplamlarında TCMB'nin güncel döviz alış kurunu kullan;
            # TCMB erişilemiyorsa rezervasyonda kayıtlı kuru koru.
            try:
                rate_cache[cache_key] = get_tcmb_rate(currency_code)[0]
            except TCMBRateUnavailable:
                rate_cache[cache_key] = (
                    reservation.exchange_rate
                    if currency_code == reservation.currency and reservation.exchange_rate
                    else None
                )
        return rate_cache[cache_key]

    for daily_row in daily_rows:
        amount = daily_row["amount"]
        if amount is None:
            revenue_complete = False
            continue
        service_date = daily_row["service_date"]
        currency_code = daily_row["currency_code"]
        posting = audit_postings_by_day.get((daily_row["room_plan_id"], service_date))
        if posting:
            actual_amount = posting.amount
            actual_currency = posting.currency
            amount_try = posting.total_try
        else:
            actual_amount = amount
            actual_currency = currency_code
            currency_rate = folio_rate(actual_currency, service_date)
            if currency_rate is None:
                revenue_complete = False
                continue
            amount_try = actual_amount * currency_rate
        total_revenue_try += amount_try
        if actual_currency == "EUR":
            total_revenue_eur += actual_amount
        else:
            eur_rate = folio_rate("EUR", service_date)
            if eur_rate is None or eur_rate <= 0:
                revenue_complete = False
                continue
            total_revenue_eur += amount_try / eur_rate
    if not revenue_complete:
        total_revenue_try = None
        total_revenue_eur = None
    else:
        total_revenue_try = total_revenue_try.quantize(Decimal("0.01"))
        total_revenue_eur = total_revenue_eur.quantize(Decimal("0.01"))
    reservation_has_guest_records = reservation.guests.exists()
    guest_queryset = reservation.guests.filter(checked_out_at__isnull=True)
    if selected_room:
        # A room-scoped folio must show only active guests belonging to this
        # reservation and room. Never re-introduce checked-out guests here.
        guest_queryset = _unique_active_room_guests(
            Guest.objects.filter(
                reservation_id=reservation.pk,
                reservation__status=Reservation.Status.CHECKED_IN,
            ).filter(
                Q(room_id=selected_room.pk) | Q(room_plan__room_id=selected_room.pk),
                checked_out_at__isnull=True,
            ).select_related("customer").order_by("created_at", "pk")
        )
    elif selected_plan:
        guest_filter = Q(room_plan=selected_plan)
        if selected_plan.room_id:
            guest_filter |= Q(room_plan__isnull=True, room_id=selected_plan.room_id)
        guest_queryset = guest_queryset.filter(guest_filter)
    saved_guests = list(guest_queryset)
    draft_queryset = ReservationGuestDraft.objects.none()
    if selected_plan:
        draft_queryset = selected_plan.guest_drafts.all()
    elif reservation.room_count == 1:
        single_plan = reservation.room_plans.order_by("position").first()
        if single_plan:
            draft_queryset = single_plan.guest_drafts.all()
    guest_drafts_by_slot = {draft.slot_number: draft for draft in draft_queryset}
    guest_rows = list(saved_guests)
    owner_added_to_room = False
    if selected_room and reservation.status == Reservation.Status.CHECKED_IN:
        owner_first = reservation.guest_first_name.strip()
        owner_last = reservation.guest_last_name.strip()
        owner_is_listed = any(
            guest.first_name.strip().casefold() == owner_first.casefold()
            and guest.last_name.strip().casefold() == owner_last.casefold()
            for guest in saved_guests
        ) if owner_first or owner_last else False
        if (
            (owner_first or owner_last)
            and reservation.guest_name.strip().casefold() != "oda blokaj"
            # Reservation holder/group labels are never extra guests
            # when any real Guest record exists in this reservation, including
            # when the selected room has no guest assigned yet.
            and not reservation_has_guest_records
        ):
            guest_rows.insert(0, {
                "pk": None,
                "first_name": reservation.guest_first_name,
                "last_name": reservation.guest_last_name,
            })
            owner_added_to_room = True
    if not guest_rows and not scope_active and not reservation_has_guest_records:
        owner_name = reservation.guest_name.strip()
        if owner_name and owner_name.casefold() != "oda blokaj":
            guest_rows.append({
                "pk": None,
                "first_name": reservation.guest_first_name,
                "last_name": reservation.guest_last_name,
            })
    selected_room_plan = selected_plan
    if selected_room and selected_room_plan is None:
        selected_room_plan = reservation.room_plans.filter(room=selected_room).first()
    if selected_room_plan is None and reservation.room_count == 1:
        selected_room_plan = reservation.room_plans.order_by("position").first()
    if selected_room_plan and selected_room_plan.planned_guest_count is not None:
        room_capacity = selected_room_plan.planned_guest_count
    elif selected_room and reservation.room_count == 1:
        # A single-room folio must honor the reservation's planned guest count,
        # even before any Guest identity records have been created.
        room_capacity = reservation.guest_count
    elif selected_room:
        room_capacity = len(saved_guests)
    else:
        room_capacity = reservation.guest_count
    if owner_added_to_room:
        room_capacity = max(room_capacity, len(guest_rows))
    guest_rows.extend(
        {
            "pk": None,
            "first_name": guest_drafts_by_slot.get(slot_number).first_name if guest_drafts_by_slot.get(slot_number) else "",
            "last_name": guest_drafts_by_slot.get(slot_number).last_name if guest_drafts_by_slot.get(slot_number) else "",
            "check_in_date": (
                guest_drafts_by_slot.get(slot_number).check_in_date
                if guest_drafts_by_slot.get(slot_number) and guest_drafts_by_slot.get(slot_number).check_in_date
                else selected_room_plan.check_in if selected_room_plan else reservation.check_in
            ),
            "check_out_date": (
                guest_drafts_by_slot.get(slot_number).check_out_date
                if guest_drafts_by_slot.get(slot_number) and guest_drafts_by_slot.get(slot_number).check_out_date
                else selected_room_plan.check_out if selected_room_plan else reservation.check_out
            ),
        }
        for slot_number in range(len(guest_rows) + 1, room_capacity + 1)
    )
    business_date = current_business_day().date
    price_form = FolioManualPriceForm(initial={
        "price": reservation.price if reservation.price > 0 else None,
        "currency": reservation.currency,
        "exchange_rate_type": reservation.exchange_rate_type,
        "fixed_rate": (
            reservation.exchange_rate
            if reservation.exchange_rate_type == Reservation.ExchangeRateType.FIXED
            else None
        ),
    })
    if request.method == "POST" and request.POST.get("action") == "set_manual_price":
        price_form = FolioManualPriceForm(request.POST)
        if price_form.is_valid():
            rate_type = price_form.cleaned_data["exchange_rate_type"]
            currency = price_form.cleaned_data["currency"]
            with transaction.atomic():
                day = lock_business_day()
                locked = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
                if locked.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
                    messages.error(request, _("Yalnızca aktif konaklamalara fiyat girilebilir."))
                    return redirect("room_folio", pk=pk)
                if scope_active or locked.room_type_plans.count() > 1:
                    messages.error(request, _("Birden fazla oda fiyatı bu ekrandan topluca değiştirilemez. Oda tipi fiyatlarını rezervasyon ekranından düzenleyin."))
                    return redirect("room_folio", pk=pk)
                if currency != locked.currency and (
                    locked.nightly_rates.exists() or locked.audit_postings.exists()
                ):
                    messages.error(request, _("Hareketi veya gecelik fiyatı bulunan konaklamanın dövizi değiştirilemez."))
                    return redirect("room_folio", pk=pk)
                rate = rate_date = None
                try:
                    if currency == "TRY":
                        rate = Decimal("1")
                    elif rate_type == Reservation.ExchangeRateType.ARRIVAL:
                        rate, rate_date = get_tcmb_rate_for_date(currency, locked.check_in)
                    elif rate_type == Reservation.ExchangeRateType.DAILY:
                        rate, rate_date = get_tcmb_rate_for_date(currency, day.date)
                    elif rate_type == Reservation.ExchangeRateType.FIXED:
                        rate = price_form.cleaned_data["fixed_rate"]
                        rate_date = day.date
                except TCMBRateUnavailable as error:
                    messages.error(request, str(error))
                    return redirect("room_folio", pk=pk)
                locked.price = price_form.cleaned_data["price"]
                locked.currency = currency
                locked.exchange_rate_type = rate_type
                locked.exchange_rate = rate
                locked.exchange_rate_date = rate_date
                locked.save(update_fields=[
                    "price", "currency", "exchange_rate_type",
                    "exchange_rate", "exchange_rate_date",
                ])
                posted_dates = set(locked.audit_postings.values_list("audit__date", flat=True))
                plans = list(locked.room_type_plans.order_by("position"))
                if plans:
                    for plan in plans:
                        if plan.currency != currency:
                            plan.nightly_rates.all().delete()
                        plan.price = locked.price
                        plan.currency = currency
                        plan.daily_rate_enabled = True
                        plan.save(update_fields=["price", "currency", "daily_rate_enabled"])
                        existing_dates = set(
                            plan.nightly_rates.values_list("service_date", flat=True)
                        )
                        ReservationNightlyRate.objects.bulk_create([
                            ReservationNightlyRate(
                                reservation=locked,
                                room_type_plan=plan,
                                service_date=service_date,
                                amount=plan.price,
                                currency=currency,
                            )
                            for offset in range((locked.check_out - locked.check_in).days)
                            if (service_date := locked.check_in + timedelta(days=offset))
                            not in existing_dates | posted_dates
                        ])
                else:
                    existing_dates = set(locked.nightly_rates.values_list("service_date", flat=True))
                    ReservationNightlyRate.objects.bulk_create([
                        ReservationNightlyRate(
                            reservation=locked, service_date=service_date,
                            amount=locked.price,
                        )
                        for offset in range((locked.check_out - locked.check_in).days)
                        if (service_date := locked.check_in + timedelta(days=offset))
                        not in existing_dates | posted_dates
                    ])
                messages.success(request, _("Gecelik fiyat ve kur bilgileri kaydedildi."))
            return redirect("room_folio", pk=pk)

    folio_form = None
    if (
        not scope_active
        and reservation.room_count == 1
        and reservation.status in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
    ):
        folio_form = FolioSaveForm(
            reservation=reservation, business_date=business_date,
            initial={"check_out": reservation.check_out, "room": reservation.room_id},
        )
    room_transfer_targets = []
    if (
        reservation.status == Reservation.Status.CHECKED_IN
        and not scope_active
        and not master_folio_selected
        and not shared_folio
    ):
        transfer_source_room = selected_room or reservation.room
        transfer_start = selected_room_plan.effective_check_in if selected_room_plan else reservation.check_in
        transfer_end = selected_room_plan.effective_check_out if selected_room_plan else reservation.check_out
        assigned_room_ids = {room.pk for room in reservation.assigned_rooms}
        if transfer_source_room:
            # Build one availability snapshot covering every room type.
            # free_rooms_for_stay() intentionally returns only the requested
            # rank, so calling it per type can still omit valid rooms when
            # several types share a rank or the inventory has mixed ranks.
            candidate_rooms = list(
                Room.objects.exclude(pk__in=assigned_room_ids).order_by("number")
            )
            candidate_room_types = sorted({room.room_type for room in candidate_rooms})
            available_room_numbers = set()
            # Evaluate each configured room type and merge the physical room
            # numbers. A single "lowest rank" request can hide inventory when
            # room-type labels/ranks are not normalized consistently.
            for candidate_type in candidate_room_types:
                inventory_availability = availability_options(
                    candidate_type,
                    transfer_start,
                    transfer_end,
                    ignore_reservation_id=reservation.pk,
                    include_tariffs=False,
                )
                available_room_numbers.update(
                    room_number
                    for option in inventory_availability["options"]
                    for room_number in option["room_numbers"]
                )
            room_transfer_targets = [
                room for room in candidate_rooms
                if room.number in available_room_numbers
            ]

    return render(request, "hotel/room_folio.html", {
        "modal": request.GET.get("modal") == "1",
        "reservation": reservation,
        "price_form": price_form,
        "can_edit_folio_price": not scope_active and len(type_plans) <= 1,
        "displayed_price": displayed_price,
        "displayed_currency": displayed_currency,
        "price_dialog_open": request.method == "POST" and request.POST.get("action") == "set_manual_price",
        "check_in_cancel_error": check_in_cancellation_error(reservation, business_date),
        "folio_form": folio_form,
        "balance": balance,
        "selected_plan": selected_plan, "selected_room_plan": selected_room_plan,
        "selected_room_next_guest_slot": (
            _room_plan_guest_queryset(selected_room_plan).count() + 1
            if selected_room_plan else guest_record_count + 1
        ),
        "shared_folio": shared_folio, "scope_active": scope_active,
        "master_folio_selected": master_folio_selected, "master_folio": master_folio,
        "room_folio_number": (
            selected_plan.folios.filter(kind="room").first().folio_number
            if selected_plan and selected_plan.folios.filter(kind="room").exists() else
            reservation.room_plans.first().folios.filter(kind="room").first().folio_number
            if reservation.room_plans.first() and reservation.room_plans.first().folios.filter(kind="room").exists() else
            f"{reservation.reservation_id}-01" if reservation.room_count == 1 and reservation.room_id else ""
        ),
        "folio_number": (
            master_folio.folio_number if master_folio_selected and master_folio else
            selected_plan.folios.filter(kind="room").first().folio_number
            if selected_plan and selected_plan.folios.filter(kind="room").exists() else
            f"{reservation.reservation_id}-01" if reservation.room_count == 1 and reservation.room_id else ""
        ),
        "folio_scope_query": (
            (f"room={selected_room.pk}&" if selected_room else "")
            + (f"room_plan={selected_plan.pk}&" if selected_plan else
               "folio=shared&" if shared_folio else "")
        ),
        "has_prepayment": bool(payments),
        "guest_rows": guest_rows,
        "guest_record_count": len(saved_guests),
        "room_transfer_targets": room_transfer_targets,
        "transfer_targets": (
            Reservation.objects.filter(
                status=Reservation.Status.CHECKED_IN,
                room__isnull=False,
            ).exclude(pk=reservation.pk).select_related("room").order_by("room__number", "pk")
            if reservation.status == Reservation.Status.CHECKED_IN and not scope_active and not master_folio_selected and not shared_folio
            else Reservation.objects.none()
        ),
        "guest_page": Paginator(saved_guests, max(len(saved_guests), 1)).get_page(1),
        "movement_page": Paginator(movements, max(len(movements), 1)).get_page(1),
        "payment_total": sum((payment.total_try for payment in payments), Decimal("0")),
        "posting_total": sum((posting.total_try for posting in postings + manual_postings), Decimal("0")),
        "room_balances": [
            {
                "plan": plan,
                "balance": room_plan_balance(plan),
                "folio_number": next(
                    (folio.folio_number for folio in plan.folios.all() if folio.kind == "room"),
                    "",
                ),
            }
            for plan in reservation.room_plans.select_related("room").prefetch_related("folios").order_by("position")
        ] if reservation.room_count > 1 else [],
        "unassigned_balance": (
            unassigned_reservation_balance(reservation) if reservation.room_count > 1 else None
        ),
    })


@login_required
@require_POST
def cancel_folio_movement(request, pk):
    """Cancel a payment or a manually entered posting on the room folio."""
    movement_type = request.POST.get("movement_type", "")
    movement_id = request.POST.get("movement_id", "")
    reason = request.POST.get("reason", "")
    allowed_reasons = {
        "wrong_room": _("Yanlış Oda"),
        "wrong_guest": _("Yanlış Müşteri"),
        "wrong_amount": _("Yanlış Miktar"),
        "wrong_account": _("Yanlış Hesap"),
        "other": _("Diğer"),
        "room_change": _("oda değişecek"),
    }
    if (
        not movement_id.isascii() or not movement_id.isdecimal()
        or reason not in allowed_reasons or movement_type not in {"payment", "manual"}
    ):
        messages.error(request, _("İptal bilgileri geçersiz. Kayıt silinmedi."))
        return redirect("room_folio", pk=pk)

    with transaction.atomic():
        reservation = get_object_or_404(
            Reservation.objects.select_for_update(), pk=pk,
        )
        if movement_type == "payment":
            movement = get_object_or_404(
                RoomPayment.objects.select_for_update(),
                pk=int(movement_id), reservation=reservation,
            )
            movement.delete()
            movement_label = _("Ödeme")
        else:
            movement = get_object_or_404(
                ManualPosting.objects.select_for_update(),
                pk=int(movement_id), reservation=reservation,
            )
            # A posting already transferred to MASTER is referenced by a
            # protected allocation and must not be removed from its source folio.
            if movement.folio_transfers.exists():
                messages.error(
                    request,
                    _("MASTER folyoya transfer edilmiş posting iptal edilemez."),
                )
                return redirect("room_folio", pk=pk)
            movement.delete()
            movement_label = _("Posting")

    messages.success(
        request,
        _("%(movement)s kaydı iptal edildi. İptal sebebi: %(reason)s") % {
            "movement": movement_label,
            "reason": allowed_reasons[reason],
        },
    )
    room_plan = request.POST.get("room_plan", "")
    if room_plan.isascii() and room_plan.isdecimal():
        return redirect(f"{reverse('room_folio', args=[pk])}?room_plan={int(room_plan)}")
    if request.POST.get("shared_folio") == "1":
        return redirect(f"{reverse('room_folio', args=[pk])}?folio=shared")
    return redirect("room_folio", pk=pk)




@login_required
@require_GET
def folio_search(request):
    """Show completed room folios by default; every row opens its invoice screen."""
    query = request.GET.get("q", "").strip()
    reservation_no = request.GET.get("reservation_no", "").strip()
    folio_no = request.GET.get("folio_no", "").strip()
    room_no = request.GET.get("room_no", "").strip()
    guest_name = request.GET.get("guest", "").strip()
    agency_name = request.GET.get("agency", "").strip()
    group_name = request.GET.get("group", "").strip()
    check_in_from = parse_date(request.GET.get("check_in_from", ""))
    check_in_to = parse_date(request.GET.get("check_in_to", ""))
    check_out_from = parse_date(request.GET.get("check_out_from", ""))
    check_out_to = parse_date(request.GET.get("check_out_to", ""))

    reservations = Reservation.objects.filter(
        Q(status=Reservation.Status.CHECKED_OUT)
        | Q(room_plans__status=Reservation.Status.CHECKED_OUT),
    ).distinct().select_related("room").prefetch_related(
        "room_plans__room", "additional_room_assignments__room", "folios",
    ).order_by("-checked_out_on", "-checked_out_at", "-created_at")

    rows = []
    for reservation in reservations:
        plans = [
            plan for plan in reservation.room_plans.all()
            if plan.room_id and plan.effective_status == Reservation.Status.CHECKED_OUT
        ]
        if plans:
            for plan in plans:
                folio = plan.folios.filter(kind=ReservationFolio.Kind.ROOM).first()
                rows.append({
                    "reservation": reservation, "reservation_no": reservation.reservation_id,
                    # The room-folio selector displays the reservation number with the
                    # room suffix when a single-room folio has no persisted folio row.
                    "folio_no": (
                        folio.folio_number if folio else
                        f"{reservation.reservation_id}-01" if reservation.room_count == 1 else ""
                    ), "room_no": plan.room.number,
                    "guest": reservation.guest_name or "—",
                    "agency": reservation.agency or reservation.get_source_display(),
                    "group": reservation.get_reservation_group_display() or "—",
                    "check_in": plan.effective_check_in, "check_out": plan.effective_check_out,
                    "currency": reservation.currency, "price": reservation.price,
                    "people": plan.planned_guest_count if plan.planned_guest_count is not None else reservation.guest_count,
                    "board": plan.effective_board or reservation.board or "—", "room_plan_id": plan.pk,
                })
        elif reservation.status == Reservation.Status.CHECKED_OUT:
            rooms = ([reservation.room] if reservation.room_id else [])
            rooms.extend(
                assignment.room for assignment in reservation.additional_room_assignments.all()
                if assignment.room_id
            )
            folio = reservation.folios.filter(
                kind=ReservationFolio.Kind.ROOM, room_plan__isnull=True,
            ).first()
            for room in rooms:
                rows.append({
                    "reservation": reservation, "reservation_no": reservation.reservation_id,
                    "folio_no": folio.folio_number if folio else "", "room_no": room.number,
                    "guest": reservation.guest_name or "—",
                    "agency": reservation.agency or reservation.get_source_display(),
                    "group": reservation.get_reservation_group_display() or "—",
                    "check_in": reservation.check_in, "check_out": reservation.check_out,
                    "currency": reservation.currency, "price": reservation.price,
                    "people": reservation.guest_count, "board": reservation.board or "—",
                    "room_plan_id": "",
                })

    def matches(row):
        if reservation_no and reservation_no.casefold() not in str(row["reservation_no"]).casefold():
            return False
        if folio_no and folio_no.casefold() not in row["folio_no"].casefold():
            return False
        if room_no and room_no.casefold() not in str(row["room_no"]).casefold():
            return False
        if guest_name and guest_name.casefold() not in row["guest"].casefold():
            return False
        if agency_name and agency_name.casefold() not in row["agency"].casefold():
            return False
        if group_name and group_name.casefold() not in row["group"].casefold():
            return False
        if check_in_from and row["check_in"] < check_in_from:
            return False
        if check_in_to and row["check_in"] > check_in_to:
            return False
        if check_out_from and row["check_out"] < check_out_from:
            return False
        if check_out_to and row["check_out"] > check_out_to:
            return False
        if query:
            searchable = " ".join(str(row[key]) for key in (
                "reservation_no", "folio_no", "room_no", "guest", "agency", "group",
            ))
            if query.casefold() not in searchable.casefold():
                return False
        return True

    rows = [row for row in rows if matches(row)]
    rows.sort(key=lambda row: (str(row["room_no"]).zfill(12), str(row["reservation_no"])))
    agency_choices = sorted(
        set(AGENCY_NAMES) | {
            value for value in Reservation.objects.exclude(agency="").values_list("agency", flat=True)
        },
        key=str.casefold,
    )
    for row in rows:
        row["invoice_url"] = (
            f"{reverse('room_invoice', args=[row['reservation'].pk])}"
            + (f"?room_plan={row['room_plan_id']}" if row["room_plan_id"] else "")
        )
    return render(request, "hotel/folio_search.html", {
        "rows": rows, "result_count": len(rows), "agency_choices": agency_choices,
        "filters": {
            "q": query, "reservation_no": reservation_no, "folio_no": folio_no,
            "room_no": room_no, "guest": guest_name, "agency": agency_name,
            "group": group_name,
            "check_in_from": request.GET.get("check_in_from", ""),
            "check_in_to": request.GET.get("check_in_to", ""),
            "check_out_from": request.GET.get("check_out_from", ""),
            "check_out_to": request.GET.get("check_out_to", ""),
        },
    })


@login_required
@require_GET
def invoice_search(request):
    """List checked-out reservations as awaiting invoice, with optional search."""
    query = request.GET.get("q", "").strip()
    reservations = Reservation.objects.filter(
        Q(status=Reservation.Status.CHECKED_OUT)
        | Q(room_plans__status=Reservation.Status.CHECKED_OUT),
    ).distinct().select_related("room").prefetch_related(
        "room_plans__room", "additional_room_assignments__room",
    )
    if query:
        reservations = reservations.filter(
            Q(reservation_id__icontains=query)
            | Q(guest_first_name__icontains=query)
            | Q(guest_last_name__icontains=query)
            | Q(agency__icontains=query)
            | Q(email__icontains=query)
            | Q(room__number__icontains=query)
            | Q(room_plans__room__number__icontains=query)
            | Q(additional_room_assignments__room__number__icontains=query)
        ).distinct()
    reservations = reservations.order_by("-checked_out_at", "-checked_out_on", "-created_at")
    return render(request, "hotel/invoice_search.html", {
        "query": query,
        "reservations": reservations,
        "result_count": reservations.count(),
    })


def room_invoice(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "guests__customer", "audit_postings__audit", "manual_postings", "payments",
            "additional_room_assignments__room",
        ),
        pk=pk,
    )
    guests = list(reservation.guests.all())
    is_master_folio = request.GET.get("folio") == "master" and reservation.room_count > 1
    invoice_folio = None
    invoice_plan_id = request.GET.get("room_plan", "")
    if is_master_folio:
        invoice_folio = reservation.folios.filter(kind="master").first()
        _master_folio, movements, _master_balance = master_folio_movements(reservation)
        invoice_payments = [row["payment"] for row in movements if row["kind"] == "payment"]
        audit_postings = [row["posting"] for row in movements if row["kind"] == "posting"]
        manual_postings = [row["posting"] for row in movements if row["kind"] == "manual"]
    else:
        if invoice_plan_id.isascii() and invoice_plan_id.isdecimal():
            invoice_folio = reservation.folios.filter(kind="room", room_plan_id=int(invoice_plan_id)).first()
        else:
            invoice_folio = reservation.folios.filter(kind="room").select_related("room_plan").first()
        invoice_payments, audit_postings, manual_postings, movements = folio_movements(reservation)
    guest_id = request.POST.get("bill_to_guest") if request.method == "POST" else request.GET.get("guest", "")
    selected_guest = next((guest for guest in guests if str(guest.pk) == str(guest_id)), None)
    if guest_id and selected_guest is None:
        raise Http404
    if not guest_id and guests:
        selected_guest = guests[0]
    customer = selected_guest.customer if selected_guest else None
    address = customer.residence_address if customer else (
        selected_guest.residence_address if selected_guest else ""
    )
    if customer:
        address = ", ".join(filter(None, (
            address, customer.district, customer.city, customer.residence_country,
        )))
    initial = {
        "bill_to_guest": str(selected_guest.pk) if selected_guest else "",
        "invoice_date": current_business_day().date,
        "agency": reservation.agency,
        "customer_name": (
            str(customer) if customer
            else f"{selected_guest.first_name} {selected_guest.last_name}".strip()
            if selected_guest
            else reservation.guest_name
        ),
        "tax_office": customer.tax_office if customer else "",
        "tax_number": customer.tax_number if customer else "",
        "address": address,
        "email": customer.email if customer else reservation.email,
        "layout": FolioInvoiceForm.Layout.INCOME_CUMULATIVE,
    }
    form = FolioInvoiceForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
        guests=guests,
    )
    if request.method == "POST":
        if request.POST.get("action") != "save_address":
            return HttpResponseNotAllowed(["GET", "POST"])
        if form.is_valid():
            guest = form.guests.get(form.cleaned_data["bill_to_guest"])
            if not guest:
                form.add_error("bill_to_guest", _("Adres kaydetmek için bir misafir seçin."))
            else:
                with transaction.atomic():
                    customer = guest.customer
                    if customer is None:
                        name = form.cleaned_data["customer_name"].strip().split(maxsplit=1)
                        customer = Customer(
                            first_name=name[0],
                            last_name=name[1] if len(name) > 1 else "",
                        )
                    customer.tax_office = form.cleaned_data["tax_office"]
                    customer.tax_number = form.cleaned_data["tax_number"]
                    customer.residence_address = form.cleaned_data["address"]
                    customer.email = form.cleaned_data["email"]
                    customer.save()
                    if guest.customer_id != customer.pk:
                        guest.customer = customer
                        guest.save(update_fields=["customer"])
                messages.success(request, _("Fatura adresi misafir müşteri kartına kaydedildi."))
                return redirect(f"{reverse('room_invoice', args=[pk])}?{'folio=master&' if is_master_folio else ''}guest={guest.pk}")

    invoice_items = []
    for row in reversed(movements):
        if row["kind"] == "posting":
            posting = row["posting"]
            invoice_items.append({
                "category": "accommodation",
                "label": _("Konaklama Bedeli / Accommodation"),
                "description": posting.guest_name,
                "amount": str(posting.total_try),
            })
        elif row["kind"] == "manual":
            posting = row["posting"]
            invoice_items.append({
                "category": "extra",
                "label": posting.get_account_display(),
                "description": posting.description,
                "amount": str(posting.total_try),
            })
    payment_rows = [
        {
            "label": payment.get_method_display(),
            "description": payment.description or payment.document_number,
            "amount": str(payment.total_try),
        }
        for payment in invoice_payments
    ]
    return render(request, "hotel/room_invoice.html", {
        "reservation": reservation,
        "form": form,
        "selected_guest": selected_guest,
        "is_master_folio": is_master_folio,
        "folio_number": invoice_folio.folio_number if invoice_folio else "",
        "invoice_items": invoice_items,
        "payments": payment_rows,
        "invoice_total": sum((Decimal(item["amount"]) for item in invoice_items), Decimal("0")),
        "payment_total": sum((Decimal(payment["amount"]) for payment in payment_rows), Decimal("0")),
        "draft_number": f"TASLAK-{reservation.pk:06d}",
    })


@login_required
@xframe_options_sameorigin
@require_http_methods(["GET", "POST"])
@_log_view_exceptions
def save_folio(request, pk):
    # A stale or unavailable client-side submit handler may navigate to this
    # action URL with GET. Never expose a 405 page or attempt a second save.
    if request.method == "GET":
        return redirect("rooms")
    target_url = reverse("room_folio", args=[pk])
    if request.GET.get("modal") == "1":
        target_url += "?modal=1"

    def finish(ok, detail=""):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": ok, "message": detail})
        return redirect(target_url)
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(
            Reservation.objects.select_for_update(of=("self",)).select_related("room"), pk=pk,
        )
        if (
            reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
            or reservation.room_count != 1
        ):
            detail = _("Bu folyo kapsamındaki oda bilgileri bu ekrandan düzenlenemiyor.")
            messages.error(request, detail)
            return finish(False, str(detail))
        form = FolioSaveForm(request.POST, reservation=reservation, business_date=day.date)
        if not form.is_valid():
            errors = [
                str(error)
                for field_errors in form.errors.values()
                for error in field_errors
            ]
            detail = " ".join(errors) or _("Form bilgileri geçersiz.")
            for error in errors:
                messages.error(request, error)
            logger.warning(
                "FOLIO_SAVE_INVALID reservation_pk=%s errors=%s posted_check_out=%r posted_room=%r",
                reservation.pk, errors, request.POST.get("check_out"), request.POST.get("room"),
            )
            return finish(False, detail)
        checkout = form.cleaned_data["check_out"]
        target_room = form.cleaned_data["room"]
        description = request.POST.get("reservation_description", "")
        if len(description) > 10000:
            messages.error(request, _("Açıklama en fazla 10.000 karakter olabilir."))
            return finish(False)
        old_description = reservation.reservation_description
        source_room = reservation.room
        if target_room:
            locked_rooms = list(Room.objects.select_for_update().filter(
                pk__in=[room.pk for room in (source_room, target_room) if room],
            ).order_by("pk"))
            if not room_available_for_stay(
                target_room, reservation.check_in, checkout,
                ignore_reservation_id=reservation.pk,
            ):
                detail = _("Seçilen oda bu konaklama tarihleri için müsait değil.")
                messages.error(request, detail)
                return finish(False, str(detail))
        old_checkout = reservation.check_out
        old_room_number = source_room.number if source_room else ""
        new_room_number = target_room.number if target_room else ""
        checkout_changed = old_checkout != checkout
        room_changed = reservation.room_id != (target_room.pk if target_room else None)
        description_changed = old_description != description
        if checkout_changed:
            reservation.check_out = checkout
        if room_changed:
            reservation.room = target_room
        if description_changed:
            reservation.reservation_description = description
        if checkout_changed or room_changed or description_changed:
            logger.info(
                "FOLIO_SAVE reservation_pk=%s checkout_changed=%s room_changed=%s description_changed=%s old_checkout=%s new_checkout=%s",
                reservation.pk, checkout_changed, room_changed, description_changed,
                old_checkout, checkout,
            )
            update_fields = []
            if checkout_changed: update_fields.append("check_out")
            if room_changed: update_fields.append("room")
            if description_changed: update_fields.append("reservation_description")
            reservation.save(update_fields=update_fields)
            if checkout_changed:
                # Keep the reservation and its single room plan on one checkout date.
                reservation.room_plans.update(check_out=checkout)
                if checkout > old_checkout:
                    _populate_extension_nightly_rates(reservation, old_checkout, checkout)
                else:
                    # Remove only nightly price rows beyond the shortened stay.
                    # Existing in-stay rates and all folio/financial postings remain untouched.
                    reservation.nightly_rates.filter(service_date__gte=checkout).delete()
            if room_changed:
                if source_room:
                    ReservationRoomPlan.objects.filter(
                        reservation=reservation, room=source_room,
                    ).update(room=target_room)
                    Guest.objects.filter(reservation=reservation, room=source_room).update(room=target_room)
                    RoomDateLock.objects.filter(
                        reservation=reservation, room=source_room,
                    ).delete()
                    if reservation.status == Reservation.Status.CHECKED_IN:
                        source_room.housekeeping_status = Room.HousekeepingStatus.DIRTY
                        source_room.housekeeping_updated_at = timezone.now()
                        source_room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
                if target_room:
                    _log_reservation_activity(
                        reservation=reservation, user=request.user,
                        activity_code="folio_room_changed",
                        description=_("Folyo ekranından oda değiştirildi."),
                        room=target_room, old_value=old_room_number,
                        new_value=new_room_number,
                    )
            if checkout_changed:
                _log_reservation_activity(
                    reservation=reservation, user=request.user,
                    activity_code="folio_checkout_changed",
                    description=_("Folyo ekranından çıkış tarihi güncellendi."),
                    room=target_room or source_room,
                    old_value=old_checkout.isoformat(),
                    new_value=checkout.isoformat(),
                )
            if description_changed:
                _log_reservation_activity(
                    reservation=reservation, user=request.user,
                    activity_code="folio_note_changed",
                    description=_("Folyo notu güncellendi."),
                    room=target_room or source_room,
                    old_value=old_description[:255], new_value=description[:255],
                )
            messages.success(request, _("Folyo değişiklikleri kaydedildi."))
        else:
            messages.info(request, _("Kaydedilecek bir değişiklik bulunamadı."))
    return finish(True, _("Folyo değişiklikleri kaydedildi."))


@login_required
@require_POST
def extend_folio_stay(request, pk):
    # This action extends the reservation-level MASTER stay date only.
    # It must not depend on room check-in/out states, room assignments,
    # room availability, or MASTER balance.
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        form = FolioExtendStayForm(
            request.POST, reservation=reservation, business_date=day.date,
        )
        if form.is_valid():
            reservation.check_out = form.cleaned_data["check_out"]
            reservation.save(update_fields=["check_out"])
            messages.success(request, _("Çıkış tarihi uzatıldı."))
        else:
            for error in form.errors.get("check_out", []):
                messages.error(request, error)
    return redirect("room_folio", pk=pk)


def night_audit_context(day, *, stage="check", signature=None, user=None):
    snapshot = audit_snapshot(day)
    review_rows = []
    running_balances = {}
    for posting in snapshot["postings"]:
        reservation = posting["reservation"]
        if reservation.pk not in running_balances:
            running_balances[reservation.pk] = posting["balance"]
        balance_after = (
            running_balances[reservation.pk] + posting["total"]
            if running_balances[reservation.pk] is not None else None
        )
        running_balances[reservation.pk] = balance_after
        review_rows.append({
            **posting,
            "balance_after": balance_after,
            "rate_date": posting["rate_date"],
        })
    missing_rows = []
    for reservation, reason in snapshot["missing"]:
        is_missing_guest = reason == "Müşteri kaydı eksik"
        registered_guest_count = len(reservation.guests.all()) if is_missing_guest else None
        missing_rows.append({
            "reservation": reservation,
            "reason": _(reason),
            "description": _("MÜŞTERİ") if is_missing_guest else _("GELMEYEN"),
            "is_missing_guest": is_missing_guest,
            "registered_guest_count": registered_guest_count,
            "missing_guest_count": (
                max(0, reservation.guest_count - registered_guest_count)
                if is_missing_guest else 0
            ),
        })
    departure_rows = [
        {
            "reservation": item.reservation if isinstance(item, ReservationRoomPlan) else item,
            "room_plan": item if isinstance(item, ReservationRoomPlan) else None,
            "form": None if isinstance(item, ReservationRoomPlan) else AuditReservationForm(
                reservation=item,
                initial={"check_out": item.check_out + timedelta(days=1)},
                prefix=f"stay-{item.pk}",
            ),
        }
        for item in snapshot["departures"]
    ]
    unpriced_rows = [
        {
            "reservation": row["reservation"],
            "plan": row["plan"],
            "amount": row["amount"],
            "currency": row["currency"],
            "room_count": row["room_count"],
        }
        for row in snapshot["unpriced_rates"]
    ]
    problem_rows = []
    for reservation, problem in snapshot["problems"]:
        if problem == "Gecelik oda fiyatı girilmemiş.":
            continue
        form = None
        if problem == "Başlangıç bakiyesi girilmemiş.":
            form = OpeningBalanceForm(prefix=f"balance-{reservation.pk}")
        problem_rows.append({"reservation": reservation, "problem": problem, "problem_label": _(problem), "form": form})
    last_audit = NightAudit.objects.filter(date__lt=day.date).order_by("-date").first()
    printed_rows = (
        list(last_audit.postings.select_related("reservation").all())
        if last_audit else []
    )
    from .gemini_service import _backup_knowledge_for_user
    backup_knowledge = _backup_knowledge_for_user(user)
    backup_reminder = (
        backup_knowledge.get("access") != "restricted"
        and not backup_knowledge.get("verified_external_backup", False)
    )
    return {
        "day": day,
        "snapshot": snapshot,
        "backup_reminder": backup_reminder,
        "stage": stage,
        "review_rows": review_rows,
        "has_unmapped_room_prices": any(not row["room_plans"] for row in review_rows),
        "signature": signature,
        "missing_rows": missing_rows,
        "departure_rows": departure_rows,
        "unpriced_rows": unpriced_rows,
        "problem_count": len(problem_rows) + len(unpriced_rows),
        "problem_rows": problem_rows,
        "printed_rows": printed_rows,
        "last_audit": last_audit,
        "has_missing_rates": any(
            problem == "Rezervasyon kuru sabitlenmemiş."
            for _reservation, problem in snapshot["problems"]
        ),
    }


def reservation_has_audit_problem(day, reservation, message):
    return any(
        candidate.pk == reservation.pk and problem == message
        for candidate, problem in audit_snapshot(day)["problems"]
    )


@login_required
def night_audit(request):
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            with transaction.atomic():
                day = lock_business_day()
                today = timezone.localdate()
                if day.date > today - timedelta(days=1):
                    messages.error(request, _("Yalnızca tamamlanmış bir otel günü kapatılabilir."))
                    return redirect("night_audit")
                if action == "cancel_no_show":
                    reservation = get_object_or_404(
                        Reservation.objects.select_for_update().prefetch_related("payments"),
                        pk=request.POST.get("reservation"),
                    )
                    if (
                        reservation.status != Reservation.Status.RESERVED
                        or reservation.check_in > day.date
                        or reservation.payments.exists()
                        or _has_individual_stays(reservation)
                    ):
                        messages.error(request, _("Bu kayıt iptal edilemiyor; ödemeli kaydı check-in yapın."))
                    else:
                        reservation.status = Reservation.Status.CANCELLED
                        reservation.booking_status = Reservation.BookingStatus.CANCELLED
                        reservation.save(update_fields=["status", "booking_status"])
                        messages.success(request, _("Gelmedi kaydı iptal edildi."))
                    return redirect("night_audit")

                if action == "mark_no_show":
                    reservation = get_object_or_404(
                        Reservation.objects.select_for_update().prefetch_related("payments"),
                        pk=request.POST.get("reservation"),
                    )
                    if (
                        reservation.status != Reservation.Status.RESERVED
                        or reservation.check_in > day.date
                        or reservation.check_out <= day.date
                        or not reservation.payments.exists()
                        or _has_individual_stays(reservation)
                        or Reservation.objects.filter(
                            room_id=reservation.room_id,
                            status=Reservation.Status.CHECKED_IN,
                        ).exclude(pk=reservation.pk).exists()
                    ):
                        messages.error(request, _("Yalnızca giriş tarihi geçmiş ve ödemesi bulunan gelmeyen kayıt no-show yapılabilir."))
                    else:
                        reservation.status = Reservation.Status.CHECKED_IN
                        reservation.no_show = True
                        reservation.save(update_fields=["status", "no_show"])
                        messages.success(request, _("Ödemeli kayıt no-show olarak işaretlendi; oda ücreti gün sonuna dahil edilecek."))
                    return redirect("night_audit")

                if action in ("approve_complimentary", "approve_all_complimentary"):
                    priced_snapshot = audit_snapshot(day)
                    unpriced_ids = {
                        reservation.pk
                        for reservation, problem in priced_snapshot["problems"]
                        if problem == "Gecelik oda fiyatı girilmemiş."
                    }
                    if action == "approve_complimentary":
                        try:
                            requested_id = int(request.POST.get("reservation", ""))
                        except (TypeError, ValueError):
                            requested_id = None
                        target_ids = [requested_id] if requested_id in unpriced_ids else []
                    else:
                        target_ids = list(unpriced_ids)

                    locked_reservations = list(
                        Reservation.objects.select_for_update().filter(pk__in=target_ids)
                    )
                    still_unpriced = {
                        reservation.pk
                        for reservation, problem in audit_snapshot(day)["problems"]
                        if problem == "Gecelik oda fiyatı girilmemiş."
                    }
                    approved = [
                        reservation for reservation in locked_reservations
                        if reservation.pk in still_unpriced
                    ]
                    if any(_has_individual_stays(reservation) and reservation.room_count > 1 for reservation in approved):
                        messages.error(request, _("Oda bazlı konaklamalarda ücretsiz fiyatı ilgili oda fiyat planından girin."))
                    elif not approved:
                        messages.error(request, _("Ücretsiz onaylanacak fiyat eksiği bulunamadı."))
                    else:
                        Reservation.objects.filter(
                            pk__in=[reservation.pk for reservation in approved],
                        ).update(free_apply=True)
                        messages.success(
                            request,
                            _("%(count)s folyo ücretsiz olarak onaylandı.") % {"count": len(approved)},
                        )
                    return redirect("night_audit")

                if action == "set_opening_balance":
                    reservation = get_object_or_404(
                        Reservation.objects.select_for_update(), pk=request.POST.get("reservation")
                    )
                    form = OpeningBalanceForm(request.POST, prefix=f"balance-{reservation.pk}")
                    if (
                        not form.is_valid()
                        or not reservation.needs_opening_balance
                        or not reservation_has_audit_problem(
                            day, reservation, "Başlangıç bakiyesi girilmemiş."
                        )
                    ):
                        messages.error(request, _("Geçerli bir başlangıç bakiyesi girin."))
                    else:
                        reservation.opening_balance = form.cleaned_data["balance"]
                        reservation.opening_balance_at = timezone.now()
                        reservation.needs_opening_balance = False
                        reservation.save(update_fields=[
                            "opening_balance", "opening_balance_at", "needs_opening_balance",
                        ])
                        messages.success(request, _("Başlangıç bakiyesi kaydedildi."))
                    return redirect("night_audit")

                if action == "extend_stay":
                    reservation = get_object_or_404(
                        Reservation.objects.select_for_update(), pk=request.POST.get("reservation")
                    )
                    list(Room.objects.select_for_update().filter(
                        pk__in=[room.pk for room in reservation.assigned_rooms],
                    ).order_by("pk"))
                    form = AuditReservationForm(
                        request.POST, reservation=reservation, prefix=f"stay-{reservation.pk}"
                    )
                    if not form.is_valid() or reservation.status not in (
                        Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT
                    ) or _has_individual_stays(reservation):
                        messages.error(request, _("Geçerli bir yeni çıkış tarihi girin."))
                    else:
                        old_checkout = reservation.check_out
                        new_checkout = form.cleaned_data["check_out"]
                        extension_dates = [
                            old_checkout + timedelta(days=offset)
                            for offset in range((new_checkout - old_checkout).days)
                        ]
                        type_plans = list(
                            reservation.room_type_plans.prefetch_related("nightly_rates").order_by("position")
                        )
                        legacy_rates = list(
                            reservation.nightly_rates.filter(
                                room_type_plan__isnull=True, service_date__lt=old_checkout,
                            ).order_by("-service_date")
                        )
                        legacy_rate = legacy_rates[0] if legacy_rates else None

                        # Prefer each room-type plan's own dated rate; fall back to
                        # its configured nightly price, then the reservation-level price.
                        # This means front desk never has to re-enter a rate just to extend.
                        rate_sources = []
                        if type_plans:
                            for type_plan in type_plans:
                                dated_rates = [
                                    rate for rate in type_plan.nightly_rates.all()
                                    if rate.service_date < old_checkout
                                ]
                                last_rate = max(dated_rates, key=lambda rate: rate.service_date) if dated_rates else None
                                amount = (
                                    last_rate.amount if last_rate else
                                    type_plan.price if type_plan.price is not None else
                                    legacy_rate.amount if legacy_rate else
                                    reservation.price
                                )
                                currency = (
                                    (last_rate.currency if last_rate else "") or
                                    type_plan.currency or
                                    (legacy_rate.currency if legacy_rate else "") or
                                    reservation.currency or "TRY"
                                )
                                is_free = (
                                    last_rate.is_free if last_rate else
                                    bool(reservation.free_apply)
                                )
                                rate_sources.append((type_plan, amount, currency, is_free))
                        else:
                            amount = legacy_rate.amount if legacy_rate else reservation.price
                            currency = (
                                (legacy_rate.currency if legacy_rate else "") or
                                reservation.currency or "TRY"
                            )
                            is_free = legacy_rate.is_free if legacy_rate else bool(reservation.free_apply)
                            rate_sources.append((None, amount, currency, is_free))

                        missing_price = any(
                            not is_free and (amount is None or amount <= 0)
                            for _plan, amount, _currency, is_free in rate_sources
                        )
                        if missing_price:
                            messages.error(
                                request,
                                _("Uzatma yapılamadı: rezervasyon veya oda tipi planında kullanılabilir gecelik fiyat bulunamadı."),
                            )
                        else:
                            for type_plan, amount, currency, is_free in rate_sources:
                                for service_date in extension_dates:
                                    ReservationNightlyRate.objects.get_or_create(
                                        reservation=reservation,
                                        room_type_plan=type_plan,
                                        service_date=service_date,
                                        defaults={
                                            "amount": Decimal("0") if is_free else amount,
                                            "currency": currency,
                                            "is_free": is_free,
                                        },
                                    )
                            reservation.check_out = new_checkout
                            reservation.save(update_fields=["check_out"])
                            messages.success(request, _("Çıkış tarihi uzatıldı."))
                    return redirect("night_audit")

                if action == "lock_legacy_rates":
                    try:
                        rates = get_tcmb_rates()
                    except TCMBRateUnavailable as error:
                        messages.error(request, str(error))
                        return redirect("night_audit")
                    reservations = Reservation.objects.select_for_update().filter(
                        check_in__lte=day.date,
                        status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN],
                        exchange_rate__isnull=True,
                    ).exclude(currency="TRY")
                    reservations = list(reservations)
                    missing_currencies = sorted({
                        reservation.currency for reservation in reservations
                        if reservation.currency not in rates["rates"]
                    })
                    if missing_currencies:
                        messages.error(
                            request,
                            _("TCMB kurunda eksik döviz var: %(currencies)s. Hiçbir rezervasyon değiştirilmedi.") % {
                                "currencies": ", ".join(missing_currencies),
                            },
                        )
                        return redirect("night_audit")
                    for reservation in reservations:
                        rate = rates["rates"][reservation.currency]
                        reservation.exchange_rate = rate
                        reservation.exchange_rate_date = rates["published_date"]
                        reservation.save(update_fields=["exchange_rate", "exchange_rate_date"])
                    messages.success(request, _("Mevcut rezervasyonların kuru TCMB bülten kuruyla sabitlendi."))
                    return redirect("night_audit")

                if action in ("start", "complete"):
                    if NightAudit.objects.filter(date=day.date).exists():
                        messages.error(request, _("Bu tarih için gün sonu zaten tamamlanmış."))
                        return redirect("night_audit")
                    if action == "complete":
                        reservation_ids = list(
                            Reservation.objects.select_for_update().filter(
                                check_in__lte=day.date,
                                status__in=[
                                    Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                                    Reservation.Status.CHECKED_OUT,
                                ],
                            ).order_by("pk").values_list("pk", flat=True)
                        )
                        list(
                            ReservationRoomPlan.objects.select_for_update().filter(
                                reservation_id__in=reservation_ids,
                            ).order_by("pk")
                        )
                    snapshot = audit_snapshot(day)
                    if snapshot["missing"]:
                        messages.error(request, _("Gelmeyenler veya eksik müşteri kayıtları çözülmeden gün sonu başlayamaz."))
                        return redirect("night_audit")
                    if snapshot["departures"]:
                        messages.error(request, _("Çıkış tarihi gelen odalar için check-out yapın veya kalışı uzatın."))
                        return redirect("night_audit")
                    if snapshot["problems"]:
                        messages.error(request, _("Eksik fiyat, kur veya başlangıç bakiyesi tamamlanmadan devam edilemez."))
                        return redirect("night_audit")
                    expected = audit_signature_data(day, snapshot)
                    if action == "start":
                        token = signing.dumps(expected, salt="hotel.night-audit")
                        return render(
                            request, "hotel/night_audit.html",
                            night_audit_context(day, stage="review", signature=token, user=request.user),
                        )

                    try:
                        submitted = signing.loads(
                            request.POST.get("signature", ""), salt="hotel.night-audit", max_age=1800
                        )
                    except signing.BadSignature:
                        messages.error(request, _("Gün sonu kontrolü zaman aşımına uğradı; yeniden başlatın."))
                        return redirect("night_audit")
                    if submitted != expected:
                        messages.error(request, _("Rezervasyon veya bakiye değişti; fiyatları yeniden kontrol edin."))
                        return redirect("night_audit")

                    prices = {}
                    for row in snapshot["postings"]:
                        plan_key = row["plan"].pk if row["plan"] else 0
                        raw_price = request.POST.get(
                            f"price_{row['reservation'].pk}_{plan_key}", "",
                        )
                        try:
                            price = Decimal(raw_price)
                        except InvalidOperation:
                            price = Decimal("0")
                        if not price.is_finite() or price <= 0 or price >= Decimal("100000000"):
                            messages.error(request, _("Tüm odalara geçerli ve sıfırdan büyük gecelik fiyat girin."))
                            return redirect("night_audit")
                        if price != price.quantize(Decimal("0.01")):
                            messages.error(request, _("Oda fiyatları en fazla iki ondalık basamak içerebilir."))
                            return redirect("night_audit")
                        total_currency = price * row["room_count"]
                        if total_currency >= Decimal("100000000"):
                            messages.error(
                                request,
                                _("Toplam gecelik döviz tutarı izin verilen üst sınırı aşıyor."),
                            )
                            return redirect("night_audit")
                        total_try = (total_currency * row["rate"]).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        )
                        if total_try >= Decimal("1000000000000"):
                            messages.error(request, _("Hesaplanan TL tutarı izin verilen üst sınırı aşıyor."))
                            return redirect("night_audit")
                        if row["room_plans"] and total_try < Decimal("0.01") * row["room_count"]:
                            messages.error(request, _("Her oda için hesaplanan TL tutarı en az 0,01 TL olmalıdır."))
                            return redirect("night_audit")
                        prices[(row["reservation"].pk, plan_key)] = price

                    audit = NightAudit.objects.create(date=day.date, completed_by=request.user)
                    for row in snapshot["postings"]:
                        reservation = row["reservation"]
                        plan = row["plan"]
                        plan_key = plan.pk if plan else 0
                        price = prices[(reservation.pk, plan_key)]
                        total = (price * row["room_count"] * row["rate"]).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        )
                        if total <= 0:
                            raise ValueError(_("Gün sonu TL tutarı sıfır olamaz."))
                        if plan:
                            plan.price = price
                            plan.save(update_fields=["price"])
                            if plan.daily_rate_enabled:
                                ReservationNightlyRate.objects.update_or_create(
                                    reservation=reservation,
                                    room_type_plan=plan,
                                    service_date=day.date,
                                    defaults={
                                        "amount": price,
                                        "currency": row["currency"],
                                        "is_free": False,
                                    },
                                )
                        else:
                            reservation.price = price
                            reservation.save(update_fields=["price"])
                            ReservationNightlyRate.objects.filter(
                                reservation=reservation,
                                room_type_plan__isnull=True,
                                service_date=day.date,
                            ).update(amount=price)
                        if row["room_plans"]:
                            cents, remainder = divmod(int(total * 100), row["room_count"])
                            NightAuditPosting.objects.bulk_create([
                                NightAuditPosting(
                                    audit=audit,
                                    reservation=reservation,
                                    room_type_plan=plan,
                                    room_plan=room_plan,
                                    room_count=1,
                                    room_number=room_plan.room.number,
                                    guest_name=reservation.guest_name,
                                    currency=row["currency"],
                                    amount=price,
                                    exchange_rate=row["rate"],
                                    exchange_rate_date=row["rate_date"],
                                    total_try=Decimal(cents + (index < remainder)) / 100,
                                )
                                for index, room_plan in enumerate(row["room_plans"])
                            ])
                        else:
                            NightAuditPosting.objects.create(
                                audit=audit, reservation=reservation, room_type_plan=plan,
                                room_count=row["room_count"], room_number=reservation.room.number,
                                guest_name=reservation.guest_name, currency=row["currency"],
                                amount=price, exchange_rate=row["rate"],
                                exchange_rate_date=row["rate_date"], total_try=total,
                            )
                    Room.objects.filter(
                        Q(reservations__status=Reservation.Status.CHECKED_IN)
                        | Q(additional_reservations__reservation__status=Reservation.Status.CHECKED_IN),
                    ).update(
                        housekeeping_status=Room.HousekeepingStatus.DIRTY,
                        housekeeping_updated_at=timezone.now(),
                    )
                    day.date += timedelta(days=1)
                    day.save(update_fields=["date"])
                    DeskFolio.objects.filter(business_date=audit.date).update(
                        business_date=day.date,
                        opening_date=day.date,
                        closing_date=day.date + timedelta(days=1),
                    )
                    messages.success(request, _("%(date)s gün sonu tamamlandı.") % {"date": audit.date.strftime("%d.%m.%Y")})
                    return redirect("night_audit")
                messages.error(request, _("Geçersiz gün sonu işlemi."))
        except ValueError as error:
            messages.error(request, str(error))
            return redirect("night_audit")

    with transaction.atomic():
        day = lock_business_day()
    return render(request, "hotel/night_audit.html", night_audit_context(day, user=request.user))


def _initialize_room_statuses(reservation, plans):
    # Preserve legacy reservation-wide status only when no room has ever had
    # an individual status. Once one room has an explicit status, NULL siblings
    # represent rooms still waiting for their own check-in.
    has_individual_status = any(plan.status is not None for plan in plans)
    for plan in plans:
        if plan.status is None:
            plan.status = (
                Reservation.Status.RESERVED
                if has_individual_status and reservation.room_count > 1
                else reservation.status
            )
            if plan.status == Reservation.Status.RESERVED and has_individual_status:
                plan.checked_in_on = None
                plan.checked_out_on = None
                plan.checked_out_at = None
            else:
                plan.checked_in_on = reservation.checked_in_on
                plan.checked_out_on = reservation.checked_out_on
                plan.checked_out_at = reservation.checked_out_at
    ReservationRoomPlan.objects.bulk_update(
        plans, ["status", "checked_in_on", "checked_out_on", "checked_out_at"],
    )


def _has_individual_stays(reservation):
    return reservation.room_plans.filter(
        Q(status__isnull=False) | Q(check_in__isnull=False) | Q(check_out__isnull=False),
    ).exists()


def _sync_reservation_status(reservation, plans, day):
    # A NULL plan status inherits its reservation/sibling state. Aggregate from
    # effective statuses so an implicit RESERVED/CHECKED_IN plan is never
    # mistaken for CHECKED_OUT merely because its explicit status is NULL.
    statuses = {plan.effective_status for plan in plans}
    if Reservation.Status.CHECKED_IN in statuses:
        reservation.status = Reservation.Status.CHECKED_IN
    elif Reservation.Status.RESERVED in statuses:
        reservation.status = Reservation.Status.RESERVED
    else:
        reservation.status = Reservation.Status.CHECKED_OUT
    in_dates = [plan.checked_in_on for plan in plans if plan.checked_in_on]
    reservation.checked_in_on = min(in_dates) if in_dates else None
    if reservation.status == Reservation.Status.CHECKED_OUT:
        reservation.checked_out_on = day.date
        reservation.checked_out_at = timezone.now()
    else:
        reservation.checked_out_on = None
        reservation.checked_out_at = None
    reservation.save(update_fields=["status", "checked_in_on", "checked_out_on", "checked_out_at"])


def _checkout_balance_gate(request, reservation, plan=None):
    """Route checkout by the signed folio balance before showing confirmation."""
    balance = room_plan_balance(plan) if plan else reservation_balance(reservation)
    if balance is None:
        messages.error(request, _("Check-out öncesinde başlangıç bakiyesi tamamlanmalıdır."))
        return redirect(f'{reverse("reservation_screen", args=[reservation.pk])}?tab=rooms')
    if balance < 0:
        messages.error(request, _("(-) bakiye mevcuttur. Fazla ödeme bakiyesi kapatılmadan check-out yapılamaz."))
        return redirect(f'{reverse("reservation_screen", args=[reservation.pk])}?tab=rooms')
    if balance > 0:
        params = []
        if plan and plan.room_id:
            params.extend([f"room={plan.room_id}", "checkout=1", f"checkout_plan={plan.pk}"])
        if request.GET.get("modal") == "1":
            params.append("modal=1")
        query = f"?{'&'.join(params)}" if params else ""
        return redirect(f"{reverse('room_payment', args=[reservation.pk])}{query}")
    return None


def _checkout_accommodation_details(reservation, business_date, plan=None):
    """Return the default accommodation charge for an early same-day checkout."""
    if plan is None and reservation.room_count == 1:
        plan = reservation.room_plans.select_related("room_type_plan").first()
    if plan:
        checked_in_on = plan.checked_in_on or reservation.checked_in_on
        room_plan_id = plan.pk
        type_plan = plan.room_type_plan
    else:
        checked_in_on = reservation.checked_in_on
        room_plan_id = None
        type_plan = None
    if checked_in_on != business_date:
        return None
    if reservation.manual_postings.filter(
        business_date=business_date, account=ManualPosting.Account.ACCOMMODATION,
        room_plan_id=room_plan_id,
    ).exists():
        return None
    rate = reservation.nightly_rates.filter(
        service_date=business_date, room_type_plan=type_plan,
    ).first()
    if rate:
        amount = rate.amount
        currency = rate.currency or (type_plan.currency if type_plan else reservation.currency)
    elif type_plan:
        amount, currency = type_plan.price, type_plan.currency
    else:
        amount, currency = reservation.price, reservation.currency
    if amount is None or amount <= 0:
        return None
    return {"amount": amount, "currency": currency or "TRY"}


@login_required
@xframe_options_sameorigin
@require_http_methods(["GET", "POST"])
def room_plan_check_in(request, pk, room_plan_id):
    """Show and save guests for exactly one room plan, then check in that room only."""
    reservation = get_object_or_404(Reservation, pk=pk)
    plan = get_object_or_404(
        reservation.room_plans.select_related("room", "reservation"), pk=room_plan_id,
    )
    day = current_business_day()
    error = None
    if reservation.status in (Reservation.Status.CANCELLED, Reservation.Status.CHECKED_OUT) or reservation.booking_status == Reservation.BookingStatus.CANCELLED:
        error = _("Bu rezervasyonda oda check-in yapılamaz.")
    elif not plan.room_id:
        error = _("Önce bu oda planına bir oda atayın.")
    elif plan.effective_status != Reservation.Status.RESERVED:
        error = _("Yalnızca rezervasyon durumundaki oda check-in yapılabilir.")
    elif plan.effective_check_in > day.date or plan.effective_check_out <= day.date:
        error = _("Odanın giriş ve çıkış tarihleri bugünü kapsamıyor.")
    if error:
        messages.error(request, error)
        return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=rooms')

    room = plan.room
    guests = Guest.objects.filter(reservation=reservation).filter(
        Q(room_plan=plan) | Q(room=room, room_plan__isnull=True)
    ).distinct().order_by("created_at", "pk")
    guest_total = guests.count()
    extra = 0 if guest_total >= MAX_GUESTS_PER_CHECK_IN else max(1, (plan.planned_guest_count or 0) - guest_total)
    GuestFormSet = modelformset_factory(
        Guest, form=GuestForm, extra=extra, max_num=MAX_GUESTS_PER_CHECK_IN, validate_max=True,
    )
    formset = GuestFormSet(request.POST or None, queryset=guests, prefix="form")

    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            business_day = lock_business_day()
            locked_reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            plans = list(
                locked_reservation.room_plans.select_for_update(of=("self",))
                .select_related("room").order_by("position")
            )
            locked_plan = next((item for item in plans if item.pk == room_plan_id), None)
            if locked_plan is None or not locked_plan.room_id:
                messages.error(request, _("Oda planı değişti; check-in yapılamadı."))
                return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=rooms')
            locked_room = Room.objects.select_for_update().get(pk=locked_plan.room_id)
            if (
                locked_plan.effective_status != Reservation.Status.RESERVED
                or locked_reservation.status in (Reservation.Status.CANCELLED, Reservation.Status.CHECKED_OUT)
                or locked_reservation.booking_status == Reservation.BookingStatus.CANCELLED
                or not room_available_for_stay(
                    locked_room, locked_plan.effective_check_in, locked_plan.effective_check_out,
                    ignore_reservation_id=locked_reservation.pk,
                )
            ):
                messages.error(request, _("Oda durumu veya müsaitliği değişti; check-in yapılamadı."))
                return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=rooms')

            for guest_form in formset.forms:
                if not guest_form.is_valid() or not guest_form.has_changed():
                    continue
                candidate = guest_form.save(commit=False)
                customer_candidate = Customer(**{
                    field: getattr(candidate, field) for field in CUSTOMER_GUEST_FIELDS
                })
                if _customer_is_staying_in_another_room(customer_candidate, locked_room):
                    guest_form.add_error(
                        None,
                        _("Bu misafir şu anda başka bir odada konaklıyor; aynı misafir başka odaya eklenemez."),
                    )
            if any(form.errors for form in formset.forms):
                return render(request, "hotel/check_in.html", {
                    "reservation": reservation, "plan": plan, "formset": formset,
                    "modal": request.GET.get("modal") == "1",
                })

            for guest_form in formset.forms:
                if not guest_form.is_valid() or not guest_form.has_changed():
                    continue
                guest = guest_form.save(commit=False)
                guest.reservation = locked_reservation
                guest.room = locked_room
                guest.room_plan = locked_plan
                if guest.customer_id:
                    for field in CUSTOMER_GUEST_FIELDS:
                        setattr(guest.customer, field, getattr(guest, field))
                    guest.customer.save()
                else:
                    guest.customer = customer_from_guest(guest)
                guest.save()

            # Do not initialize sibling room plans during a room-only check-in.
            locked_plan.status = Reservation.Status.CHECKED_IN
            locked_plan.checked_in_on = business_day.date
            locked_plan.checked_out_on = None
            locked_plan.checked_out_at = None
            locked_plan.save(update_fields=["status", "checked_in_on", "checked_out_on", "checked_out_at"])
            _log_reservation_activity(
                reservation=locked_reservation, user=request.user, room=locked_room,
                activity_code="ODA CHECKIN",
                description="Çok odalı rezervasyonda oda bazlı check-in",
                old_value=Reservation.Status.RESERVED, new_value=Reservation.Status.CHECKED_IN,
            )
            messages.success(request, _("Oda check-in işlemi tamamlandı."))
        if request.GET.get("modal") == "1":
            return HttpResponse("<!doctype html><html><body><script>window.parent.postMessage({type:'otelsys-checkin-close',refresh:true}, window.location.origin);</script></body></html>")
        return redirect("rooms")

    return render(request, "hotel/check_in.html", {
        "reservation": reservation, "plan": plan, "formset": formset,
        "modal": request.GET.get("modal") == "1",
    })


@login_required
@xframe_options_sameorigin
@require_http_methods(["GET", "POST"])
@_log_view_exceptions
def room_plan_check_out(request, pk, room_plan_id):
    modal = request.GET.get("modal") == "1"
    reservation = get_object_or_404(Reservation, pk=pk)
    plan = get_object_or_404(
        reservation.room_plans.select_related("room", "reservation"), pk=room_plan_id,
    )
    if request.method == "GET":
        if plan.effective_status != Reservation.Status.CHECKED_IN or not plan.room_id:
            messages.error(request, _("Yalnızca check-in yapılmış oda check-out edilebilir."))
            return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=rooms')
        balance_gate = _checkout_balance_gate(request, reservation, plan)
        if balance_gate:
            return balance_gate
        day = current_business_day()
        return render(request, "hotel/checkout.html", {
            "reservation": reservation, "plan": plan, "balance": room_plan_balance(plan), "modal": modal,
            "early_checkout": plan.effective_check_out > day.date,
            "return_to": request.GET.get("return_to", ""),
        })
    balance_gate = _checkout_balance_gate(request, reservation, plan)
    if balance_gate:
        return balance_gate
    day = current_business_day()
    accommodation = _checkout_accommodation_details(reservation, day.date, plan)
    if accommodation:
        return redirect(
            f"{reverse('room_posting', args=[pk])}?checkout=1&checkout_plan={plan.pk}&room={plan.room_id}&modal=1"
        )
    completed = False
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        plans = list(
            reservation.room_plans.select_for_update(of=("self",)).select_related("room", "reservation").order_by("position")
        )
        plan = next((item for item in plans if item.pk == room_plan_id), None)
        if not plan or not plan.room_id or plan.effective_status != Reservation.Status.CHECKED_IN:
            messages.error(request, _("Oda durumu değişti; check-out yapılamadı."))
        else:
            room = Room.objects.select_for_update().get(pk=plan.room_id)
            plan.status = Reservation.Status.CHECKED_OUT
            plan.checked_out_on = day.date
            plan.checked_out_at = timezone.now()
            plan.save(update_fields=["status", "checked_out_on", "checked_out_at"])
            room.housekeeping_status = Room.HousekeepingStatus.DIRTY
            room.housekeeping_updated_at = timezone.now()
            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            _sync_reservation_status(reservation, plans, day)
            completed = True
            messages.success(request, _("Oda check-out işlemi tamamlandı."))
    if modal:
        return HttpResponse(
            "<!doctype html><html><head><meta charset='utf-8'></head><body>"
            "<script>window.parent.postMessage({type:'otelsys-checkout-close',refresh:true}, window.location.origin);</script>"
            "</body></html>"
        )
    if request.GET.get("return_to") == "night_audit":
        return redirect("night_audit")
    return redirect("rooms")

@login_required
@xframe_options_sameorigin
def check_in(request, pk):
    modal = request.GET.get("modal") == "1"
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "additional_room_assignments__room",
        ), pk=pk,
    )
    if reservation.room_count > 1 and _has_individual_stays(reservation):
        messages.error(request, _("Çok odalı rezervasyonda check-in işlemini seçilen oda üzerinden yapın."))
        return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=rooms')
    initial_room_ids = [room.pk for room in reservation.assigned_rooms]
    if len(initial_room_ids) < max(1, reservation.room_count):
        messages.error(request, _("Check-in öncesinde rezervasyonun tüm odalarını atayın."))
        return redirect("reservation_detail", pk=pk)
    if reservation.status in (Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED):
        messages.error(request, _("Check-out yapılmış veya iptal edilmiş bir rezervasyona misafir eklenemez."))
        return redirect("reservation_detail", pk=pk)
    if reservation.guest_count > MAX_GUESTS_PER_CHECK_IN:
        messages.error(request, _("Bir check-in işleminde en fazla 50 misafir alanı açılabilir."))
        return redirect("reservation_detail", pk=pk)
    single_room_plan = (
        reservation.room_plans.select_related("room").order_by("position").first()
        if reservation.room_count == 1 else None
    )
    single_plan_waiting = bool(
        single_room_plan
        and single_room_plan.effective_status == Reservation.Status.RESERVED
    )
    allow_empty = (
        reservation.status == Reservation.Status.RESERVED or single_plan_waiting
    )
    formset = guest_formset(
        reservation,
        request.POST if request.method == "POST" else None,
        allow_empty=allow_empty,
        prefill_reservation_holder=allow_empty,
    )
    # A reserved room can be checked in even when guest forms are blank or incomplete.
    # Guest data is saved only for individually valid guest forms; invalid/empty
    # guest cards must never prevent the room status transition.
    management_valid = formset.management_form.is_valid() if request.method == "POST" else False
    guest_forms_valid = formset.is_valid() if request.method == "POST" and management_valid else False
    can_process_checkin = (
        request.method == "POST"
        and management_valid
        and (allow_empty or guest_forms_valid)
    )
    if can_process_checkin:
        with transaction.atomic():
            day = lock_business_day()
            locked_reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            current_room_ids = [room.pk for room in locked_reservation.assigned_rooms]
            if current_room_ids != initial_room_ids:
                messages.error(request, _("Rezervasyonun oda atamaları değişti; lütfen yeniden deneyin."))
                return redirect("reservation_detail", pk=pk)
            list(Room.objects.select_for_update().filter(pk__in=current_room_ids).order_by("pk"))
            reservation = locked_reservation
            locked_plans = list(
                reservation.room_plans.select_for_update(of=("self",))
                .select_related("room").order_by("position")
            )
            locked_single_plan = locked_plans[0] if reservation.room_count == 1 and locked_plans else None
            locked_plan_waiting = bool(
                locked_single_plan
                and locked_single_plan.effective_status == Reservation.Status.RESERVED
            )
            locked_allow_empty = (
                reservation.status == Reservation.Status.RESERVED or locked_plan_waiting
            )
            if reservation.room_count > 1 and _has_individual_stays(reservation):
                messages.error(request, _("Çok odalı rezervasyonda check-in işlemini seçilen oda üzerinden yapın."))
                return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=rooms')
            if reservation.status in (Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED):
                messages.error(request, _("Check-out yapılmış veya iptal edilmiş bir rezervasyona misafir eklenemez."))
                return redirect("reservation_detail", pk=pk)
            if allow_empty and not locked_allow_empty:
                messages.error(request, _("Oda durumu değişti; lütfen yeniden deneyin."))
                return redirect("reservation_detail", pk=pk)
            if len(current_room_ids) < max(1, reservation.room_count):
                messages.error(request, _("Check-in öncesinde rezervasyonun tüm odalarını atayın."))
                return redirect("reservation_detail", pk=pk)
            target_room = (
                locked_single_plan.room if locked_single_plan and locked_single_plan.room_id
                else reservation.room
            )
            if locked_allow_empty and any(
                not room_available_for_stay(
                    room, (
                        locked_single_plan.effective_check_in
                        if locked_single_plan and room.pk == locked_single_plan.room_id
                        else reservation.check_in
                    ), (
                        locked_single_plan.effective_check_out
                        if locked_single_plan and room.pk == locked_single_plan.room_id
                        else reservation.check_out
                    ),
                    ignore_reservation_id=reservation.pk,
                )
                for room in reservation.assigned_rooms
            ):
                messages.error(request, _("Bu odada halen konaklayan bir rezervasyon var."))
                return redirect("reservation_detail", pk=pk)
            # Apply the same one-person/one-active-room rule used by the
            # reservation customer screens to every guest entered directly
            # in this Check-in form. A duplicate guest is rejected at field level;
            # the room check-in itself retains its existing optional-guest behavior.
            for guest_form in formset.forms:
                if not guest_form.is_valid() or not guest_form.cleaned_data:
                    continue
                candidate_guest = guest_form.save(commit=False)
                candidate_customer = Customer(**{
                    field: getattr(candidate_guest, field) for field in CUSTOMER_GUEST_FIELDS
                })
                if _customer_is_staying_in_another_room(candidate_customer, target_room):
                    guest_form.add_error(
                        None,
                        _("Bu misafir şu anda başka bir odada konaklıyor; aynı misafir başka odaya eklenemez."),
                    )

            saved_guests = 0
            for form in formset.forms:
                if not form.is_valid() or not form.cleaned_data:
                    continue
                guest = form.save(commit=False)
                guest.reservation = reservation
                guest.room = target_room
                if locked_single_plan:
                    guest.room_plan = locked_single_plan
                guest.customer = customer_from_guest(guest)
                guest.save()
                saved_guests += 1
            save_only = request.POST.get("save_only") == "1"
            if locked_allow_empty and not save_only:
                # If the parent is already CHECKED_IN but its single room plan is
                # still RESERVED (the post-cancellation recovery case), transition
                # that room plan explicitly instead of rejecting the guest form.
                if locked_single_plan and locked_single_plan.status == Reservation.Status.RESERVED:
                    locked_single_plan.status = Reservation.Status.CHECKED_IN
                    locked_single_plan.checked_in_on = day.date
                    locked_single_plan.checked_out_on = None
                    locked_single_plan.checked_out_at = None
                    locked_single_plan.save(update_fields=[
                        "status", "checked_in_on", "checked_out_on", "checked_out_at",
                    ])
                if reservation.status == Reservation.Status.RESERVED:
                    reservation.status = Reservation.Status.CHECKED_IN
                    reservation.checked_in_on = day.date
                    reservation.save(update_fields=["status", "checked_in_on"])
                for checked_room in reservation.assigned_rooms:
                    _log_reservation_activity(
                        reservation=reservation, user=request.user, room=checked_room,
                        activity_code="ODA CHECKIN", description="Oda check-in işlemi",
                        old_value=Reservation.Status.RESERVED, new_value=Reservation.Status.CHECKED_IN,
                    )
                if not saved_guests:
                    messages.success(request, _("Check-in tamamlandı. Misafir bilgilerini daha sonra ekleyin."))
                else:
                    messages.success(request, _("Misafir kaydedildi ve check-in tamamlandı."))
            elif save_only:
                messages.success(request, _("Misafir bilgileri kaydedildi. Check-in henüz yapılmadı."))
            else:
                messages.success(request, _("Misafir eklendi."))
        if modal:
            return HttpResponse("<!doctype html><html><body><script>window.parent.postMessage({type:'otelsys-checkin-close',refresh:true}, window.location.origin);</script></body></html>")
        return redirect("rooms")
    return render(request, "hotel/check_in.html", {"reservation": reservation, "formset": formset, "modal": modal})


CUSTOMER_GUEST_FIELDS = (
    "first_name", "last_name", "nationality", "turkish_identity_number",
    "document_number", "document_type", "title", "birth_date", "marital_status",
    "gender", "residence_address", "birthplace", "registry_province", "registry_district",
)


def customer_from_guest(guest):
    # Keep Guest -> Customer creation on the same guarded sync path used by
    # profile edits; the Guest record is linked before it is persisted.
    return sync_guest_to_customer(guest)


@login_required
@require_GET
def customer_photo(request, pk):
    photo = get_object_or_404(CustomerPhoto, customer_id=pk)
    response = HttpResponse(bytes(photo.image), content_type=photo.content_type)
    response["X-Content-Type-Options"] = "nosniff"
    patch_cache_control(response, private=True, no_store=True)
    return response


@login_required
@require_http_methods(["GET", "POST"])
@login_required
@require_GET
def customer_identity_lookup(request):
    search_term = (request.GET.get("search") or "").strip()
    if request.GET.get("list") == "1" or search_term:
        customers = Customer.objects.all()
        if search_term:
            for token in search_term.split()[:5]:
                customers = customers.filter(
                    Q(first_name__icontains=token)
                    | Q(last_name__icontains=token)
                    | Q(turkish_identity_number__icontains=token)
                    | Q(document_number__icontains=token)
                    | Q(phone__icontains=token)
                    | Q(email__icontains=token)
                    | Q(nationality__icontains=token)
                )
            customers = customers.order_by("last_name", "first_name", "pk")
        else:
            customers = customers.order_by("-pk")
        results = []
        for customer in customers[:30]:
            values = {}
            for field_name in (
                "first_name", "last_name", "turkish_identity_number", "document_number",
                "document_type", "nationality", "title", "birth_date", "marital_status",
                "gender", "residence_address", "birthplace", "registry_province",
                "registry_district",
            ):
                value = getattr(customer, field_name, "")
                values[field_name] = value.isoformat() if hasattr(value, "isoformat") else value
            results.append({
                "customer_id": customer.pk,
                "name": f"{customer.first_name} {customer.last_name}".strip(),
                "summary": " · ".join(
                    value for value in (
                        customer.nationality,
                        customer.document_number or customer.turkish_identity_number,
                    ) if value
                ),
                "values": values,
            })
        return JsonResponse({"results": results})

    identity_number = (request.GET.get("tc") or "").strip()
    document_number = (request.GET.get("document_number") or "").strip()
    document_type = (request.GET.get("document_type") or "").strip()
    nationality = (request.GET.get("nationality") or "").strip()
    customer = None
    guest = None
    if len(identity_number) == 11 and identity_number.isascii() and identity_number.isdigit():
        customer = Customer.objects.filter(turkish_identity_number=identity_number).first()
        if customer is None:
            guest = (
                Guest.objects.select_related("customer")
                .filter(turkish_identity_number=identity_number)
                .order_by("-created_at", "-pk")
                .first()
            )
            if guest and guest.customer_id:
                customer = guest.customer
    if customer is None and guest is None and len(document_number) >= 3:
        # Passport lookup must work even before a country is selected. If the
        # form supplied a document type or nationality, use it to narrow the
        # match; otherwise search by the exact passport/document number.
        customer_matches = Customer.objects.filter(document_number__iexact=document_number)
        guest_matches = Guest.objects.select_related("customer").filter(
            document_number__iexact=document_number,
        )
        if document_type:
            customer_matches = customer_matches.filter(document_type=document_type)
            guest_matches = guest_matches.filter(document_type=document_type)
        if nationality:
            customer_matches = customer_matches.filter(nationality=nationality)
            guest_matches = guest_matches.filter(nationality=nationality)
        customer = customer_matches.order_by("pk").first()
        if customer is None:
            guest = guest_matches.order_by("-created_at", "-pk").first()
            if guest and guest.customer_id:
                customer = guest.customer
    if customer is None and guest is None:
        return JsonResponse({"found": False})
    values = {}
    source = customer or guest
    for field_name in (
        "first_name", "last_name", "turkish_identity_number", "document_number",
        "document_type", "nationality", "title", "birth_date", "marital_status",
        "gender", "residence_address", "birthplace", "registry_province",
        "registry_district",
    ):
        value = getattr(source, field_name, "")
        values[field_name] = value.isoformat() if hasattr(value, "isoformat") else value
    # Guest stay details are the best source for registration-form fields when
    # the customer master record is incomplete or has older information.
    if guest is not None:
        for field_name in (
            "first_name", "last_name", "turkish_identity_number", "document_number",
            "document_type", "nationality", "title", "birth_date", "marital_status",
            "gender", "residence_address", "birthplace", "registry_province",
            "registry_district",
        ):
            value = getattr(guest, field_name, "")
            if value not in (None, ""):
                values[field_name] = value.isoformat() if hasattr(value, "isoformat") else value
    return JsonResponse({
        "found": True,
        "customer_id": customer.pk if customer else None,
        "values": values,
    })


@xframe_options_sameorigin
def customer_entry(request, pk=None, guest_pk=None, slot_number=None, room_plan_id=None):
    reservation = get_object_or_404(Reservation, pk=pk) if pk is not None else None
    guest = get_object_or_404(Guest.objects.select_related("customer"), pk=guest_pk, reservation=reservation) if guest_pk is not None else None
    room_plan = None
    draft_signature = None
    if slot_number is not None:
        # Legacy single-room guest-slot URLs do not carry room_plan_id.
        # Resolve their only plan so later guest slots use the same per-plan
        # validation and draft-signature flow as explicitly scoped URLs.
        if room_plan_id is not None:
            room_plan = get_object_or_404(
                ReservationRoomPlan, pk=room_plan_id, reservation=reservation,
            )
        elif reservation is not None:
            # The legacy URL is safe to resolve when the reservation has
            # exactly one room plan, even if room_count metadata is stale.
            # Never guess when multiple plans exist.
            only_plan = reservation.room_plans.order_by("position").first()
            if only_plan and reservation.room_plans.count() == 1:
                room_plan = only_plan

        if room_plan is None:
            if (
                guest is not None
                or reservation is None
                or reservation.room_count != 1
                or reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
                or slot_number < 1
                or slot_number > reservation.guest_count
                or slot_number != reservation.guests.count() + 1
            ):
                raise Http404
        else:
            if (
                guest is not None
                or reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)
                or slot_number < 1
                or slot_number > (max(
                    _room_plan_guest_queryset(room_plan).count(),
                    room_plan.planned_guest_count or 0,
                ) + 1)
            ):
                raise Http404
            draft = room_plan.guest_drafts.filter(slot_number=slot_number).first()
            draft_signature = signing.dumps(
                [room_plan.pk, slot_number, [draft.first_name, draft.last_name, draft.vehicle_plate] if draft else None],
                salt="hotel.guest-draft",
            )
    if reservation and not guest and slot_number is None and reservation.status != Reservation.Status.CHECKED_IN:
        messages.error(request, _("Misafir bilgileri yalnızca check-in yapılmış konaklamaya eklenebilir."))
        return redirect("reservation_detail", pk=pk)
    if guest:
        # The customer ID submitted by the form is authoritative when an old
        # customer record was selected in the identity lookup. This ensures
        # saving edits updates that Customer row instead of creating a new one.
        customer_id = (
            request.POST.get("customer") if request.method == "POST" else request.GET.get("customer")
        )
        if customer_id and (
            not customer_id.isascii() or not customer_id.isdecimal() or len(customer_id) > 18
        ):
            raise Http404
        customer = (
            get_object_or_404(Customer, pk=customer_id)
            if customer_id else guest.customer
        )
        initial = {field: getattr(guest, field) for field in CUSTOMER_GUEST_FIELDS}
        if guest.vehicle_plate is not None:
            initial["vehicle_plate"] = guest.vehicle_plate
        initial["stay_room"] = guest.room_id or reservation.room_id
    else:
        customer_id = (
            request.POST.get("customer") if request.method == "POST" else request.GET.get("customer")
        )
        if customer_id and (not customer_id.isascii() or not customer_id.isdecimal() or len(customer_id) > 18):
            raise Http404
        customer = get_object_or_404(Customer, pk=customer_id) if customer_id else None
        initial = {"stay_room": room_plan.room_id} if room_plan else None
        if slot_number is not None and not room_plan and slot_number == 1 and reservation and not reservation.guests.exists():
            initial = {
                "first_name": reservation.guest_first_name,
                "last_name": reservation.guest_last_name,
            }
        if room_plan and draft:
            initial.update({
                "first_name": draft.first_name, "last_name": draft.last_name,
                "vehicle_plate": draft.vehicle_plate,
            })
    initial_room_ids = [room.pk for room in reservation.assigned_rooms] if reservation else []
    form = CustomerForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        instance=customer, initial=initial, reservation=reservation,
    )
    if room_plan and "stay_room" in form.fields:
        if room_plan.room_id:
            form.fields["stay_room"].queryset = Room.objects.filter(pk=room_plan.room_id)
        else:
            form.fields["stay_room"].required = False
            form.fields["stay_room"].queryset = Room.objects.none()
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            def save_customer():
                saved_customer = form.save()
                # Customer profile edits refresh only current/future linked stays.
                # Checked-out Guest rows remain historical snapshots.
                sync_customer_to_active_guests(saved_customer)
                photo = form.cleaned_data["photo_upload"]
                if photo:
                    image, content_type = photo
                    CustomerPhoto.objects.update_or_create(
                        customer=saved_customer,
                        defaults={"image": image, "content_type": content_type},
                    )
                return saved_customer

            if not reservation:
                save_customer()
                messages.success(request, _("Müşteri bilgileri kaydedildi."))
                if request.GET.get("popup") == "1":
                    return HttpResponse("<!doctype html><script>parent.postMessage('otelsys-customer-saved', location.origin);</script>")
                return redirect("customer_search")
            reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            if slot_number is None and not guest and reservation.status != Reservation.Status.CHECKED_IN:
                messages.error(request, _("Konaklama artık check-in durumunda değil."))
                return redirect("reservation_detail", pk=pk)
            if slot_number is not None:
                if room_plan_id is None:
                    slot_is_valid = (
                        reservation.room_count == 1
                        and reservation.status in (
                            Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                        )
                        and slot_number <= reservation.guest_count
                        and slot_number == reservation.guests.count() + 1
                    )
                else:
                    room_plan = get_object_or_404(
                        ReservationRoomPlan.objects.select_for_update(),
                        pk=room_plan_id, reservation=reservation,
                    )
                    slot_is_valid = (
                        True
                        and reservation.status in (
                            Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN,
                        )
                        and slot_number <= (max(
                    _room_plan_guest_queryset(room_plan).count(),
                    room_plan.planned_guest_count or 0,
                ) + 1)
                    )
                if not slot_is_valid:
                    messages.error(request, _("Bu boş müşteri satırı artık kullanılamıyor."))
                    return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')
                if room_plan:
                    current_draft = room_plan.guest_drafts.filter(slot_number=slot_number).first()
                    try:
                        submitted_draft = signing.loads(
                            request.POST.get("draft_signature", ""), salt="hotel.guest-draft", max_age=3600,
                        )
                    except signing.BadSignature:
                        submitted_draft = None
                    current_snapshot = [
                        room_plan.pk, slot_number,
                        [current_draft.first_name, current_draft.last_name, current_draft.vehicle_plate]
                        if current_draft else None,
                    ]
                    if submitted_draft != current_snapshot and (current_draft or submitted_draft is not None):
                        messages.error(request, _("Müşteri satırı değişti; lütfen yeniden açın."))
                        return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')
            if [room.pk for room in reservation.assigned_rooms] != initial_room_ids:
                messages.error(request, _("Rezervasyonun oda atamaları değişti; lütfen yeniden deneyin."))
                if slot_number is not None:
                    return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')
                return redirect("folio_guest", pk=pk, guest_pk=guest_pk) if guest else redirect("customer_entry", pk=pk)
            if not guest:
                candidate_customer = form.save(commit=False)
                target_room = room_plan.room if room_plan else (form.cleaned_data.get("stay_room") or reservation.room)
                if _customer_is_staying_in_another_room(candidate_customer, target_room):
                    form.add_error(None, _("Bu misafir şu anda başka bir odada konaklıyor; aynı misafir başka odaya eklenemez."))
                    return render(request, "hotel/customer_entry.html", {
                        "reservation": reservation, "customer": customer, "guest": guest, "form": form,
                        "slot_number": slot_number, "room_plan": room_plan, "draft_signature": draft_signature,
                        "has_photo": bool(customer and CustomerPhoto.objects.filter(customer=customer).exists()),
                        "left_fields": [form[name] for name in ("last_name", "first_name", "credit_type", "credit_description", "document_type", "nationality", "document_number", "language", "title", "vip", "currency", "wedding_date", "notification_type", "accepts_email", "email", "phone", "tax_office", "tax_number", "vehicle_plate", "occupation", "integration_code")],
                        "right_fields": [form[name] for name in ("turkish_identity_number", "gender", "father_name", "mother_name", "birthplace", "birth_date", "marital_status", "blood_type", "registry_province", "registry_district", "registry_village", "volume_number", "family_number", "sequence_number", "issued_date", "issued_place", "residence_address", "city", "district", "residence_country", "source", "description", "discount_percent")],
                        "flags": [form[name] for name in ("is_member", "kvkk", "is_regular", "accepts_phone", "accepts_promotions")],
                        "districts": TURKEY_DISTRICTS,
                        "highlighted": {"first_name", "last_name", "document_type", "nationality", "document_number", "gender", "birthplace", "birth_date", "marital_status", "residence_address"},
                    })
            if guest:
                locked_guest = get_object_or_404(Guest.objects.select_for_update(), pk=guest.pk, reservation=reservation)
                old_guest_name = f"{locked_guest.first_name} {locked_guest.last_name}".strip()
                if locked_guest.customer_id != guest.customer_id:
                    messages.error(request, _("Misafir kaydı değişti; lütfen yeniden deneyin."))
                    return redirect("folio_guest", pk=pk, guest_pk=guest_pk)
                customer = save_customer()
                for field in CUSTOMER_GUEST_FIELDS:
                    setattr(locked_guest, field, getattr(customer, field))
                locked_guest.vehicle_plate = customer.vehicle_plate
                locked_guest.customer = customer
                selected_room = form.cleaned_data.get("stay_room") or locked_guest.room or reservation.room
                locked_guest.room = selected_room
                if reservation.room_count > 1:
                    locked_guest.room_plan = (
                        reservation.room_plans.filter(room=selected_room).first()
                        if selected_room else
                        reservation.room_plans.filter(
                            pk=locked_guest.room_plan_id, room__isnull=True,
                        ).first()
                    )
                locked_guest.citizenship = Guest.Citizenship.TURKISH if customer.nationality == "TC" else Guest.Citizenship.FOREIGN
                locked_guest.full_clean()
                locked_guest.save()
                new_guest_name = f"{locked_guest.first_name} {locked_guest.last_name}".strip()
                if old_guest_name != new_guest_name:
                    _log_reservation_activity(
                        reservation=reservation,
                        user=request.user,
                        activity_code="guest_name_changed",
                        description=_("Oda müşteri ismi değiştirildi."),
                        room=selected_room,
                        old_value=old_guest_name,
                        new_value=new_guest_name,
                    )
                messages.success(request, _("Misafir bilgileri kaydedildi."))
                if request.GET.get("popup") == "1":
                    return HttpResponse("<!doctype html><script>parent.postMessage('otelsys-customer-saved', location.origin);</script>")
                if request.GET.get("return_to") == "reservation":
                    return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')
                return redirect("room_folio", pk=pk)
            if customer and Guest.objects.filter(reservation=reservation, customer=customer).exists() and slot_number is None:
                form.add_error(None, _("Bu misafir bu konaklamaya zaten eklenmiş."))
            else:
                customer = save_customer()
                guest = Guest(
                    reservation=reservation, customer=customer,
                    room=room_plan.room if room_plan else (
                        form.cleaned_data.get("stay_room") or reservation.room
                    ),
                    room_plan=room_plan,
                    # The guest's personal check-in date is the business day
                    # on which this guest record is actually added, not the
                    # reservation's originally planned arrival date.
                    check_in_date=lock_business_day().date,
                    check_out_date=(room_plan.check_out if room_plan and room_plan.check_out else reservation.check_out),
                    vehicle_plate=customer.vehicle_plate,
                    citizenship=Guest.Citizenship.TURKISH if customer.nationality == "TC" else Guest.Citizenship.FOREIGN,
                    **{field: getattr(customer, field) for field in CUSTOMER_GUEST_FIELDS},
                )
                guest.full_clean()
                guest.save()
                if room_plan and slot_number is not None:
                    room_plan.guest_drafts.filter(slot_number=slot_number).delete()
                messages.success(request, _("Misafir bilgileri kaydedildi."))
                if request.GET.get("popup") == "1":
                    return HttpResponse("<!doctype html><script>parent.postMessage('otelsys-customer-saved', location.origin);</script>")
                if request.GET.get("return_to") == "reservation":
                    return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=customers')
                if slot_number is not None:
                    folio_url = reverse("room_folio", args=[pk])
                    if room_plan:
                        folio_url = f"{folio_url}?room_plan={room_plan.pk}"
                    return redirect(folio_url)
                return redirect("room_folio", pk=pk)
    left = (
        "last_name", "first_name", "credit_type", "credit_description", "document_type",
        "nationality", "document_number", "language", "title", "vip", "currency",
        "wedding_date", "notification_type", "accepts_email", "email", "phone",
        "tax_office", "tax_number", "vehicle_plate", "occupation", "integration_code",
    )
    right = (
        "turkish_identity_number", "gender", "father_name", "mother_name", "birthplace",
        "birth_date", "marital_status", "blood_type", "registry_province", "registry_district",
        "registry_village", "volume_number", "family_number", "sequence_number", "issued_date",
        "issued_place", "residence_address", "city", "district", "residence_country",
        "source", "description", "discount_percent",
    )
    return render(request, "hotel/customer_entry.html", {
        "reservation": reservation, "customer": customer, "guest": guest, "form": form,
        "slot_number": slot_number,
        "room_plan": room_plan,
        "draft_signature": draft_signature,
        "has_photo": bool(customer and CustomerPhoto.objects.filter(customer=customer).exists()),
        "left_fields": [form[name] for name in left],
        "right_fields": [form[name] for name in right],
        "flags": [form[name] for name in ("is_member", "kvkk", "is_regular", "accepts_phone", "accepts_promotions")],
        "districts": TURKEY_DISTRICTS,
        "highlighted": {
            "first_name", "last_name", "document_type", "nationality", "document_number",
            "gender", "birthplace", "birth_date", "marital_status", "residence_address",
        },
    })


@login_required
@require_POST
def customer_delete(request, pk):
    with transaction.atomic():
        customer = get_object_or_404(Customer.objects.select_for_update(), pk=pk)
        # Keep the historical guest and reservation snapshot, but detach the
        # customer master record so it can be safely removed.
        Guest.objects.filter(customer=customer).update(customer=None)
        customer.delete()
    messages.success(request, _("Müşteri kaydı silindi. Konaklama geçmişi korundu."))
    if request.GET.get("popup") == "1":
        return HttpResponse("<!doctype html><script>parent.postMessage('otelsys-customer-deleted', location.origin);</script>")
    return redirect("customer_search")


@login_required
@xframe_options_sameorigin
@require_GET
def customer_search(request):
    reservation = None
    assignment_guest = None
    assignment_slot = None
    assignment_plan = None
    reservation_id = request.GET.get("reservation")
    if reservation_id:
        if not reservation_id.isascii() or not reservation_id.isdecimal() or len(reservation_id) > 18:
            raise Http404
        guest_id = request.GET.get("guest")
        slot_id = request.GET.get("slot")
        plan_id = request.GET.get("plan")
        if (guest_id and (slot_id or plan_id)) or (plan_id and not slot_id):
            raise Http404
        allowed_statuses = [Reservation.Status.CHECKED_IN]
        if guest_id or slot_id:
            raw_id = guest_id or slot_id
            if not raw_id.isascii() or not raw_id.isdecimal() or len(raw_id) > 18:
                raise Http404
            allowed_statuses.append(Reservation.Status.RESERVED)
        reservation = get_object_or_404(
            Reservation, pk=reservation_id, status__in=allowed_statuses,
        )
        if guest_id:
            assignment_guest = get_object_or_404(Guest, pk=guest_id, reservation=reservation)
            if reservation.room_count > 1 and (
                not reservation.has_complete_room_guest_distribution
                or _room_plan_for_guest(reservation, assignment_guest) is None
            ):
                raise Http404
        elif slot_id:
            assignment_slot = int(slot_id)
            if plan_id:
                if not plan_id.isascii() or not plan_id.isdecimal() or len(plan_id) > 18:
                    raise Http404
                assignment_plan = get_object_or_404(
                    ReservationRoomPlan, pk=plan_id, reservation=reservation,
                )
                if (
                    not reservation.has_complete_room_guest_distribution
                    or assignment_slot < 1
                    or assignment_slot > assignment_plan.planned_guest_count
                    or assignment_slot != _room_plan_guest_queryset(assignment_plan).count() + 1
                ):
                    raise Http404
            elif (
                reservation.room_count != 1
                or assignment_slot < 1
                or assignment_slot > reservation.guest_count
                or assignment_slot != reservation.guests.count() + 1
            ):
                raise Http404
    customers = Customer.objects.prefetch_related(
        "stays__room", "stays__reservation",
    )
    columns = [
        ("first_name", _("Ad")), (None, _("Hes Kodu")), ("last_name", _("Soyad")),
        ("birth_date", _("Doğum Tarihi")), ("volume_number", _("Cilt No")),
        ("wedding_date", _("Evlilik Tarihi")), ("father_name", _("Baba Ad")),
        ("mother_name", _("Anne Ad")), ("is_regular", _("Sürekli Müşteri")),
        ("marital_status", _("Medeni Hali")), ("gender", _("Cinsiyet")),
        ("title", _("Ünvan")), ("nationality", _("Ülke")), ("vip", _("Vip")),
        ("currency", _("Döviz")), ("language", _("Dil")), ("credit_type", _("Kredi Tipi")),
        ("email", _("Email")), ("is_member", _("Üyelik")), ("phone", _("Telefon")),
        (None, _("GSM")), ("residence_address", _("Adres")), ("kvkk", _("KVKK")),
        ("source", _("Müşteri Sob")), (None, _("Geceleme")), ("first_stay", _("İlk Konaklama")),
        ("last_stay", _("Son Konaklama")), ("stay_count", _("Rez.Adet")), ("description", _("Müşteri Açıklama")),
        ("discount_percent", _("İndirim Yüzde")),
    ]
    rows = []
    for customer in customers:
        stays = list(customer.stays.all())
        rooms = sorted({str(stay.room.number) for stay in stays if stay.room_id})
        values = []
        for field, label in columns:
            if field == "stay_count":
                value = len(stays)
            elif field in ("first_stay", "last_stay"):
                dates = [stay.reservation.checked_in_on for stay in stays]
                value = (min(dates) if field == "first_stay" else max(dates)) if dates and all(dates) else ""
            else:
                value = getattr(customer, field) if field else ""
            if isinstance(value, date):
                value = value.strftime("%d.%m.%Y")
            elif isinstance(value, bool):
                value = "✓" if value else ""
            elif field == "credit_type":
                value = customer.get_credit_type_display()
            values.append(value if value is not None else "")
        rows.append({
            "customer": customer,
            "values": values,
            "rooms": rooms,
            "stays": stays,
        })
    return render(request, "hotel/customer_search.html", {
        "reservation": reservation, "columns": columns, "rows": rows,
        "rooms": Room.objects.order_by("number"), "assignment_guest": assignment_guest,
        "assignment_slot": assignment_slot, "assignment_plan": assignment_plan,
    })


@login_required
@require_http_methods(["GET", "POST"])
@_log_view_exceptions
def group_check_in(request):
    """Select individual reserved room plans and check in only those rooms."""
    if request.method == "POST":
        selected_ids = request.POST.getlist("room_plan")
        if (
            not selected_ids or len(selected_ids) > MAX_GUESTS_PER_CHECK_IN
            or len(set(selected_ids)) != len(selected_ids)
            or any(not value.isascii() or not value.isdigit() or len(value) > 18 for value in selected_ids)
        ):
            messages.error(request, _("Check-in için en az bir geçerli oda seçin."))
            return redirect("group_check_in")

        with transaction.atomic():
            day = lock_business_day()
            plans = list(
                ReservationRoomPlan.objects.select_for_update(of=("self",))
                .filter(pk__in=selected_ids)
                .select_related("reservation", "room")
                .order_by("pk")
            )
            if len(plans) != len(selected_ids):
                messages.error(request, _("Seçilen odalardan biri artık mevcut değil."))
                return redirect("group_check_in")

            reservation_ids = sorted({plan.reservation_id for plan in plans})
            locked_reservations = {
                item.pk: item for item in Reservation.objects.select_for_update()
                .filter(pk__in=reservation_ids).order_by("pk")
            }
            room_ids = [plan.room_id for plan in plans]
            if any(room_id is None for room_id in room_ids) or len(set(room_ids)) != len(room_ids):
                messages.error(request, _("Seçilen odaların oda atamalarını kontrol edin."))
                return redirect("group_check_in")
            locked_rooms = {
                room.pk: room for room in Room.objects.select_for_update()
                .filter(pk__in=room_ids).order_by("pk")
            }

            invalid = False
            dirty_rooms = []
            for plan in plans:
                reservation = locked_reservations.get(plan.reservation_id)
                room = locked_rooms[plan.room_id]
                if room.housekeeping_status != Room.HousekeepingStatus.CLEAN:
                    dirty_rooms.append(room.number)
                if (
                    reservation is None
                    or reservation.status in (Reservation.Status.CANCELLED, Reservation.Status.CHECKED_OUT)
                    or reservation.booking_status == Reservation.BookingStatus.CANCELLED
                    or plan.effective_status != Reservation.Status.RESERVED
                    or plan.effective_check_in > day.date
                    or plan.effective_check_out <= day.date
                    or not room_available_for_stay(
                        room, plan.effective_check_in,
                        plan.effective_check_out, ignore_reservation_id=reservation.pk,
                    )
                ):
                    invalid = True
            if dirty_rooms:
                room_list = ", ".join(sorted(set(dirty_rooms)))
                messages.warning(
                    request,
                    _("ODALAR CHECK-IN İÇİN HAZIR DEĞİL! Kirli veya hazır olmayan odalar: %(rooms)s. Lütfen odalar hazırlandıktan sonra tekrar deneyin. Hiçbir odaya check-in yapılmadı.")
                    % {"rooms": room_list},
                )
                return redirect("group_check_in")
            if invalid:
                messages.error(request, _("Seçilen odalardan en az biri check-in için uygun değil. Hiçbir odaya işlem uygulanmadı."))
                return redirect("group_check_in")

            plans_by_reservation = {}
            for plan in plans:
                plan.status = Reservation.Status.CHECKED_IN
                plan.checked_in_on = day.date
                plan.checked_out_on = None
                plan.checked_out_at = None
                plan.save(update_fields=["status", "checked_in_on", "checked_out_on", "checked_out_at"])
                plans_by_reservation.setdefault(plan.reservation_id, []).append(plan)
                _log_reservation_activity(
                    reservation=locked_reservations[plan.reservation_id],
                    user=request.user, room=locked_rooms[plan.room_id],
                    activity_code="ODA CHECKIN",
                    description="Seçili odalar için grup check-in",
                    old_value=Reservation.Status.RESERVED,
                    new_value=Reservation.Status.CHECKED_IN,
                )

            for reservation_id in reservation_ids:
                reservation = locked_reservations[reservation_id]
                all_plans = list(
                    ReservationRoomPlan.objects.select_for_update(of=("self",))
                    .filter(reservation_id=reservation_id).select_related("room").order_by("position")
                )
                # Persist each sibling's own pre-check-in state before updating
                # the reservation aggregate; otherwise NULL siblings inherit the
                # parent's CHECKED_IN status through effective_status.
                _initialize_room_statuses(reservation, all_plans)
                _sync_reservation_status(reservation, all_plans, day)

        messages.success(request, _("Seçtiğiniz odaların check-in işlemi tamamlandı."))
        return redirect("rooms")

    room_plans = list(
        ReservationRoomPlan.objects.filter(
            room__isnull=False, reservation__status=Reservation.Status.RESERVED,
        ).select_related("reservation", "room").order_by(
            "effective_check_in" if False else "reservation__check_in", "room__number", "pk"
        )
    )
    eligible_room_plans = [
        plan for plan in room_plans
        if plan.effective_status == Reservation.Status.RESERVED
        and plan.effective_check_in <= current_business_day().date < plan.effective_check_out
    ]
    return render(request, "hotel/group_check_in_select.html", {"room_plans": eligible_room_plans})


@login_required
@require_POST
def cancel_room_check_in(request, pk):
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        has_individual_stays = _has_individual_stays(reservation)
        cancellation_error = (
            _("Çok odalı rezervasyonlarda check-in iptalini oda kartından yapın.")
            if reservation.room_count > 1 and has_individual_stays
            else check_in_cancellation_error(reservation, day.date)
        )
        if cancellation_error:
            messages.error(request, cancellation_error)
        else:
            plans = list(
                reservation.room_plans.select_for_update(of=("self",))
                .select_related("room").order_by("position")
            )
            room_ids = {reservation.room_id} if reservation.room_id else set()
            room_ids.update(
                reservation.additional_room_assignments.values_list("room_id", flat=True)
            )
            room_ids.update(plan.room_id for plan in plans if plan.room_id)
            if not room_ids:
                messages.error(request, _("Rezervasyona atanmış oda bulunamadı."))
            else:
                list(Room.objects.select_for_update().filter(pk__in=room_ids).order_by("pk"))
                reservation.guests.all().delete()
                if has_individual_stays:
                    for plan in plans:
                        # A NULL plan status inherits the parent's CHECKED_IN state.
                        # Compare effective_status before changing the aggregate,
                        # then explicitly restore that plan to RESERVED.
                        if plan.effective_status == Reservation.Status.CHECKED_IN:
                            plan.status = Reservation.Status.RESERVED
                            plan.checked_in_on = None
                            plan.checked_out_on = None
                            plan.checked_out_at = None
                            plan.save(update_fields=["status", "checked_in_on", "checked_out_on", "checked_out_at"])
                    for room in Room.objects.select_for_update().filter(
                        pk__in=[plan.room_id for plan in plans if plan.room_id]
                    ).order_by("pk"):
                        room.housekeeping_status = Room.HousekeepingStatus.DIRTY
                        room.housekeeping_updated_at = timezone.now()
                        room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
                    _sync_reservation_status(reservation, plans, day)
                else:
                    reservation.status = Reservation.Status.RESERVED
                    reservation.checked_in_on = None
                    reservation.checked_out_at = None
                    reservation.checked_out_on = None
                    reservation.save(update_fields=["status", "checked_in_on", "checked_out_at", "checked_out_on"])
                messages.success(request, _("Oda check-in işlemi iptal edildi; oda rezervasyon durumuna döndü."))
    if request.POST.get("return_to") == "rooms":
        return redirect("rooms")
    return redirect("room_folio", pk=pk)


@login_required
@require_POST
def cancel_room_plan_check_in(request, pk, room_plan_id):
    """Cancel check-in for one room plan without changing MASTER folio movements."""
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        plans = list(
            reservation.room_plans.select_for_update(of=("self",)).select_related("room").order_by("position")
        )
        plan = next((item for item in plans if item.pk == room_plan_id), None)
        if plan is None or not plan.room_id:
            messages.error(request, _("Oda planı bulunamadı veya odaya atanmamış."))
        elif plan.effective_status != Reservation.Status.CHECKED_IN:
            messages.error(request, _("Check-in iptali yalnızca check-in yapılmış odalarda kullanılabilir."))
        elif plan.checked_in_on is None:
            messages.error(request, _("Check-in işlem tarihi bilinmediği için iptal yapılamaz."))
        elif plan.checked_in_on != day.date:
            messages.error(request, _("Check-in yalnızca giriş yapılan gün iptal edilebilir."))
        else:
            room = Room.objects.select_for_update().get(pk=plan.room_id)
            Guest.objects.select_for_update().filter(reservation=reservation).filter(
                Q(room_plan=plan) | Q(room=room, room_plan__isnull=True)
            ).delete()
            plan.status = Reservation.Status.RESERVED
            plan.checked_in_on = None
            plan.checked_out_on = None
            plan.checked_out_at = None
            plan.save(update_fields=["status", "checked_in_on", "checked_out_on", "checked_out_at"])
            room.housekeeping_status = Room.HousekeepingStatus.DIRTY
            room.housekeeping_updated_at = timezone.now()
            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            _sync_reservation_status(reservation, plans, day)
            messages.success(request, _("Oda check-in işlemi iptal edildi; diğer odalar ve finansal hareketler korunuldu."))
    return redirect("rooms")



@login_required
@require_POST
def undo_checkout(request, pk, room_plan_id=None):
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if room_plan_id is not None:
            plans = list(reservation.room_plans.select_for_update(of=("self",)).select_related("room").order_by("position"))
            plan = next((item for item in plans if item.pk == room_plan_id), None)
            if not plan or plan.status != Reservation.Status.CHECKED_OUT or plan.checked_out_on != day.date or not plan.room_id:
                messages.error(request, _("Checkout yalnızca yapıldığı iş gününde geri alınabilir."))
                return redirect(f'{reverse("reservation_search_popup")}?tab=departed')
            room = Room.objects.select_for_update().get(pk=plan.room_id)
            plan.status = Reservation.Status.CHECKED_IN
            plan.checked_out_on = None
            plan.checked_out_at = None
            plan.save(update_fields=["status", "checked_out_on", "checked_out_at"])
            room.housekeeping_status = Room.HousekeepingStatus.DIRTY
            room.housekeeping_updated_at = timezone.now()
            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            _sync_reservation_status(reservation, plans, day)
        else:
            if reservation.status != Reservation.Status.CHECKED_OUT or reservation.checked_out_on != day.date:
                messages.error(request, _("Checkout yalnızca yapıldığı iş gününde geri alınabilir."))
                return redirect(f'{reverse("reservation_search_popup")}?tab=departed')
            room_ids = [room.pk for room in reservation.assigned_rooms]
            rooms = list(Room.objects.select_for_update().filter(pk__in=room_ids).order_by("pk"))
            reservation.status = Reservation.Status.CHECKED_IN
            reservation.checked_out_on = None
            reservation.checked_out_at = None
            reservation.save(update_fields=["status", "checked_out_on", "checked_out_at"])
            for room in rooms:
                room.housekeeping_status = Room.HousekeepingStatus.DIRTY
                room.housekeeping_updated_at = timezone.now()
                room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
        messages.success(request, _("Checkout geri alındı. Rezervasyon yeniden açıldı; oda kirli durumda bırakıldı."))
    return redirect(f'{reverse("reservation_search_popup")}?tab=departed')


@login_required
@require_http_methods(["GET", "POST"])
def check_out(request, pk):
    modal = request.GET.get("modal") == "1"
    if request.method == "GET":
        reservation = get_object_or_404(
            Reservation.objects.select_related("room").prefetch_related(
                "guests", "additional_room_assignments__room",
            ),
            pk=pk,
        )
        if reservation.room_count > 1 or _has_individual_stays(reservation):
            messages.error(request, _("Bu rezervasyonda check-out işlemini oda bazında yapın."))
            return redirect(f'{reverse("reservation_screen", args=[pk])}?tab=rooms')
        if reservation.status != Reservation.Status.CHECKED_IN or not reservation.has_all_rooms_assigned:
            messages.error(request, _("Yalnızca oda atanmış, check-in yapılmış konaklamalar check-out edilebilir."))
            return redirect("room_folio", pk=pk)
        balance_gate = _checkout_balance_gate(request, reservation)
        if balance_gate:
            return balance_gate
        day = current_business_day()
        return render(request, "hotel/checkout.html", {
            "reservation": reservation,
            "balance": reservation_balance(reservation), "modal": modal,
            "early_checkout": reservation.check_out > day.date,
            "return_to": request.GET.get("return_to", ""),
        })

    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "guests", "additional_room_assignments__room",
        ), pk=pk,
    )
    balance_gate = _checkout_balance_gate(request, reservation)
    if balance_gate:
        return balance_gate
    day = current_business_day()
    accommodation = _checkout_accommodation_details(reservation, day.date)
    if accommodation:
        return redirect(f"{reverse('room_posting', args=[pk])}?checkout=1&modal=1")
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if reservation.room_count > 1 or _has_individual_stays(reservation):
            messages.error(request, _("Bu rezervasyonda check-out işlemini oda bazında yapın."))
        elif reservation.room_id is None:
            messages.error(request, _("Check-out öncesinde bu rezervasyona oda atayın."))
        elif not reservation.has_all_rooms_assigned:
            messages.error(request, _("Check-out öncesinde rezervasyonun tüm odalarını atayın."))
        elif reservation.status != Reservation.Status.CHECKED_IN:
            messages.error(request, _("Check-out öncesinde check-in yapılmış olmalıdır."))
        else:
            reservation.status = Reservation.Status.CHECKED_OUT
            reservation.checked_out_at = timezone.now()
            reservation.checked_out_on = day.date
            reservation.save(update_fields=["status", "checked_out_at", "checked_out_on"])
            rooms = Room.objects.select_for_update().filter(
                pk__in=[room.pk for room in reservation.assigned_rooms],
            ).order_by("pk")
            for room in rooms:
                room.housekeeping_status = Room.HousekeepingStatus.DIRTY
                room.housekeeping_updated_at = timezone.now()
                room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            messages.success(request, _("Check-out tamamlandı."))
            print_folio = request.POST.get("print_folio") == "1"
            print_invoice = request.POST.get("print_invoice") == "1"
            if print_folio and print_invoice:
                return render(request, "hotel/checkout_print_options.html", {
                    "reservation": reservation,
                })
            if print_folio:
                return redirect(f"{reverse('folio_preview', args=[pk])}?print=1")
            if print_invoice:
                return redirect(f"{reverse('room_invoice', args=[pk])}?print=1")
            if request.GET.get("return_to") == "night_audit":
                return redirect("night_audit")
    if request.GET.get("return_to") == "night_audit":
        return redirect("night_audit")
    return redirect("rooms")


@login_required
def guests_dashboard(request):
    """List registered guests currently checked into the hotel."""
    guests = Guest.objects.filter(
        Q(
            room_plan__status=Reservation.Status.CHECKED_IN,
        )
        | Q(
            room_plan__isnull=True,
            reservation__status=Reservation.Status.CHECKED_IN,
        )
        | Q(
            room_plan__status__isnull=True,
            reservation__status=Reservation.Status.CHECKED_IN,
        )
    ).select_related(
        "reservation", "room", "room_plan__room", "customer",
    ).filter(
        Q(room__isnull=False)
        | Q(room_plan__room__isnull=False)
        | Q(reservation__room__isnull=False)
    )
    search = request.GET.get("q", "").strip()
    group = request.GET.get("group", "").strip()
    country = request.GET.get("country", "").strip()
    age_filter = request.GET.get("age", "").strip()
    if age_filter == "child":
        today = timezone.localdate()
        try:
            age_11_cutoff = today.replace(year=today.year - 11)
        except ValueError:
            age_11_cutoff = date(today.year - 11, 2, 28)
        guests = guests.filter(birth_date__gt=age_11_cutoff)
    else:
        age_filter = ""
    if search:
        guests = guests.filter(
            Q(room__number__icontains=search)
            | Q(room_plan__room__number__icontains=search)
            | Q(reservation__room__number__icontains=search)
            | Q(reservation__reservation_id__icontains=search)
            | Q(last_name__icontains=search) | Q(first_name__icontains=search)
            | Q(reservation__guest_last_name__icontains=search)
            | Q(reservation__guest_first_name__icontains=search)
            | Q(reservation__agency__icontains=search)
            | Q(reservation__reservation_group__icontains=search)
            | Q(nationality__icontains=search)
            | Q(turkish_identity_number__icontains=search)
            | Q(document_number__icontains=search)
            | Q(reservation__phone__icontains=search)
        )
    if group:
        guests = guests.filter(reservation__reservation_group=group)
    if country:
        guests = guests.filter(nationality=country)
    guests = guests.order_by(
        "room__number", "room_plan__room__number", "reservation__room__number",
        "reservation__reservation_id", "pk",
    )
    total_guests = guests.count()
    total_rooms = guests.values("room_id", "room_plan__room_id", "reservation__room_id").distinct().count()
    page_size = request.GET.get("page_size", "20")
    if page_size not in {"20", "50", "100"}:
        page_size = "20"
    page_obj = Paginator(guests, int(page_size)).get_page(request.GET.get("page"))
    countries = Guest.objects.filter(
        Q(room_plan__status=Reservation.Status.CHECKED_IN)
        | Q(room_plan__isnull=True, reservation__status=Reservation.Status.CHECKED_IN)
        | Q(room_plan__status__isnull=True, reservation__status=Reservation.Status.CHECKED_IN)
    ).exclude(nationality="").values_list("nationality", flat=True).distinct().order_by("nationality")
    return render(request, "hotel/guests_dashboard.html", {
        "page_obj": page_obj, "guests": page_obj.object_list,
        "total_guests": total_guests, "total_rooms": total_rooms,
        "search": search, "selected_group": group, "selected_country": country,
        "age_filter": age_filter,
        "group_choices": Reservation.ReservationGroup.choices,
        "countries": countries, "page_size": page_size,
    })
