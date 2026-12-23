import calendar
import secrets
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.contrib import messages
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.utils import timezone
from django.utils.translation import gettext as _

from .forms import (
    MAX_GUESTS_PER_CHECK_IN, AssistantAvailabilityForm, FolioSaveForm,
    AssistantOnlineRateForm, AssistantPreReservationForm, AuditReservationForm, CashDateForm, NightAuditPriceForm,
    OpeningBalanceForm, ReservationEntryForm, ReservationForm, ReservationPlanDateForm,
    ReservationStatusForm, RoomPaymentForm, guest_formset,
)
from .exchange_rates import TCMBRateUnavailable, get_tcmb_rate, get_tcmb_rates
from .ai_assistant import AssistantAIUnavailable, process_ai_message
from .help_agent import (
    _availability_reply, add_message, confirm_pending_action, process_message,
)
from .models import (
    RoomFolio, generate_folio_number,
    CURRENCY_CHOICES, FolioChangeLog, Guest, MasterFolio, MasterFolioMovement,
    NightAudit, NightAuditPosting, Reservation, ReservationRoomPlan,
    ReservationNightlyRate, Room, RoomPayment, RoomTypeRate,
)
from .night_audit import (
    audit_signature_data, audit_snapshot, current_business_day, lock_business_day,
    reservation_balance,
)
from .services import check_in_cancellation_error, room_reservation_for_today
from .room_inventory import (
    ROOM_TYPE_RANKS, availability_options, free_rooms_for_stay, room_available_for_stay,
    tariff_schedule,
)
from .online_rates import OnlineRateUnavailable, search_online_hotel_rates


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
                if settings.GEMINI_API_KEY:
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


@login_required
def rooms_dashboard(request):
    business_day = current_business_day()
    rooms = Room.objects.prefetch_related("reservations__guests", "reservations__payments").all()
    room_cards = [
        {
            "room": room,
            "reservation": room_reservation_for_today(room.reservations.all(), business_day.date),
            "has_arrival": any(
                reservation.status == Reservation.Status.RESERVED
                and reservation.check_in == business_day.date
                for reservation in room.reservations.all()
            ),
        }
        for room in rooms
    ]
    for item in room_cards:
        reservation = item["reservation"]
        item["room_plan"] = (reservation.room_plans.select_related("room", "folio").filter(room=item["room"], status__in=[ReservationRoomPlan.Status.RESERVED, ReservationRoomPlan.Status.CHECKED_IN]).first() if reservation else None)
        item["folio"] = item["room_plan"].folio if item["room_plan"] else None
    counts = defaultdict(int)
    for item in room_cards:
        reservation = item["reservation"]
        occupied = reservation is not None and reservation.status == Reservation.Status.CHECKED_IN
        vacant = not occupied and not item["has_arrival"]
        item["occupied"] = occupied
        item["arrived"] = any(
            candidate.checked_in_on == business_day.date
            and candidate.status in (Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT)
            for candidate in item["room"].reservations.all()
        )
        item["departing"] = occupied and reservation.check_out <= business_day.date
        item["guest_count"] = reservation.guest_count if occupied else 0
        item["children_count"] = reservation.children_count if occupied else 0
        counts["all"] += 1
        counts["occupied"] += occupied
        counts["vacant"] += vacant
        counts["blocked"] += item["has_arrival"]
        counts["guests"] += item["guest_count"]
        counts["children"] += item["children_count"]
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
            item["check_in_cancel_error"] = check_in_cancellation_error(
                reservation, business_day.date,
            )
    return render(request, "hotel/rooms.html", {
        "room_cards": room_cards,
        "business_day": business_day,
        "room_counts": counts,
    })


@login_required
def cash_dashboard(request):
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
    payments = RoomPayment.objects.select_related("reservation__room", "created_by")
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
    currency_rows = [
        {"code": code, "label": label, **totals[code]}
        for code, label in CURRENCY_CHOICES
    ]
    return render(
        request,
        "hotel/cash_dashboard.html",
        {
            "date_form": form,
            "business_day": business_day,
            "selected_date": selected_date,
            "selected_user": selected_user,
            "users": form.fields["user"].queryset,
            "payments": payments,
            "audit_postings": audit_postings,
            "currency_rows": currency_rows,
            "method_totals": method_totals,
            "total_try": total_try,
        },
    )


@login_required
@xframe_options_sameorigin
def room_payment(request, pk=None, room_plan_id=None):
    modal = request.GET.get("modal") == "1"
    plan = None
    if room_plan_id is not None:
        plan = get_object_or_404(ReservationRoomPlan.objects.select_related("reservation", "room"), pk=room_plan_id)
        reservation = plan.reservation
        pk = reservation.pk
        if plan.status == ReservationRoomPlan.Status.CANCELLED:
            return render(request, "hotel/payment_result.html", {"reservation": reservation, "error": _("İptal edilmiş oda planına ödeme eklenemez.")}, status=409)
    else:
        reservation = get_object_or_404(Reservation.objects.select_related("room"), pk=pk)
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
    if request.method == "POST":
        currency = request.POST.get("currency", "")
        try:
            exchange_rate, exchange_rate_date = get_tcmb_rate(currency)
        except TCMBRateUnavailable as error:
            rate_error = str(error)

    form = RoomPaymentForm(
        request.POST if request.method == "POST" else None,
        initial={
            "currency": plan.currency if plan else reservation.currency,
            "exchange_rate": exchange_rate,
        },
    )
    if rate_error:
        form.add_error("currency", rate_error)
    if request.method == "POST" and form.is_valid():
        cleaned = form.cleaned_data
        total_currency = (
            cleaned["amount"] * (Decimal("100") - cleaned["discount_percent"]) / Decimal("100")
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_try = (total_currency * cleaned["exchange_rate"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        with transaction.atomic():
            business_day = lock_business_day()
            locked_reservation = get_object_or_404(
                Reservation.objects.select_for_update(), pk=pk
            )
            locked_plan = None
            if room_plan_id is not None:
                locked_plan = get_object_or_404(ReservationRoomPlan.objects.select_for_update(), pk=room_plan_id)
                if locked_plan.status == ReservationRoomPlan.Status.CANCELLED:
                    return render(request, "hotel/payment_result.html", {"reservation": locked_reservation, "error": _("İptal edilmiş oda planına ödeme eklenemez.")}, status=409)
            if locked_reservation.status == Reservation.Status.CANCELLED:
                if modal:
                    return render(request, "hotel/payment_result.html", {
                        "reservation": locked_reservation, "error": _("İptal edilmiş rezervasyona ödeme eklenemez."),
                    }, status=400)
                messages.error(request, _("İptal edilmiş rezervasyona ödeme eklenemez."))
                return redirect("reservation_detail", pk=pk)
            payment = RoomPayment.objects.create(
                reservation=locked_reservation,
                room_plan=locked_plan,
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
        messages.success(
            request,
            _("Ödeme kaydedildi: %(amount)s %(currency)s (%(total)s TL).") % {
                "amount": payment.total_currency, "currency": payment.get_currency_display(), "total": payment.total_try,
            },
        )
        if modal:
            target_url = reverse("room_plan_payment", args=[room_plan_id]) if room_plan_id is not None else reverse("room_payment", args=[reservation.pk])
            return redirect(f"{target_url}?modal=1&saved=1")
        return redirect("reservation_detail", pk=reservation.pk)
    return render(request, "hotel/room_payment.html", {
        "reservation": reservation, "form": form, "modal": modal,
        "balance": reservation_balance(reservation, room_plan=plan),
        "payments": (plan.payments if plan else reservation.payments).select_related("created_by")[:12],
        "room_plan": plan,
        "folio_record": RoomFolio.objects.filter(room_plan=plan).first() if plan else None,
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


@login_required
@require_POST
def room_housekeeping_status(request, room_id):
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

        rooms = Room.objects.filter(pk__in=selected_ids)
        if rooms.count() != len(selected_ids):
            messages.error(request, _("Seçilen odalardan biri bulunamadı; listeyi yenileyin."))
            return redirect("housekeeping")
        updated = rooms.update(
            housekeeping_status=status_actions[action],
            housekeeping_updated_at=timezone.now(),
        )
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
@require_GET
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
        dates = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]

    def month_range(year, month):
        first = date(year, month, 1)
        last = date(year, month, calendar.monthrange(year, month)[1])
        return {"first": first.isoformat(), "last": last.isoformat(), "date": first}

    return render(request, "hotel/reservation_plan.html", {
        "date_form": form,
        "dates": dates,
        "empty_columns": range(17),
        "selected_date": selected_date,
        "years": [month_range(year, selected_date.month) for year in range(max(1, selected_date.year - 3), min(9999, selected_date.year + 4) + 1)],
        "months": [month_range(selected_date.year, month) for month in range(1, 13)],
        "agencies": [name for name in Reservation.objects.exclude(agency="").values_list("agency", flat=True).distinct().order_by("agency") if name.strip()],
        "room_types": Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type"),
    })


@login_required
def reservation_list(request):
    reservations = Reservation.objects.select_related("room").prefetch_related("payments")
    return render(request, "hotel/reservation_list.html", {"reservations": reservations})


@login_required
@xframe_options_sameorigin
def reservation_create(request):
    business_day = current_business_day()
    walk_in = bool(request.GET.get("room"))
    modal = request.GET.get("modal") == "1"
    form_class = ReservationForm if walk_in else ReservationEntryForm
    form = form_class(
        request.POST if request.method == "POST" else None,
        business_date=business_day.date,
    )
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
    if request.method == "POST" and request.POST.get("action") == "quick_hold" and walk_in:
        # A Walk-in quick hold reserves the selected room without guest, price,
        # agency, identity, or exchange-rate requirements.
        room_id = request.POST.get("room")
        with transaction.atomic():
            business_day = lock_business_day()
            room = Room.objects.select_for_update().filter(pk=room_id).first() if room_id and room_id.isascii() and room_id.isdigit() else None
            if room is None:
                return render(request, "hotel/payment_result.html", {"error": _("Seçilen oda bulunamadı.")}, status=404)
            check_in = business_day.date
            check_out = check_in + timedelta(days=1)
            conflict = Reservation.objects.filter(
                room=room, check_in__lt=check_out, check_out__gt=check_in,
            ).exclude(status__in=[Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED]).exists()
            if conflict:
                return render(request, "hotel/payment_result.html", {"error": _("Bu oda seçilen tarihte zaten rezerve.")}, status=409)
            existing_ids = Reservation.objects.values_list("reservation_id", flat=True)
            numeric_ids = [int(value) for value in existing_ids if value.isascii() and value.isdigit()]
            reservation = Reservation.objects.create(
                reservation_id=str(max([999, *numeric_ids]) + 1),
                guest_first_name="", guest_last_name="", room=room,
                room_type=room.room_type, room_count=1, guest_count=1,
                price=Decimal("0"), currency="TRY",
                check_in=check_in, check_out=check_out,
                status=Reservation.Status.RESERVED,
                booking_status=Reservation.BookingStatus.OPTIONAL,
                source=Reservation.Source.WALK_IN,
            )
            ReservationRoomPlan.objects.create(
                reservation=reservation, room=room, room_type=room.room_type,
                room_order=1, guest_count=1, price=Decimal("0"),
                currency="TRY", status=ReservationRoomPlan.Status.RESERVED,
            )
        if modal:
            return render(request, "hotel/walk_in_saved.html", {"reservation": reservation})
        return redirect("reservation_detail", pk=reservation.pk)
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
            form = form_class(request.POST, business_date=business_day.date)
            if form.is_valid() and exchange_rate is None:
                form.add_error("currency", rate_error or _("Rezervasyon değişti; lütfen tekrar deneyin."))
            if form.is_valid():
                reservation = form.save(commit=False)
                if walk_in:
                    reservation.booking_status = Reservation.BookingStatus.GUARANTEED
                if reservation.booking_status == Reservation.BookingStatus.CANCELLED:
                    reservation.status = Reservation.Status.CANCELLED
                reservation.exchange_rate = exchange_rate
                reservation.exchange_rate_date = exchange_rate_date
                existing_ids = Reservation.objects.values_list("reservation_id", flat=True)
                numeric_ids = [int(value) for value in existing_ids if value.isascii() and value.isdigit()]
                reservation.reservation_id = str(max([999, *numeric_ids]) + 1)
                reservation.save()
                MasterFolio.objects.get_or_create(
                    reservation=reservation,
                    defaults={
                        "folio_number": generate_folio_number(),
                        "agency": reservation.agency,
                        "price": Decimal("0"),
                        "currency": reservation.currency,
                    },
                )
                room_total = max(1, reservation.room_count or 1)
                base_guests, extra_guests = divmod(reservation.guest_count or 1, room_total)
                base_children, extra_children = divmod(reservation.children_count or 0, room_total)
                for room_order in range(1, room_total + 1):
                    ReservationRoomPlan.objects.create(
                        reservation=reservation,
                        room=reservation.room if room_order == 1 else None,
                        room_type=reservation.room_type,
                        room_order=room_order,
                        guest_count=base_guests + (1 if room_order <= extra_guests else 0),
                        children_count=base_children + (1 if room_order <= extra_children else 0),
                        price=reservation.price,
                        currency=reservation.currency,
                        status=(ReservationRoomPlan.Status.CANCELLED if reservation.status == Reservation.Status.CANCELLED else ReservationRoomPlan.Status.RESERVED),
                    )
                messages.success(request, _("Rezervasyon oluşturuldu."))
                if modal:
                    return render(request, "hotel/walk_in_saved.html", {"reservation": reservation})
                return redirect("reservation_detail", pk=reservation.pk)
    return render(request, "hotel/walk_in.html" if walk_in else "hotel/reservation_form.html", {
        "form": form, "modal": modal,
        "guest_detail_labels": (
            _("Uyruk"), _("TC Kimlik No"), _("Kimlik No"), _("Kimlik Tip"), _("Ünvan"), _("Soyad"),
            _("Ad"), _("Doğum Tarihi"), _("Medeni Hal"), _("Cinsiyet"), _("İkamet"), _("Doğum Yeri"),
            _("Nüfus İl"), _("Nüfus İlçe"),
        ),
    })


@login_required
@xframe_options_sameorigin
@require_http_methods(["GET", "POST"])
def reservation_screen(request, pk):
    reservation = get_object_or_404(Reservation.objects.select_related("room"), pk=pk)
    business_date = current_business_day().date
    if request.method == "POST":
        with transaction.atomic():
            lock_business_day()
            reservation = get_object_or_404(Reservation.objects.select_for_update().select_related("room"), pk=pk)
            if reservation.room_id:
                Room.objects.select_for_update().get(pk=reservation.room_id)
            form = ReservationEntryForm(request.POST, instance=reservation, business_date=business_date)
            form.fields["check_in"].disabled = True
            form.fields["booking_status"].disabled = True
            status_form = ReservationStatusForm(request.POST)
            if form.is_valid() and status_form.is_valid():
                reservation = form.save(commit=False)
                reservation.check_in = form.initial.get("check_in", reservation.check_in)
                selected = status_form.cleaned_data["booking_status"]
                if selected == Reservation.BookingStatus.CANCELLED and reservation.payments.exists():
                    status_form.add_error("booking_status", _("Ödemesi bulunan rezervasyon iptal edilemez."))
                else:
                    reservation.booking_status = selected
                    if selected == Reservation.BookingStatus.CANCELLED:
                        reservation.status = Reservation.Status.CANCELLED
                    reservation.save()
                    messages.success(request, _("Rezervasyon bilgileri kaydedildi."))
                    return redirect("reservation_screen", pk=pk)
    else:
        initial_status = reservation.booking_status
        if reservation.status == Reservation.Status.CANCELLED:
            initial_status = Reservation.BookingStatus.CANCELLED
        status_form = ReservationStatusForm(initial={"booking_status": initial_status})
        if not initial_status:
            status_form.fields["booking_status"].choices = [("", "—"), *Reservation.BookingStatus.choices]
        form = ReservationEntryForm(instance=reservation, business_date=business_date)
    # Arrival DATE alone is locked. Both clock fields and all other top fields remain editable.
    form.fields["check_in"].disabled = True
    form.fields["booking_status"].disabled = True
    form.initial["check_in"] = reservation.check_in
    saved_guests = list(reservation.guests.all())
    customer_rows = []
    row_count = max(1, reservation.guest_count, len(saved_guests))
    for index in range(row_count):
        guest = saved_guests[index] if index < len(saved_guests) else None
        if index == 0 and guest is None:
            first_name, last_name = reservation.guest_first_name, reservation.guest_last_name
        elif guest is not None:
            first_name, last_name = guest.first_name, guest.last_name
        else:
            first_name, last_name = "", ""
        customer_rows.append({
            "room_order": 1,
            "room_number": reservation.room.number if reservation.room_id else "",
            "first_name": first_name,
            "last_name": last_name,
        })
    return render(request, "hotel/reservation_form.html", {
        "form": form, "reservation": reservation, "status_form": status_form,
        "customer_rows": customer_rows,
    })

@login_required
def reservation_detail(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related("guests", "payments__created_by"), pk=pk
    )
    return render(request, "hotel/reservation_detail.html", {
        "reservation": reservation,
        "room_plans": reservation.room_plans.select_related("room").all(),
        "available_rooms": Room.objects.order_by("number"),
        "currency_choices": CURRENCY_CHOICES,
        "has_prepayment": reservation.payments.filter(total_try__gt=0).exists(),
        "balance": reservation_balance(reservation),
        "missing_guests": max(0, reservation.guest_count - reservation.guests.count()),
    })


@login_required
def room_folio(request, pk=None, room_plan_id=None):
    plan = None
    if room_plan_id is not None:
        plan = get_object_or_404(ReservationRoomPlan.objects.select_related("reservation", "room"), pk=room_plan_id)
        pk = plan.reservation_id
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related(
            "guests", "payments__created_by", "audit_postings__audit",
            "folio_change_logs__changed_by",
        ), pk=pk,
    )
    room_folio_record = RoomFolio.objects.filter(room_plan=plan).first() if plan else None
    payments_qs = reservation.payments.all()
    postings_qs = reservation.audit_postings.all()
    if plan is not None:
        payments_qs = payments_qs.filter(room_plan=plan)
        postings_qs = postings_qs.filter(room_plan=plan)
    payments, postings = list(payments_qs), list(postings_qs)
    movements = [
        {"kind": "payment", "date": p.business_date, "timestamp": p.created_at, "payment": p}
        for p in payments
    ] + [
        {"kind": "posting", "date": p.audit.date, "timestamp": p.audit.completed_at, "posting": p}
        for p in postings
    ]
    movements.sort(key=lambda row: (row["date"], row["timestamp"]), reverse=True)
    business_date = current_business_day().date
    folio_form = None
    if plan is None and reservation.status in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
        folio_form = FolioSaveForm(reservation=reservation, business_date=business_date,
                                   initial={"check_out": reservation.check_out, "room": reservation.room_id})
    guest_queryset = reservation.guests.all()
    if plan is not None:
        guest_queryset = guest_queryset.filter(room_plan=plan)
    saved_guests = list(guest_queryset)
    guest_rows = list(saved_guests)
    if reservation.status == Reservation.Status.RESERVED and not saved_guests:
        guest_rows.append({"pk": None, "first_name": reservation.guest_first_name, "last_name": reservation.guest_last_name})
    guest_rows.extend({"pk": None, "first_name": "", "last_name": ""} for _ in range(max(0, (plan.guest_count if plan else reservation.guest_count) - len(guest_rows))))
    cancellation_error = check_in_cancellation_error(reservation, business_date)
    if plan is not None:
        if plan.status != ReservationRoomPlan.Status.CHECKED_IN:
            cancellation_error = _("Seçilen oda planı check-in durumunda değil.")
        elif reservation.checked_in_on is None or reservation.checked_in_on != business_date:
            cancellation_error = _("Check-in yalnızca giriş yapılan gün iptal edilebilir.")
        elif plan.payments.exists():
            cancellation_error = _("Ödemesi bulunan oda planının check-in işlemi iptal edilemez.")
        else:
            cancellation_error = ""
    return render(request, "hotel/room_folio.html", {
        "reservation": reservation, "room_plan": plan, "folio_record": room_folio_record,
        "folio_room": plan.room if plan else reservation.room,
        "folio_price": plan.price if plan else reservation.price,
        "folio_currency": plan.currency if plan else reservation.currency,
        "check_in_cancel_error": cancellation_error,
        "folio_form": folio_form, "folio_logs": reservation.folio_change_logs.all()[:30],
        "balance": reservation_balance(reservation, room_plan=plan),
        "has_prepayment": bool(payments), "guest_rows": guest_rows,
        "guest_record_count": len(saved_guests),
        "transfer_targets": Reservation.objects.filter(status=Reservation.Status.CHECKED_IN, room__isnull=False).exclude(pk=reservation.pk).select_related("room").order_by("room__number"),
        "transfer_rooms": Room.objects.order_by("number"),
        "guest_page": Paginator(saved_guests, 3).get_page(request.GET.get("guests")),
        "movement_page": Paginator(movements, 13).get_page(request.GET.get("movements")),
        "payment_total": sum((p.total_try for p in payments), Decimal("0")),
        "posting_total": sum((p.total_try for p in postings), Decimal("0")),
    })


@login_required
@require_POST
def transfer_folio_postings(request, room_plan_id):
    """Move selected night-audit postings to the room plan identified by its folio number."""
    source_plan = get_object_or_404(
        ReservationRoomPlan.objects.select_related("reservation", "room"),
        pk=room_plan_id,
    )
    raw_ids = request.POST.getlist("posting_ids")
    target_number = request.POST.get("target_folio_number", "").strip()
    if not raw_ids or len(raw_ids) > 50 or any(not value.isascii() or not value.isdigit() for value in raw_ids):
        messages.error(request, _("Transfer için posting seçimi geçersiz."))
        return redirect("room_plan_folio", room_plan_id=room_plan_id)
    if len(target_number) != 5 or not target_number.isdigit():
        messages.error(request, _("Hedef Folyo No 5 haneli olmalıdır."))
        return redirect("room_plan_folio", room_plan_id=room_plan_id)

    with transaction.atomic():
        lock_business_day()
        source_plan = get_object_or_404(
            ReservationRoomPlan.objects.select_for_update().select_related("reservation", "room"),
            pk=room_plan_id,
        )
        source_folio = RoomFolio.objects.select_for_update().filter(room_plan=source_plan).first()
        target_folio = RoomFolio.objects.select_for_update().select_related(
            "room_plan__reservation", "room_plan__room"
        ).filter(folio_number=target_number).first()
        if source_folio is None or target_folio is None:
            messages.error(request, _("Kaynak veya hedef folyo bulunamadı."))
            return redirect("room_plan_folio", room_plan_id=room_plan_id)
        target_plan = target_folio.room_plan
        if target_plan.pk == source_plan.pk:
            messages.error(request, _("Kaynak ve hedef folyo aynı olamaz."))
            return redirect("room_plan_folio", room_plan_id=room_plan_id)
        if target_plan.status not in (ReservationRoomPlan.Status.RESERVED, ReservationRoomPlan.Status.CHECKED_IN):
            messages.error(request, _("Posting yalnızca aktif bir oda folyosuna aktarılabilir."))
            return redirect("room_plan_folio", room_plan_id=room_plan_id)

        postings = list(NightAuditPosting.objects.select_for_update().select_related("audit").filter(
            pk__in=[int(value) for value in raw_ids],
            room_plan=source_plan,
            reservation=source_plan.reservation,
        ).order_by("pk"))
        if len(postings) != len(set(raw_ids)):
            messages.error(request, _("Seçilen postinglerden biri bu kaynak folyo içinde bulunamadı."))
            return redirect("room_plan_folio", room_plan_id=room_plan_id)
        if any(NightAuditPosting.objects.filter(audit=posting.audit, room_plan=target_plan).exclude(pk=posting.pk).exists() for posting in postings):
            messages.error(request, _("Hedef odada aynı gece denetimine ait posting zaten var. Çift kayıt oluşturulmadı."))
            return redirect("room_plan_folio", room_plan_id=room_plan_id)

        for posting in postings:
            old_room = posting.room_number
            old_reservation = posting.reservation_id
            posting.room_plan = target_plan
            posting.reservation = target_plan.reservation
            posting.room_number = target_plan.room.number if target_plan.room else ""
            posting.save(update_fields=["room_plan", "reservation", "room_number"])
            FolioChangeLog.objects.create(
                reservation=source_plan.reservation,
                changed_by=request.user,
                field_name="posting_transfer",
                old_value=f"Posting {posting.pk} · Folyo {source_folio.folio_number} · Oda {old_room}",
                new_value=f"Posting {posting.pk} · Folyo {target_folio.folio_number} · Oda {posting.room_number} · Rez {target_plan.reservation_id}",
            )
            if target_plan.reservation_id != old_reservation:
                FolioChangeLog.objects.create(
                    reservation=target_plan.reservation,
                    changed_by=request.user,
                    field_name="posting_transfer_in",
                    old_value=f"Posting {posting.pk} · Folyo {source_folio.folio_number}",
                    new_value=f"Posting {posting.pk} · Folyo {target_folio.folio_number}",
                )
    messages.success(request, _("%(count)s posting Folyo %(folio)s numaralı hedef folyoya aktarıldı.") % {
        "count": len(postings), "folio": target_number,
    })
    return redirect("room_plan_folio", room_plan_id=room_plan_id)


@login_required
def room_folio_print(request, pk=None, room_plan_id=None):
    plan = None
    if room_plan_id is not None:
        plan = get_object_or_404(ReservationRoomPlan.objects.select_related("reservation", "room"), pk=room_plan_id)
        pk = plan.reservation_id
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related("guests"), pk=pk,
    )
    room_folio_record = RoomFolio.objects.filter(room_plan=plan).first() if plan else None
    payments_qs = reservation.payments.select_related("created_by")
    postings_qs = reservation.audit_postings.select_related("audit__completed_by")
    if plan is not None:
        payments_qs = payments_qs.filter(room_plan=plan)
        postings_qs = postings_qs.filter(room_plan=plan)
    payments, postings = list(payments_qs), list(postings_qs)
    rows = [
        {"kind": "payment", "date": p.business_date, "time": p.created_at,
         "account": p.get_method_display(), "document": p.document_number,
         "description": p.description or p.get_method_display(),
         "debit": Decimal("0"), "credit": p.total_try, "currency": p.currency,
         "foreign_amount": p.total_currency, "user": p.created_by.get_username()}
        for p in payments
    ]
    rows.extend(
        {"kind": "posting", "date": p.audit.date, "time": p.audit.completed_at,
         "account": _("001 Konaklama Bedeli"), "document": "",
         "description": f"{p.room_number} · {p.guest_name}",
         "debit": p.total_try, "credit": Decimal("0"), "currency": p.currency,
         "foreign_amount": p.amount, "user": p.audit.completed_by.get_username()}
        for p in postings
    )
    rows.sort(key=lambda row: (row["date"], row["time"], row["kind"]))
    running_balance = debit_total = credit_total = Decimal("0")
    currency_totals = defaultdict(lambda: Decimal("0"))
    for row in rows:
        debit_total += row["debit"]
        credit_total += row["credit"]
        running_balance += row["debit"] - row["credit"]
        row["balance"] = running_balance
        currency_totals[row["currency"]] += row["foreign_amount"] if row["kind"] == "payment" else -row["foreign_amount"]
    return render(request, "hotel/room_folio_print.html", {
        "reservation": reservation, "room_plan": plan, "folio_record": room_folio_record, "guests": reservation.guests.all(),
        "movements": rows, "debit_total": debit_total, "credit_total": credit_total,
        "balance": running_balance,
        "currency_totals": [{"currency": c, "amount": a} for c, a in sorted(currency_totals.items())],
    })


@login_required
@require_POST
def save_folio(request, pk):
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update().select_related("room"), pk=pk)
        if reservation.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
            messages.error(request, _("Yalnızca aktif rezervasyonların folyo bilgileri düzenlenebilir."))
            return redirect("room_folio", pk=pk)
        form = FolioSaveForm(request.POST, reservation=reservation, business_date=day.date)
        if not form.is_valid():
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, error)
            return redirect("room_folio", pk=pk)
        checkout, target = form.cleaned_data["check_out"], form.cleaned_data["room"]
        source = reservation.room
        if target:
            Room.objects.select_for_update().get(pk=target.pk)
            conflict = Reservation.objects.select_for_update().filter(
                room=target, check_in__lt=checkout, check_out__gt=reservation.check_in,
            ).exclude(pk=reservation.pk).exclude(
                status__in=[Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED]
            ).exists()
            if conflict:
                messages.error(request, _("Seçilen oda bu tarihler için artık müsait değil."))
                return redirect("room_folio", pk=pk)
        changes = []
        if reservation.check_out != checkout:
            changes.append(("check_out", reservation.check_out.isoformat(), checkout.isoformat()))
            reservation.check_out = checkout
        if reservation.room_id != (target.pk if target else None):
            changes.append(("room", source.number if source else "", target.number if target else ""))
            reservation.room = target
        if changes:
            reservation.save(update_fields=["check_out", "room"])
            if source and source.pk != reservation.room_id and reservation.status == Reservation.Status.CHECKED_IN:
                source = Room.objects.select_for_update().get(pk=source.pk)
                source.housekeeping_status = Room.HousekeepingStatus.DIRTY
                source.housekeeping_updated_at = timezone.now()
                source.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            for field_name, old_value, new_value in changes:
                FolioChangeLog.objects.create(reservation=reservation, changed_by=request.user,
                                              field_name=field_name, old_value=old_value, new_value=new_value)
            messages.success(request, _("Folyo değişiklikleri kaydedildi."))
        else:
            messages.info(request, _("Kaydedilecek bir değişiklik bulunamadı."))
    return redirect("room_folio", pk=pk)


def night_audit_context(day, *, stage="check", signature=None):
    snapshot = audit_snapshot(day)
    review_rows = []
    for posting in snapshot["postings"]:
        reservation = posting["reservation"]
        review_rows.append({
            **posting,
            "balance_after": (
                posting["balance"] + posting["total"] if posting["balance"] is not None else None
            ),
            "rate_date": reservation.exchange_rate_date,
            "room_label": posting["room"].number,
            "folio_record": RoomFolio.objects.filter(room_plan=posting["room_plan"]).first() if posting["room_plan"] else None,
            "price_field": f"price_{posting['room_plan'].pk if posting['room_plan'] else reservation.pk}",
        })
    missing_rows = []
    for item, reason in snapshot["missing"]:
        reservation = item.reservation if isinstance(item, ReservationRoomPlan) else item
        missing_rows.append({
            "reservation": reservation,
            "room": item.room if isinstance(item, ReservationRoomPlan) else item.room,
            "room_plan": item if isinstance(item, ReservationRoomPlan) else None,
            "reason": _(reason),
        })
    departure_rows = []
    for item in snapshot["departures"]:
        plan = item if isinstance(item, ReservationRoomPlan) else None
        reservation = plan.reservation if plan else item
        departure_rows.append({
            "reservation": reservation,
            "room": plan.room if plan else reservation.room,
            "room_plan": plan,
            "form": AuditReservationForm(
                reservation=reservation,
                initial={"check_out": reservation.check_out + timedelta(days=1)},
                prefix=f"stay-{reservation.pk}",
            ),
        })
    problem_rows = []
    for item, problem in snapshot["problems"]:
        plan = item if isinstance(item, ReservationRoomPlan) else None
        reservation = plan.reservation if plan else item
        form = None
        if problem == "Başlangıç bakiyesi girilmemiş." and plan is None:
            form = OpeningBalanceForm(prefix=f"balance-{reservation.pk}")
        elif problem == "Gecelik oda fiyatı girilmemiş.":
            initial_price = plan.price if plan else next(
                (rate.amount for rate in reservation.nightly_rates.all() if rate.service_date == day.date),
                reservation.price,
            )
            form = NightAuditPriceForm(
                initial={"price": initial_price},
                prefix=f"price-{plan.pk if plan else reservation.pk}",
            )
        problem_rows.append({
            "reservation": reservation, "room": plan.room if plan else reservation.room,
            "room_plan": plan, "problem": problem, "problem_label": _(problem), "form": form,
        })
    return {
        "day": day,
        "snapshot": snapshot,
        "stage": stage,
        "review_rows": review_rows,
        "signature": signature,
        "missing_rows": missing_rows,
        "departure_rows": departure_rows,
        "problem_rows": problem_rows,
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

                if action == "set_audit_price":
                    plan_id = request.POST.get("room_plan")
                    if plan_id:
                        plan = get_object_or_404(
                            ReservationRoomPlan.objects.select_for_update().select_related("reservation"),
                            pk=plan_id,
                        )
                        reservation = plan.reservation
                        prefix = f"price-{plan.pk}"
                        has_problem = any(
                            candidate.pk == plan.pk and problem == "Gecelik oda fiyatı girilmemiş."
                            for candidate, problem in audit_snapshot(day)["problems"]
                        )
                    else:
                        plan = None
                        reservation = get_object_or_404(
                            Reservation.objects.select_for_update(), pk=request.POST.get("reservation")
                        )
                        prefix = f"price-{reservation.pk}"
                        has_problem = reservation_has_audit_problem(
                            day, reservation, "Gecelik oda fiyatı girilmemiş."
                        )
                    form = NightAuditPriceForm(request.POST, prefix=prefix)
                    if not form.is_valid() or not has_problem:
                        messages.error(request, _("Geçerli oda fiyatını girin."))
                    elif plan:
                        plan.price = form.cleaned_data["price"]
                        plan.save(update_fields=["price"])
                        messages.success(request, _("Oda planının gecelik fiyatı kaydedildi."))
                    else:
                        reservation.price = form.cleaned_data["price"]
                        reservation.save(update_fields=["price"])
                        messages.success(request, _("Gecelik oda fiyatı kaydedildi."))
                    return redirect("night_audit")

                if action == "extend_stay":
                    reservation = get_object_or_404(
                        Reservation.objects.select_for_update(), pk=request.POST.get("reservation")
                    )
                    form = AuditReservationForm(
                        request.POST, reservation=reservation, prefix=f"stay-{reservation.pk}"
                    )
                    if not form.is_valid() or                     reservation.status not in (
                        Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT
                    ):
                        messages.error(request, _("Geçerli bir yeni çıkış tarihi girin."))
                    else:
                        reservation.check_out = form.cleaned_data["check_out"]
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
                    snapshot = audit_snapshot(day)
                    if snapshot["missing"]:
                        messages.error(request, _("Check-in yapılmamış rezervasyonlar çözülmeden gün sonu başlayamaz."))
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
                            night_audit_context(day, stage="review", signature=token),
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
                        row_key = row["room_plan"].pk if row["room_plan"] else row["reservation"].pk
                        raw_price = request.POST.get(f"price_{row_key}", "")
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
                        if (price * row["rate"]).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        ) >= Decimal("1000000000000"):
                            messages.error(request, _("Hesaplanan TL tutarı izin verilen üst sınırı aşıyor."))
                            return redirect("night_audit")
                        prices[row_key] = price

                    audit = NightAudit.objects.create(date=day.date, completed_by=request.user)
                    for row in snapshot["postings"]:
                        reservation = row["reservation"]
                        plan = row["room_plan"]
                        row_key = plan.pk if plan else reservation.pk
                        price = prices[row_key]
                        total = (price * row["rate"]).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        )
                        if total <= 0:
                            raise ValueError(_("Gün sonu TL tutarı sıfır olamaz."))
                        if plan is None:
                            reservation.price = price
                            reservation.save(update_fields=["price"])
                            ReservationNightlyRate.objects.filter(
                                reservation=reservation, service_date=day.date,
                            ).update(amount=price)
                        else:
                            plan.price = price
                            plan.save(update_fields=["price"])
                        NightAuditPosting.objects.create(
                            audit=audit,
                            reservation=reservation,
                            room_plan=plan,
                            room_number=row["room"].number,
                            guest_name=reservation.guest_name,
                            currency=row["currency"],
                            amount=price,
                            exchange_rate=row["rate"],
                            exchange_rate_date=reservation.exchange_rate_date,
                            total_try=total,
                        )
                    Room.objects.filter(reservations__status=Reservation.Status.CHECKED_IN).update(
                        housekeeping_status=Room.HousekeepingStatus.DIRTY,
                        housekeeping_updated_at=timezone.now(),
                    )
                    day.date += timedelta(days=1)
                    day.save(update_fields=["date"])
                    messages.success(request, _("%(date)s gün sonu tamamlandı.") % {"date": audit.date.strftime("%d.%m.%Y")})
                    return redirect("night_audit")
                messages.error(request, _("Geçersiz gün sonu işlemi."))
        except ValueError as error:
            messages.error(request, str(error))
            return redirect("night_audit")

    with transaction.atomic():
        day = lock_business_day()
    return render(request, "hotel/night_audit.html", night_audit_context(day))


@login_required
def check_in(request, pk):
    reservation = get_object_or_404(Reservation.objects.select_related("room"), pk=pk)
    if reservation.room_id is None:
        messages.error(request, _("Check-in öncesinde bu ön rezervasyona müsait bir oda atayın."))
        return redirect("reservation_detail", pk=pk)
    if reservation.status in (Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED):
        messages.error(request, _("Check-out yapılmış veya iptal edilmiş bir rezervasyona misafir eklenemez."))
        return redirect("reservation_detail", pk=pk)
    if reservation.guest_count > MAX_GUESTS_PER_CHECK_IN:
        messages.error(request, _("Bir check-in işleminde en fazla 50 misafir alanı açılabilir."))
        return redirect("reservation_detail", pk=pk)
    allow_empty = reservation.status == Reservation.Status.RESERVED
    formset = guest_formset(
        reservation, request.POST if request.method == "POST" else None, allow_empty=allow_empty,
    )
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            day = lock_business_day()
            Room.objects.select_for_update().get(pk=reservation.room_id)
            locked_reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            if locked_reservation.room_id != reservation.room_id:
                messages.error(request, _("Rezervasyonun odası değişti; lütfen yeniden deneyin."))
                return redirect("reservation_detail", pk=pk)
            reservation = locked_reservation
            room_plan = ReservationRoomPlan.objects.select_for_update().filter(
                reservation=reservation, room_id=reservation.room_id,
            ).first()
            if room_plan is None:
                messages.error(request, _("Bu rezervasyon için oda planı bulunamadı."))
                return redirect("reservation_detail", pk=pk)
            if reservation.status in (Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED):
                messages.error(request, _("Check-out yapılmış veya iptal edilmiş bir rezervasyona misafir eklenemez."))
                return redirect("reservation_detail", pk=pk)
            if allow_empty and reservation.status != Reservation.Status.RESERVED:
                messages.error(request, _("Rezervasyon değişti; lütfen yeniden deneyin."))
                return redirect("reservation_detail", pk=pk)
            if reservation.status == Reservation.Status.RESERVED and Reservation.objects.filter(
                room=reservation.room, status=Reservation.Status.CHECKED_IN
            ).exclude(pk=reservation.pk).exists():
                messages.error(request, _("Bu odada halen konaklayan bir rezervasyon var."))
                return redirect("reservation_detail", pk=pk)
            saved_guests = 0
            for form in formset:
                if form.cleaned_data:
                    guest = form.save(commit=False)
                    guest.reservation = reservation
                    guest.room_plan = room_plan
                    guest.save()
                    saved_guests += 1
            if reservation.status == Reservation.Status.RESERVED:
                room_plan.status = ReservationRoomPlan.Status.CHECKED_IN
                room_plan.checkin_cancelled = False
                room_plan.save(update_fields=["status", "checkin_cancelled"])
                reservation.status = Reservation.Status.CHECKED_IN
                reservation.checked_in_on = day.date
                reservation.save(update_fields=["status", "checked_in_on"])
                if not saved_guests:
                    messages.success(request, _("Check-in tamamlandı. Misafir bilgilerini daha sonra ekleyin."))
                else:
                    messages.success(request, _("Misafir kaydedildi ve check-in tamamlandı."))
            else:
                messages.success(request, _("Misafir eklendi."))
        return redirect("reservation_detail", pk=pk)
    return render(request, "hotel/check_in.html", {"reservation": reservation, "formset": formset})


@login_required
def group_check_in(request):
    selected_ids = (
        request.POST.getlist("reservation") if request.method == "POST"
        else request.GET.getlist("reservation")
    )
    if not selected_ids and request.method == "GET":
        reservations = Reservation.objects.filter(
            status=Reservation.Status.RESERVED, room__isnull=False,
        ).select_related("room").order_by("check_in", "room__number", "pk")
        return render(request, "hotel/group_check_in_select.html", {"reservations": reservations})

    if (
        not selected_ids or len(selected_ids) > MAX_GUESTS_PER_CHECK_IN
        or len(set(selected_ids)) != len(selected_ids)
        or any(not value.isascii() or not value.isdigit() or len(value) > 18 for value in selected_ids)
    ):
        messages.error(request, _("Check-in için geçerli rezervasyonlar seçin."))
        return redirect("group_check_in")

    reservations = list(
        Reservation.objects.filter(pk__in=selected_ids)
        .select_related("room").order_by("room_id", "pk")
    )
    if len(reservations) != len(selected_ids) or any(
        reservation.status != Reservation.Status.RESERVED for reservation in reservations
    ) or any(reservation.room_id is None for reservation in reservations):
        messages.error(request, _("Seçilen rezervasyonlardan biri artık check-in için uygun değil."))
        return redirect("group_check_in")
    if len({reservation.room_id for reservation in reservations}) != len(reservations):
        messages.error(request, _("Aynı odadan yalnızca bir rezervasyon seçebilirsiniz."))
        return redirect("group_check_in")
    if sum(max(1, reservation.guest_count) for reservation in reservations) > MAX_GUESTS_PER_CHECK_IN:
        messages.error(request, _("Bir grup işleminde en fazla 50 misafir alanı açılabilir."))
        return redirect("group_check_in")

    groups = [
        {
            "reservation": reservation,
            "formset": guest_formset(
                reservation, request.POST if request.method == "POST" else None,
                prefix=f"reservation-{reservation.pk}",
            ),
        }
        for reservation in reservations
    ]
    if request.method == "POST":
        form_counts = sum(group["formset"].total_form_count() for group in groups)
        valid = [group["formset"].is_valid() for group in groups]
        if form_counts > MAX_GUESTS_PER_CHECK_IN:
            messages.error(request, _("Bir grup işleminde en fazla 50 misafir alanı açılabilir."))
        elif all(valid):
            room_ids = [reservation.room_id for reservation in reservations]
            with transaction.atomic():
                day = lock_business_day()
                list(Room.objects.select_for_update().filter(pk__in=room_ids).order_by("pk"))
                locked = {
                    reservation.pk: reservation
                    for reservation in Reservation.objects.select_for_update()
                    .filter(pk__in=selected_ids).order_by("pk")
                }
                if len(locked) != len(reservations) or any(
                    locked[reservation.pk].status != Reservation.Status.RESERVED
                    or locked[reservation.pk].room_id != reservation.room_id
                    for reservation in reservations
                ):
                    messages.error(request, _("Bir rezervasyon değişti; lütfen yeniden seçim yapın."))
                    return redirect("group_check_in")
                if Reservation.objects.filter(
                    room_id__in=room_ids, status=Reservation.Status.CHECKED_IN
                ).exists():
                    messages.error(request, _("Seçilen odalardan en az birinde halen konaklayan misafir var."))
                    return redirect("group_check_in")
                for group in groups:
                    reservation = locked[group["reservation"].pk]
                    room_plan = ReservationRoomPlan.objects.select_for_update().filter(
                        reservation=reservation, room_id=reservation.room_id,
                    ).first()
                    if room_plan is None:
                        messages.error(request, _("Seçilen rezervasyonlardan biri için oda planı bulunamadı."))
                        return redirect("group_check_in")
                    for form in group["formset"]:
                        if form.cleaned_data:
                            guest = form.save(commit=False)
                            guest.reservation = reservation
                            guest.room_plan = room_plan
                            guest.save()
                    room_plan.status = ReservationRoomPlan.Status.CHECKED_IN
                    room_plan.checkin_cancelled = False
                    room_plan.save(update_fields=["status", "checkin_cancelled"])
                    reservation.status = Reservation.Status.CHECKED_IN
                    reservation.checked_in_on = day.date
                    reservation.save(update_fields=["status", "checked_in_on"])
            messages.success(request, _("Seçilen odaların check-in işlemleri tamamlandı."))
            return redirect("rooms")
    return render(request, "hotel/group_check_in.html", {"groups": groups})


@login_required
@require_POST
def cancel_room_check_in(request, pk):
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        cancellation_error = check_in_cancellation_error(reservation, day.date)
        if cancellation_error:
            messages.error(request, cancellation_error)
        elif reservation.room_id is None:
            messages.error(request, _("Rezervasyona atanmış oda bulunamadı."))
        else:
            Room.objects.select_for_update().get(pk=reservation.room_id)
            room_plan = ReservationRoomPlan.objects.select_for_update().filter(
                reservation=reservation, room_id=reservation.room_id,
            ).first()
            if room_plan is not None:
                room_plan.guests.all().delete()
                room_plan.status = ReservationRoomPlan.Status.RESERVED
                room_plan.save(update_fields=["status"])
            reservation.status = Reservation.Status.RESERVED
            reservation.checked_in_on = None
            reservation.checked_out_at = None
            reservation.save(update_fields=["status", "checked_in_on", "checked_out_at"])
            messages.success(request, _("Oda check-in işlemi iptal edildi; oda rezervasyon durumuna döndü."))
    if request.POST.get("return_to") == "rooms":
        return redirect("rooms")
    return redirect("room_folio", pk=pk)


@login_required
@require_POST
def cancel_room_plan_check_in(request, pk, room_plan_id):
    """Cancel check-in for exactly one room plan within a reservation."""
    with transaction.atomic():
        day = lock_business_day()
        reservation = get_object_or_404(
            Reservation.objects.select_for_update(), pk=pk,
        )
        room_plan = get_object_or_404(
            ReservationRoomPlan.objects.select_for_update(),
            pk=room_plan_id, reservation_id=reservation.pk,
        )

        if room_plan.status != ReservationRoomPlan.Status.CHECKED_IN:
            messages.error(request, _("Seçilen oda planı check-in durumunda değil."))
        elif reservation.checked_in_on is None or reservation.checked_in_on != day.date:
            messages.error(request, _("Check-in yalnızca giriş yapılan gün iptal edilebilir."))
        elif room_plan.payments.exists():
            messages.error(request, _("Ödemesi bulunan oda planının check-in işlemi iptal edilemez."))
        else:
            room_plan.guests.all().delete()
            room_plan.status = ReservationRoomPlan.Status.RESERVED
            room_plan.checkin_cancelled = True
            room_plan.save(update_fields=["status", "checkin_cancelled"])

            # Keep the reservation-level status checked-in while any sibling
            # room plan remains checked-in. Never touch sibling plans or MASTER.
            has_checked_in_sibling = reservation.room_plans.exclude(
                pk=room_plan.pk,
            ).filter(status=ReservationRoomPlan.Status.CHECKED_IN).exists()
            if not has_checked_in_sibling:
                reservation.status = Reservation.Status.RESERVED
                reservation.checked_in_on = None
                reservation.checked_out_at = None
                reservation.save(update_fields=[
                    "status", "checked_in_on", "checked_out_at",
                ])

            messages.success(
                request,
                _("Seçilen odanın check-in işlemi iptal edildi; diğer odalar korunuyor."),
            )

    if request.POST.get("return_to") == "rooms":
        return redirect("rooms")
    return redirect("room_plan_folio", room_plan_id=room_plan_id)


@login_required
@require_POST
def transfer_single_guest(request, pk):
    """Move one saved guest record between two checked-in room reservations."""
    guest_id = request.POST.get("guest_id", "")
    target_id = request.POST.get("target_reservation_id", "")
    if (
        not guest_id.isascii() or not guest_id.isdigit() or len(guest_id) > 18
        or not target_id.isascii() or not target_id.isdigit() or len(target_id) > 18
    ):
        messages.error(request, _("Misafir ve hedef rezervasyon seçimi geçersiz."))
        return redirect("room_folio", pk=pk)

    with transaction.atomic():
        lock_business_day()
        reservations = list(
            Reservation.objects.select_for_update().filter(
                pk__in=sorted((pk, int(target_id)))
            ).order_by("pk")
        )
        by_id = {reservation.pk: reservation for reservation in reservations}
        source = by_id.get(pk)
        target = by_id.get(int(target_id))
        if source is None:
            return redirect("rooms")
        if target is None:
            messages.error(request, _("Hedef rezervasyon bulunamadı."))
        elif (
            source.status != Reservation.Status.CHECKED_IN
            or target.status != Reservation.Status.CHECKED_IN
            or source.room_id is None or target.room_id is None
        ):
            messages.error(request, _("Misafir transferi yalnızca odası atanmış check-in rezervasyonları arasında yapılabilir."))
        elif source.pk == target.pk or source.room_id == target.room_id:
            messages.error(request, _("Kaynak ve hedef rezervasyon farklı odalarda olmalıdır."))
        else:
            guest = Guest.objects.select_for_update().filter(
                pk=int(guest_id), reservation=source,
            ).first()
            source_guest_count = source.guests.count()
            if guest is None:
                messages.error(request, _("Seçilen misafir kaynak rezervasyonda bulunamadı."))
            elif source_guest_count <= 1 or source.guest_count <= 1:
                messages.error(request, _("Transfer sonrası kaynak odada en az bir misafir kalmalıdır."))
            elif target.guest_count >= MAX_GUESTS_PER_CHECK_IN:
                messages.error(request, _("Hedef rezervasyonun kişi kapasitesi dolu."))
            else:
                guest.reservation = target
                guest.save(update_fields=["reservation"])
                source.guest_count = max(1, source.guest_count - 1)
                target.guest_count += 1
                source.save(update_fields=["guest_count"])
                target.save(update_fields=["guest_count"])
                messages.success(
                    request,
                    _("%(name)s misafiri %(source)s odasından %(target)s odasına transfer edildi.") % {
                        "name": str(guest), "source": source.room.number, "target": target.room.number,
                    },
                )
    return redirect("room_folio", pk=pk)



@login_required
def check_out(request, pk):
    if request.method != "POST":
        return redirect("reservation_detail", pk=pk)
    with transaction.atomic():
        lock_business_day()
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if reservation.room_id is None:
            messages.error(request, _("Check-out öncesinde bu rezervasyona oda atayın."))
        elif reservation.status != Reservation.Status.CHECKED_IN:
            messages.error(request, _("Check-out öncesinde check-in yapılmış olmalıdır."))
        else:
            reservation.status = Reservation.Status.CHECKED_OUT
            reservation.checked_out_at = timezone.now()
            reservation.save(update_fields=["status", "checked_out_at"])
            room = Room.objects.select_for_update().get(pk=reservation.room_id)
            room.housekeeping_status = Room.HousekeepingStatus.DIRTY
            room.housekeeping_updated_at = timezone.now()
            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            messages.success(request, _("Check-out tamamlandı."))
    return redirect("reservation_detail", pk=pk)



@login_required
@require_POST
def room_transfer(request, pk):
    """Transfer the selected room plan/folio to another room and keep its identity."""
    target_id = request.POST.get("target_room_id", "")
    plan_id = request.POST.get("room_plan_id", "")
    folio_number = request.POST.get("folio_number", "")
    if not target_id.isascii() or not target_id.isdigit() or len(target_id) > 18:
        return JsonResponse({"success": False, "error": _("Hedef oda seçimi geçersiz.")}, status=400)
    if plan_id and (not plan_id.isascii() or not plan_id.isdigit() or len(plan_id) > 18):
        return JsonResponse({"success": False, "error": _("Oda planı seçimi geçersiz.")}, status=400)

    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        target = Room.objects.select_for_update().filter(pk=int(target_id)).first()
        if target is None:
            return JsonResponse({"success": False, "error": _("Hedef oda bulunamadı.")}, status=404)

        if plan_id:
            plan = get_object_or_404(
                ReservationRoomPlan.objects.select_for_update().select_related("room", "reservation"),
                pk=int(plan_id), reservation=reservation,
            )
            folio = RoomFolio.objects.select_for_update().filter(room_plan=plan).first()
            if folio is None or folio.folio_number != folio_number:
                return JsonResponse({"success": False, "error": _("Seçilen folyo numarası bu oda planına ait değil.")}, status=409)
            if plan.status not in (ReservationRoomPlan.Status.RESERVED, ReservationRoomPlan.Status.CHECKED_IN):
                return JsonResponse({"success": False, "error": _("Yalnızca aktif oda planları transfer edilebilir.")}, status=400)
            source = Room.objects.select_for_update().filter(pk=plan.room_id).first()
            if source is None:
                return JsonResponse({"success": False, "error": _("Kaynak oda bulunamadı.")}, status=400)
            if target.pk == source.pk:
                return JsonResponse({"success": False, "error": _("Kaynak ve hedef oda aynı.")}, status=400)
            conflict = ReservationRoomPlan.objects.select_for_update().filter(
                room=target,
                reservation__check_in__lt=reservation.check_out,
                reservation__check_out__gt=reservation.check_in,
            ).exclude(pk=plan.pk).exclude(
                status__in=[ReservationRoomPlan.Status.CANCELLED, ReservationRoomPlan.Status.CHECKED_OUT]
            ).exists()
            if conflict:
                return JsonResponse({"success": False, "error": _("Hedef oda, rezervasyon tarihleri için dolu.")}, status=409)

            old_room = source.number
            new_room = target.number
            plan.room = target
            plan.save(update_fields=["room"])
            FolioChangeLog.objects.create(
                reservation=reservation, changed_by=request.user,
                field_name="room_transfer",
                old_value=f"{old_room} | Folyo {folio.folio_number} | ID {folio.pk}",
                new_value=f"{new_room} | Folyo {folio.folio_number} | ID {folio.pk}",
            )
            if plan.status == ReservationRoomPlan.Status.CHECKED_IN:
                source.housekeeping_status = Room.HousekeepingStatus.DIRTY
                source.housekeeping_updated_at = timezone.now()
                source.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            return JsonResponse({
                "success": True, "source_room": old_room, "target_room": new_room,
                "room_plan_id": plan.pk, "folio_number": folio.folio_number, "folio_id": folio.pk,
                "message": _("Oda transfer edildi. Folyo numarası ve ID değişmeden korundu."),
            })

        if reservation.room_id is None or reservation.status not in (
            Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN
        ):
            return JsonResponse({"success": False, "error": _("Yalnızca aktif rezervasyonlar başka odaya taşınabilir.")}, status=400)
        source = Room.objects.select_for_update().get(pk=reservation.room_id)
        if target.pk == source.pk:
            return JsonResponse({"success": False, "error": _("Kaynak ve hedef oda aynı.")}, status=400)
        if not room_available_for_stay(target, reservation.check_in, reservation.check_out, ignore_reservation_id=reservation.pk):
            return JsonResponse({"success": False, "error": _("Hedef oda, rezervasyonun tüm konaklama tarihleri için müsait değil.")}, status=409)
        old_room, new_room = source.number, target.number
        reservation.room = target
        reservation.save(update_fields=["room"])
        FolioChangeLog.objects.create(
            reservation=reservation, changed_by=request.user,
            field_name="room_transfer", old_value=old_room, new_value=new_room,
        )
        if reservation.status == Reservation.Status.CHECKED_IN:
            source.housekeeping_status = Room.HousekeepingStatus.DIRTY
            source.housekeeping_updated_at = timezone.now()
            source.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
    return JsonResponse({"success": True, "source_room": old_room, "target_room": new_room, "message": _("Oda transferi tamamlandı.")})



@login_required
def master_folio(request, pk):
    reservation = get_object_or_404(Reservation, pk=pk)
    folio, _ = MasterFolio.objects.get_or_create(
        reservation=reservation,
        defaults={
            "folio_number": f"{reservation.reservation_id}-02",
            "agency": reservation.agency,
            "price": Decimal("0"),
            "currency": reservation.currency,
        },
    )
    if request.method == "POST":
        with transaction.atomic():
            folio = MasterFolio.objects.select_for_update().get(pk=folio.pk)
            action = request.POST.get("action", "")
            if action in ("close", "invoice"):
                if folio.movements.exists():
                    messages.error(request, _("Hareket bulunan MASTER folyo kapatılamaz veya faturalanamaz."))
                elif folio.status != MasterFolio.Status.OPEN:
                    messages.error(request, _("MASTER folyo zaten kapalı."))
                else:
                    folio.status = MasterFolio.Status.INVOICED if action == "invoice" else MasterFolio.Status.CLOSED
                    folio.closed_at = timezone.now()
                    if action == "invoice":
                        folio.invoiced_at = timezone.now()
                    folio.save(update_fields=["status", "closed_at", "invoiced_at"])
                    messages.success(request, _("Boş MASTER folyo işlemi tamamlandı."))
            elif action == "add_movement":
                if folio.status != MasterFolio.Status.OPEN:
                    messages.error(request, _("Kapalı MASTER folyoya hareket eklenemez."))
                else:
                    try:
                        amount = Decimal(request.POST.get("amount", ""))
                        rate = Decimal(request.POST.get("exchange_rate", "1"))
                        currency = request.POST.get("currency", folio.currency)
                        kind = request.POST.get("kind", "")
                        business_date = date.fromisoformat(request.POST.get("business_date", ""))
                    except (InvalidOperation, TypeError, ValueError):
                        messages.error(request, _("Hareket bilgileri geçersiz."))
                    else:
                        if amount <= 0 or rate <= 0 or currency not in dict(CURRENCY_CHOICES) or kind not in MasterFolioMovement.Kind.values:
                            messages.error(request, _("Hareket tutarı, kur, döviz veya işlem türü geçersiz."))
                        else:
                            total_try = (amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                            MasterFolioMovement.objects.create(
                                folio=folio, business_date=business_date, kind=kind,
                                description=request.POST.get("description", "")[:500],
                                currency=currency, amount=amount, exchange_rate=rate,
                                total_try=total_try, reference=request.POST.get("reference", "")[:100],
                                created_by=request.user,
                            )
                            messages.success(request, _("MASTER hareketi kaydedildi."))
            else:
                messages.error(request, _("Geçersiz MASTER folyo işlemi."))
        return redirect("master_folio", pk=reservation.pk)
    movements = folio.movements.select_related("created_by").all()
    return render(request, "hotel/master_folio.html", {
        "reservation": reservation, "folio": folio, "movements": movements,
        "movement_total": sum((m.total_try for m in movements), Decimal("0")),
        "currency_choices": CURRENCY_CHOICES,
        "movement_kinds": MasterFolioMovement.Kind.choices,
        "business_date": current_business_day().date,
    })


@login_required
@require_POST
def room_plan_update(request, room_plan_id):
    """Update only one room allocation; cancelled plans are immutable server-side."""
    with transaction.atomic():
        plan = get_object_or_404(
            ReservationRoomPlan.objects.select_for_update().select_related("reservation"),
            pk=room_plan_id,
        )
        if plan.status == ReservationRoomPlan.Status.CANCELLED:
            return JsonResponse({"error": _("İptal edilmiş oda planı değiştirilemez.")}, status=409)
        if plan.status != ReservationRoomPlan.Status.RESERVED:
            return JsonResponse({"error": _("Yalnızca rezervasyon durumundaki oda planı düzenlenebilir.")}, status=409)

        allowed = {"room_type", "guest_count", "children_count", "price", "currency", "room"}
        submitted = set(request.POST.keys()) - {"csrfmiddlewaretoken"}
        if not submitted or not submitted.issubset(allowed):
            return JsonResponse({"error": _("Geçersiz oda planı alanı.")}, status=400)

        if "room_type" in request.POST:
            plan.room_type = request.POST["room_type"].strip()
        if "guest_count" in request.POST:
            try:
                plan.guest_count = int(request.POST["guest_count"])
            except (TypeError, ValueError):
                return JsonResponse({"error": _("Kişi sayısı geçersiz.")}, status=400)
            if plan.guest_count < 1:
                return JsonResponse({"error": _("Kişi sayısı en az 1 olmalıdır.")}, status=400)
        if "children_count" in request.POST:
            try:
                plan.children_count = int(request.POST["children_count"])
            except (TypeError, ValueError):
                return JsonResponse({"error": _("Çocuk sayısı geçersiz.")}, status=400)
            if plan.children_count < 0:
                return JsonResponse({"error": _("Çocuk sayısı negatif olamaz.")}, status=400)
        if "price" in request.POST:
            try:
                plan.price = Decimal(request.POST["price"])
            except (InvalidOperation, TypeError, ValueError):
                return JsonResponse({"error": _("Fiyat geçersiz.")}, status=400)
            if plan.price < 0:
                return JsonResponse({"error": _("Fiyat negatif olamaz.")}, status=400)
        if "currency" in request.POST:
            currency = request.POST["currency"]
            if currency not in dict(CURRENCY_CHOICES):
                return JsonResponse({"error": _("Para birimi geçersiz.")}, status=400)
            plan.currency = currency
        if "room" in request.POST:
            room_value = request.POST["room"].strip()
            target = None
            if room_value:
                target = get_object_or_404(Room.objects.select_for_update(), pk=room_value)
                conflict = ReservationRoomPlan.objects.select_for_update().filter(
                    room=target,
                    reservation__check_in__lt=plan.reservation.check_out,
                    reservation__check_out__gt=plan.reservation.check_in,
                ).exclude(pk=plan.pk).exclude(
                    status__in=[ReservationRoomPlan.Status.CANCELLED, ReservationRoomPlan.Status.CHECKED_OUT]
                ).exists()
                if conflict:
                    return JsonResponse({"error": _("Seçilen oda bu tarihlerde dolu.")}, status=409)
            plan.room = target
        plan.save(update_fields=["room_type", "guest_count", "children_count", "price", "currency", "room"])
    return JsonResponse({
        "room_plan_id": plan.pk, "room": plan.room.number if plan.room_id else None,
        "room_type": plan.room_type, "guest_count": plan.guest_count,
        "children_count": plan.children_count, "price": str(plan.price),
        "currency": plan.currency, "status": plan.status,
    })


@login_required
@require_POST
def cancel_reservation_room(request, room_plan_id):
    """Cancel only the selected reservation-room allocation; never touch sibling rooms or folios."""
    with transaction.atomic():
        plan = get_object_or_404(
            ReservationRoomPlan.objects.select_for_update().select_related("reservation"),
            pk=room_plan_id,
        )
        if plan.status == ReservationRoomPlan.Status.CANCELLED:
            messages.info(request, _("Bu oda rezervasyonu zaten iptal edilmiş."))
        elif plan.status != ReservationRoomPlan.Status.RESERVED:
            messages.error(request, _("Yalnızca check-in yapılmamış oda rezervasyonu iptal edilebilir."))
        else:
            plan.status = ReservationRoomPlan.Status.CANCELLED
            plan.cancelled_at = timezone.now()
            plan.cancelled_by = request.user
            plan.save(update_fields=["status", "cancelled_at", "cancelled_by"])
            messages.success(request, _("Seçilen oda rezervasyonu iptal edildi. Diğer odalar ve folyo hareketleri değiştirilmedi."))
    return redirect(request.POST.get("next") or "reservation_list")
