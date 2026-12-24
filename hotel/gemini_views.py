"""Authenticated, read-only Gemini connection endpoint."""
import json
import logging
import re
import unicodedata
from datetime import timedelta
from difflib import SequenceMatcher

from django.http import JsonResponse
from django.db.models import Q
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_protect
from django.utils import timezone

from .gemini_service import (
    GeminiUnavailable, ask_gemini, build_night_audit_context,
    availability_query_requested, parse_availability_request, answer_availability_request,
    extract_room_number, answer_room_status_request,
)
from .night_audit import audit_snapshot, current_business_day
from .project_status import is_project_status_request, project_status_reply
from .models import Guest, Reservation, ReservationRoomPlan, ReservationActivityLog, Room, WorkOrder
from .room_inventory import room_available_for_stay
from .night_audit import reservation_balance, room_plan_balance


logger = logging.getLogger(__name__)


def _reservation_name_matches(query, limit=8):
    """Find likely reservation holders, tolerating reversed first/last names and typos."""
    normalized = _reservation_search_text(query)
    tokens = normalized.split()
    if not tokens:
        return []
    ranked = []
    reservations = Reservation.objects.select_related("room").order_by("-created_at")[:5000]
    for reservation in reservations:
        first = _reservation_search_text(reservation.guest_first_name)
        last = _reservation_search_text(reservation.guest_last_name)
        variants = [f"{first} {last}".strip(), f"{last} {first}".strip()]
        full_score = max(SequenceMatcher(None, normalized, candidate).ratio() for candidate in variants)
        name_tokens = [token for token in (first, last) if token]
        token_score = sum(
            max((SequenceMatcher(None, token, item).ratio() for item in name_tokens), default=0)
            for token in tokens
        ) / max(1, len(tokens))
        score = max(full_score, token_score * 0.94)
        if score >= 0.48:
            ranked.append((score, reservation))
    ranked.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
    return [
        {
            "reservation_id": reservation.reservation_id,
            "guest_name": reservation.guest_name,
            "check_in": reservation.check_in.strftime("%d.%m.%Y"),
            "check_out": reservation.check_out.strftime("%d.%m.%Y"),
            "room": reservation.room.number if reservation.room_id else "Atanmamış",
            "status": reservation.status,
            "confidence": round(score, 2),
        }
        for score, reservation in ranked[:limit]
    ]


def _reservation_lookup_response(payload, message):
    state = payload.get("reservation_lookup")
    if not isinstance(state, dict):
        return None
    step = state.get("step")
    if step == "name":
        name = message.strip()
        if len(name) > 200:
            return JsonResponse({"ok": False, "error": "İsim Soyisim 200 karakterden kısa olmalıdır."}, status=400)
        matches = _reservation_name_matches(name)
        if not matches:
            return JsonResponse({
                "ok": True, "mode": "reservation_lookup", "lookup_step": "name",
                "answer": "Bu isimle eşleşen bir rezervasyon bulamadım. İsim ve soyisminizi tekrar yazar mısınız?",
                "lookup_state": {"step": "name"},
            })
        return JsonResponse({
            "ok": True, "mode": "reservation_lookup", "lookup_step": "number",
            "answer": "Teşekkür ederim. En yakın isim eşleşmelerini aşağıda gösteriyorum. Tarih farklı girilmiş olabileceği için rezervasyon numaranızı da alabilir miyim?",
            "matches": matches,
            "lookup_state": {"step": "number", "guest_name": name},
        })
    if step == "number":
        number = message.strip().upper()
        guest_name = str(state.get("guest_name") or "").strip()
        matches = _reservation_name_matches(guest_name)
        match = next((item for item in matches if item["reservation_id"].casefold() == number.casefold()), None)
        if not match:
            return JsonResponse({
                "ok": True, "mode": "reservation_lookup", "lookup_step": "number",
                "answer": "Bu rezervasyon numarası verdiğiniz isimle eşleşmedi. Lütfen rezervasyon numarasını tekrar kontrol edip yazar mısınız?",
                "matches": matches,
                "lookup_state": {"step": "number", "guest_name": guest_name},
            })
        reservation = Reservation.objects.select_related("room").get(reservation_id=match["reservation_id"])
        return JsonResponse({
            "ok": True, "mode": "reservation_lookup", "lookup_step": "confirmed",
            "answer": (
                f"Rezervasyon kaydınızı buldum. Rezervasyon No: {reservation.reservation_id}. "
                f"Misafir: {reservation.guest_name}. Gerçek giriş tarihi: {reservation.check_in:%d.%m.%Y}; "
                f"çıkış tarihi: {reservation.check_out:%d.%m.%Y}. "
                f"Oda: {reservation.room.number if reservation.room_id else 'Henüz atanmadı'}. "
                f"Durum: {reservation.status}."
            ),
            "lookup_state": None,
        })
    return JsonResponse({"ok": False, "error": "Rezervasyon doğrulama adımı geçersiz."}, status=400)



def _active_today_room_plans(day):
    """Current checked-in room plans only; never mix in Night Audit context."""
    plans = ReservationRoomPlan.objects.select_related(
        "reservation", "room",
    ).filter(
        Q(status=Reservation.Status.CHECKED_IN) | Q(status__isnull=True),
        Q(check_in__lte=day) | Q(check_in__isnull=True),
        Q(check_out__gt=day) | Q(check_out__isnull=True),
        room__isnull=False,
        reservation__status=Reservation.Status.CHECKED_IN,
    ).order_by("room__number", "pk")
    return plans


def _room_guest_icon_counts(room, day):
    """Return actual checked-in Guest rows and planned guest slots for the active room stay."""
    active_plans = [
        plan for plan in room.reservation_room_plans.select_related("reservation").all()
        if plan.effective_status in (
            Reservation.Status.RESERVED,
            Reservation.Status.CHECKED_IN,
        )
        and (plan.effective_check_in is None or plan.effective_check_in <= day)
        and (plan.effective_check_out is None or plan.effective_check_out > day)
    ]
    checked_in_plans = [
        plan for plan in active_plans
        if plan.effective_status == Reservation.Status.CHECKED_IN
    ]
    checked_in_count = Guest.objects.filter(
        room_plan__in=checked_in_plans,
    ).count() + Guest.objects.filter(
        room=room,
        room_plan__isnull=True,
        reservation__status=Reservation.Status.CHECKED_IN,
    ).count()
    if active_plans:
        total_count = max(
            [checked_in_count] + [
                int(plan.planned_guest_count or 0) for plan in active_plans
            ]
        )
    else:
        reservations = Reservation.objects.filter(
            room=room,
            status__in=(Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN),
            check_in__lte=day,
            check_out__gt=day,
        )
        total_count = max(
            [checked_in_count] + [int(item.guest_count or 0) for item in reservations]
        )
    return checked_in_count, total_count

def _room_guest_names(room, day):
    # The assigned room plan is the primary source for a current stay.
    # Its dates may differ from the parent reservation dates, so do not
    # incorrectly filter plan-linked guests using only reservation dates.
    plans = [
        plan for plan in room.reservation_room_plans.select_related("reservation")
        .prefetch_related("guests").all()
        if plan.effective_status == Reservation.Status.CHECKED_IN
        and (plan.effective_check_in is None or plan.effective_check_in <= day)
    ]
    plan_guests = Guest.objects.filter(
        room_plan__in=plans,
    ).select_related("reservation", "room_plan").order_by("created_at", "pk")
    direct_room_guests = Guest.objects.filter(
        room=room,
        room_plan__isnull=True,
        reservation__status=Reservation.Status.CHECKED_IN,
    ).select_related("reservation").order_by("created_at", "pk")
    guests = list(plan_guests) + list(direct_room_guests)
    names = list(dict.fromkeys(
        f"{guest.first_name} {guest.last_name}".strip()
        for guest in guests
        if guest.first_name or guest.last_name
    ))
    if not names:
        # Older single-room reservations may predate room-plan guest links.
        reservations = Reservation.objects.filter(
            status=Reservation.Status.CHECKED_IN,
            room=room,
        )
        names = list(dict.fromkeys(
            f"{item.guest_first_name} {item.guest_last_name}".strip()
            for item in reservations
            if item.guest_first_name or item.guest_last_name
        ))
    return names

def _staff_room_lookup(message, request):
    normalized = _reservation_search_text(message)
    # Recover common keyboard/voice transcription substitutions inside a 3-digit room number.
    raw_room_match = re.search(r"(?<!\d)(\d[0-9a-zA-ZüÜöÖıİşŞçÇğĞ]{1}\d[a-zA-Z]?)(?!\d)", str(message or ""))
    room_candidate = None
    if raw_room_match:
        raw = raw_room_match.group(1).casefold()
        middle = raw[1].translate(str.maketrans({"u": "0", "ü": "0", "o": "0", "ö": "0", "l": "1", "i": "1", "ı": "1", "s": "5"}))
        room_candidate = raw[0] + middle + raw[2:]
    room_match = re.search(r"\b(\d{3}[a-z]?)\b", normalized)
    if room_candidate and room_candidate[:3].isdigit():
        room_number = room_candidate
    elif room_match:
        room_number = room_match.group(1)
    else:
        room_number = None
    # Short follow-ups inherit only the last explicitly checked room.
    # Room facts are always re-read from OTELSYS, never cached in session.
    follow_up_terms = (
        "bakiye", "odeme", "temiz", "kirli", "dnd", "cikis", "check out",
        "uzatacak", "uzatma", "misafir", "durumu", "kim kaliyor",
    )
    if not room_number and len(normalized.split()) <= 5 and any(
        term in normalized for term in follow_up_terms
    ):
        previous_room = request.session.get("gemini_last_room_number")
        if previous_room:
            room_number = str(previous_room)

    if room_number and (
        len(normalized.split()) <= 5
        or any(term in normalized for term in (
            "kim kaliyor", "kim var", "kim konakliyor", "odada kim", "kimler kaliyor", "durumu ne", "ne durumda", "oda durumu", "bakiye", "cikis", "check-out",
        ))
        or re.search(r"\b\d{3}[a-z]?\s*(?:te|ta|de|da)\s+kaliyor\b", normalized)
    ):
        room = Room.objects.filter(number__iexact=room_number).first()
        if not room:
            return "Bu oda numarasını OTELSYS oda listesinde bulamadım."
        request.session["gemini_last_room_number"] = room.number
        # The room-status formatter already includes the authoritative guest name.
        # Do not prepend a second guest-name sentence here.
        return answer_room_status_request(room.number)

    guest_match = re.search(
        r"\b([a-z0-9]+)\s+(?:hangi|nerede)\s+odada\s+(?:kaliyor|konakliyor)\b",
        normalized,
    )
    if not guest_match and any(term in normalized for term in (
        "hangi odada kaliyor", "hangi odada konakliyor", "hangi odada",
    )):
        words = normalized.split()
        stop = {"hangi", "odada", "kaliyor", "konakliyor", "misafir", "nerede"}
        first_name = next((word for word in words if word not in stop), "")
        if first_name:
            request.session["gemini_guest_room_lookup"] = {"first_name": first_name}
            return "Soyadı ne?"
    if guest_match:
        first_name = guest_match.group(1)
        request.session["gemini_guest_room_lookup"] = {"first_name": first_name}
        return "Soyadı ne?"

    state = request.session.get("gemini_guest_room_lookup")
    if state:
        surname = normalized.strip()
        if not surname or len(surname.split()) > 2:
            return "Soyadını tekrar yazar mısınız?"
        first_name = state.get("first_name", "")
        today = current_business_day().date
        candidates = Guest.objects.filter(
        ).select_related(
            "room", "room_plan__room", "reservation",
        ).order_by("-created_at")[:5000]
        matches = []
        for guest in candidates:
            first_score = SequenceMatcher(
                None, _reservation_search_text(guest.first_name), first_name,
            ).ratio()
            surname_score = SequenceMatcher(
                None, _reservation_search_text(guest.last_name), surname,
            ).ratio()
            plan = guest.room_plan if guest.room_plan_id else None
            room = guest.room or (plan.room if plan else None)
            plan_is_active = bool(
                plan and plan.room_id and plan.effective_status == Reservation.Status.CHECKED_IN
                and (plan.effective_check_in is None or plan.effective_check_in <= today)
            )
            # A direct Guest.room assignment is an explicit guest-to-room
            # link. It remains usable when the parent reservation has room
            # plans whose individual status has not been synchronized yet.
            legacy_is_active = bool(
                guest.reservation.status == Reservation.Status.CHECKED_IN
                and (guest.reservation.check_in <= today)
                and (not plan or guest.room_id)
            )
            if first_score >= 0.72 and surname_score >= 0.72 and room and (
                plan_is_active or legacy_is_active
            ):
                matches.append((guest, room))
        if not matches:
            reservations = Reservation.objects.filter(
                status=Reservation.Status.CHECKED_IN,
            ).select_related("room").prefetch_related("room_plans__room")[:5000]
            for reservation in reservations:
                first_score = SequenceMatcher(
                    None, _reservation_search_text(reservation.guest_first_name), first_name,
                ).ratio()
                last_score = SequenceMatcher(
                    None, _reservation_search_text(reservation.guest_last_name), surname,
                ).ratio()
                if first_score < 0.72 or last_score < 0.72:
                    continue
                assigned = list(reservation.assigned_rooms)
                for room in assigned:
                    matches.append((reservation, room))
        request.session.pop("gemini_guest_room_lookup", None)
        if not matches:
            return f"{first_name.title()} {surname.title()} adına bugün aktif konaklama kaydı bulamadım."
        lines = list(dict.fromkeys(
            f"Oda {room.number}" for _guest, room in matches
        ))
        return (
            f"{matches[0][0].first_name} {matches[0][0].last_name}: "
            + ", ".join(lines) + "."
        )
    return None


def _staff_missing_guest_rooms(day):
    rows = []
    plans = list(_active_today_room_plans(day))
    for plan in plans:
        expected = plan.planned_guest_count
        if expected is None:
            expected = plan.reservation.guest_count if plan.reservation.room_count == 1 else None
        if expected is None:
            continue
        registered = Guest.objects.filter(
            reservation=plan.reservation,
        ).filter(Q(room_plan=plan) | Q(room=plan.room)).distinct().count()
        if registered < expected:
            rows.append((plan.room.number, registered, expected))
    planned_ids = {plan.reservation_id for plan in plans}
    reservations = Reservation.objects.filter(
        status=Reservation.Status.CHECKED_IN,
        checked_in_on=day,
        check_in__lte=day,
        check_out__gt=day,
        room__isnull=False,
    ).exclude(pk__in=planned_ids).select_related("room")
    for reservation in reservations:
        registered = reservation.guests.count()
        if registered < reservation.guest_count:
            rows.append((reservation.room.number, registered, reservation.guest_count))
    return rows


def _staff_unpaid_rooms(day):
    rows = []
    plans = list(_active_today_room_plans(day))
    planned_reservation_ids = set()
    for plan in plans:
        planned_reservation_ids.add(plan.reservation_id)
        balance = room_plan_balance(plan)
        if balance is not None and balance > 0:
            rows.append((plan.room.number, balance))
    reservations = Reservation.objects.filter(
        status=Reservation.Status.CHECKED_IN,
        checked_in_on__lte=day,
        check_in__lte=day,
        check_out__gt=day,
    ).exclude(pk__in=planned_reservation_ids).select_related("room")
    for reservation in reservations:
        balance = reservation_balance(reservation)
        if balance is not None and balance > 0:
            room = reservation.room.number if reservation.room_id else "Atanmamış"
            rows.append((room, balance))
    return rows



def _staff_walkin_flow(message, request):
    normalized = _reservation_search_text(message)
    state = request.session.get("gemini_walkin_flow")
    if state is None and (
        "rezervasyon yap" in normalized or "walkin yap" in normalized
        or "walk in yap" in normalized
    ) and ("iki kisilik" in normalized or "2 kisilik" in normalized):
        request.session["gemini_walkin_flow"] = {"step": "view"}
        return ("Manzara tercihiniz nedir? Deniz manzarası, park manzarası veya fark etmez?", None)

    if not state:
        return None

    if state.get("step") == "view":
        if "park" in normalized:
            state["view"] = "park"
            state["step"] = "room_type"
            request.session["gemini_walkin_flow"] = state
            return ("Twin mi Studio mu tercih edersiniz?", None)
        if "deniz" in normalized:
            state["view"] = "sea"
            state["room_type"] = "PENTHOUSE"
            state["step"] = "guest_name"
            request.session["gemini_walkin_flow"] = state
            return ("Deniz manzaralı Penthouse önerebilirim. Misafirin adı soyadı nedir? Önceki konaklamasını da kontrol edeyim.", None)
        if any(term in normalized for term in ("farketmez", "onemli degil", "manzara istemem")):
            state["view"] = "any"
            state["step"] = "room_type"
            request.session["gemini_walkin_flow"] = state
            return ("Twin mi Studio mu tercih edersiniz?", None)
        return ("Deniz manzarası mı, park manzarası mı, yoksa fark etmez mi?", None)

    if state.get("step") == "room_type":
        if "studio" in normalized or "studyo" in normalized:
            state["room_type"] = "STUDIO"
        elif "twin" in normalized:
            state["room_type"] = "TWN"
        else:
            return ("Twin mi Studio mu? Lütfen oda tipini belirtin.", None)
        state["step"] = "guest_name"
        request.session["gemini_walkin_flow"] = state
        return ("Misafirin adı soyadı nedir? Önceki konaklamasını kontrol edip uygun odayı seçeyim.", None)

    if state.get("step") == "guest_name":
        tokens = normalized.split()
        if len(tokens) < 2:
            return ("Misafirin adını ve soyadını birlikte yazar mısınız?", None)
        first_name, last_name = tokens[0], " ".join(tokens[1:])
        day = current_business_day().date
        check_out = day + timedelta(days=1)
        rooms = list(Room.objects.filter(room_type__iexact=state["room_type"]).order_by("number"))
        if state.get("view") == "park":
            rooms = [room for room in rooms if str(room.number).upper().endswith("2")]
        available = [
            room for room in rooms
            if room_available_for_stay(room, day, check_out)
        ]
        if not available:
            request.session.pop("gemini_walkin_flow", None)
            return ("Bugün için bu manzara ve oda tipinde müsait oda bulamadım. Başka bir oda tipi deneyelim.", None)

        history = Guest.objects.select_related(
            "room", "room_plan__room",
        ).order_by("-created_at")[:5000]
        history_counts = {}
        for guest in history:
            first_score = SequenceMatcher(
                None, _reservation_search_text(guest.first_name), first_name,
            ).ratio()
            last_score = SequenceMatcher(
                None, _reservation_search_text(guest.last_name), last_name,
            ).ratio()
            if first_score < 0.72 or last_score < 0.72:
                continue
            previous_room = guest.room or (guest.room_plan.room if guest.room_plan_id else None)
            if previous_room:
                key = previous_room.number
                history_counts[key] = history_counts.get(key, 0) + 1
        preferred = next(
            (room for room in available if history_counts.get(room.number, 0)),
            available[0],
        )
        previous = sorted(history_counts.items(), key=lambda item: item[1], reverse=True)
        request.session.pop("gemini_walkin_flow", None)
        answer = (
            f"{first_name.title()} {last_name.title()} için bugün {state['room_type']} "
            f"tipinde {preferred.number} numaralı oda müsait."
        )
        if previous:
            answer += f" Önceki konaklamalarında en sık {previous[0][0]} numaralı oda kullanılmış."
        else:
            answer += " Önceki oda tercihi kaydı bulunamadı."
        answer += " Walk-in ekranını açın; misafir bilgilerini tamamlayıp Onayla ve Kapat ile kaydedin."
        url = reverse("reservation_create") + f"?room={preferred.pk}"
        return (answer, {"url": url, "label": "Walk-in ekranını aç"})

    request.session.pop("gemini_walkin_flow", None)
    return None


def _staff_capture_handover_note(message, request):
    """Persist staff-entered room operations and material movements as logbook notes."""
    normalized = _reservation_search_text(message)
    note_intent = any(term in normalized for term in (
        "not et", "not ekle", "takibe ekle", "handover a ekle", "handover'a ekle",
        "logbook a ekle", "logbook'a ekle", "hatirla",
    ))
    operational_detail = any(term in normalized for term in (
        "klima", "klimasi", "isitma", "sogutma", "teknik", "tamir", "bakim",
        "bebek yatagi", "ek yatak", "oda hazir", "temizlik", "minibar",
        "su siz", "lamba", "televizyon", "tv ", "perde", "kasa",
        "yastik", "carsaf", "nevresim", "havlu", "battaniye", "su alindi",
        "malzeme", "esya", "urun", "goturuldu", "getirildi", "verildi",
        "gonderildi", "aktarildi", "tasindi", "birakildi", "teslim edildi",
        "odadan alindi", "odaya verildi", "odaya gonderildi",
        "eksik malzeme", "malzeme tamamlandi", "eksikler tamamlandi",
        "eksik tamamlandi", "malzemeler tamamlandi", "stok tamamlandi",
        "malzeme yenilendi", "malzeme takviye edildi", "tamamlandi",
        "restock", "replenished", "supplies replenished",
    ))
    if not note_intent and not operational_detail:
        return None

    room_number = extract_room_number(message)
    if not room_number:
        room_number = request.session.get("gemini_last_room_number")
    room = Room.objects.filter(number__iexact=str(room_number)).first() if room_number else None
    if room is None:
        return "Logbook notunu doğru odaya bağlayabilmem için oda numarasını da söyler misiniz?"

    note = str(message or "").strip()
    note = re.sub(
        r"^.*?\b(?:not et|not ekle|takibe ekle|hatirla)\b[:\s,-]*",
        "",
        note,
        flags=re.IGNORECASE,
    ).strip() or str(message or "").strip()

    ReservationActivityLog.objects.create(
        room=room,
        activity_code="GEMINI_HANDOVER_NOTE",
        description=note[:4000],
        user=request.user,
        username=request.user.get_username(),
    )
    request.session["gemini_last_room_number"] = room.number
    return f"Oda {room.number} için logbook notunu kaydettim. Handover raporunda ayrı bir satır olarak görünecek: {note}"

def _staff_shift_handover_report():
    """Build a read-only, database-grounded handover report for any shift."""
    day = current_business_day().date
    notes = []

    # Recently recorded operational activity is the available logbook source.
    since = timezone.now() - timedelta(hours=24)
    activity = ReservationActivityLog.objects.filter(
        created_at__gte=since,
    ).exclude(activity_code="GEMINI_HANDOVER_NOTE").order_by("-created_at", "-pk")[:20]
    for item in activity:
        detail = item.description or item.reason or item.activity_code
        if detail:
            place = f"Oda {item.room_number}" if item.room_number else ""
            reservation = f"Rez. {item.reservation_number}" if item.reservation_number else ""
            prefix = " · ".join(part for part in (place, reservation) if part)
            stamp = timezone.localtime(item.created_at).strftime("%d.%m %H:%M")
            notes.append(f"{stamp} {prefix + ': ' if prefix else ''}{detail}".strip())

    # Outstanding work orders remain follow-up items until explicitly completed.
    for item in WorkOrder.objects.filter(completed=False).select_related("room").order_by(
        "-priority", "start_date", "pk"
    )[:30]:
        detail = item.description or item.work_type or item.service_status
        notes.append(
            f"Oda {item.room.number} · {item.department or 'Operasyon'} · "
            f"{item.priority}: {detail} (İş emri #{item.pk}, tamamlanmadı)"
        )

    # Explicit staff notes are durable activity records and remain visible in handover.
    handover_notes = ReservationActivityLog.objects.filter(
        activity_code="GEMINI_HANDOVER_NOTE",
        created_at__gte=since,
    ).select_related("room", "reservation").order_by("-created_at")[:100]
    for item in handover_notes:
        room = item.room_number or "Oda belirtilmemiş"
        upcoming_arrival = False
        if item.room_id:
            upcoming_arrival = Reservation.objects.filter(
                Q(room_id=item.room_id) | Q(additional_room_assignments__room_id=item.room_id) | Q(room_plans__room_id=item.room_id),
                status=Reservation.Status.RESERVED,
                check_in__gte=day,
                check_in__lte=day + timedelta(days=1),
            ).exists()
        priority = " · GİRİŞ YAPACAK ODA" if upcoming_arrival else ""
        stamp = timezone.localtime(item.created_at).strftime("%d.%m %H:%M")
        notes.append(f"{stamp} · Oda {room}{priority}: {item.description} [Personel notu]")

    # Guests whose planned departure date has arrived or passed still require
    # an explicit checkout/extension decision; date alone never checks them out.
    departures = Reservation.objects.filter(
        status=Reservation.Status.CHECKED_IN,
        check_out__lte=day,
    ).select_related("room").order_by("check_out", "pk")[:40]
    for reservation in departures:
        room = reservation.room.number if reservation.room_id else "Atanmamış"
        overdue = reservation.check_out < day
        label = "gecikmiş çıkış" if overdue else "bugün çıkış"
        notes.append(
            f"Oda {room} · {reservation.guest_name} · {label} "
            f"({reservation.check_out:%d.%m.%Y}); çıkış mı uzatma mı teyit edilmeli. ⚠️"
        )

    # Positive balances are surfaced as follow-up, but never treated as a
    # checkout blocker: OTELSYS carries unpaid balances forward.
    for room, balance in _staff_unpaid_rooms(day):
        notes.append(f"Oda {room} · Ödenmemiş bakiye: {balance}; folyo/ödeme takibi yapılmalı. ⚠️")

    dirty_rooms = list(Room.objects.filter(
        housekeeping_status=Room.HousekeepingStatus.DIRTY,
    ).values_list("number", flat=True)[:50])
    dnd_rooms = list(Room.objects.filter(
        housekeeping_status=Room.HousekeepingStatus.DND,
    ).values_list("number", flat=True)[:50])
    if dirty_rooms:
        notes.append("Temizlik bekleyen odalar: " + ", ".join(dirty_rooms) + ".")
    if dnd_rooms:
        notes.append("DND işaretli odalar: " + ", ".join(dnd_rooms) + ".")

    # Preserve order while avoiding duplicate lines from overlapping sources.
    unique_notes = list(dict.fromkeys(note for note in notes if note))
    if not unique_notes:
        unique_notes = ["Kayıtlarda son 24 saatte açık işlem, takip gerektiren çıkış/ödeme veya bekleyen iş emri görünmüyor."]
    return "SHIFT HANDOVER\n\n" + "\n\n".join(f"- {note}" for note in unique_notes)


def _is_shift_handover_request(normalized):
    tokens = set(normalized.split())
    return bool(tokens.intersection({"handover", "logbook", "takip"})) or any(
        phrase in normalized for phrase in (
            "shift handover", "vardiya devir", "vardiya notu",
            "onceki vardiya", "onceki vardiyadan", "devir raporu",
            "takip edilmesi gereken", "takip edilecekler",
        )
    )


def _staff_operational_answer(message, request):
    normalized = _reservation_search_text(message)
    day = current_business_day().date
    if _is_shift_handover_request(normalized):
        return _staff_shift_handover_report()
    room_answer = _staff_room_lookup(message, request)
    if room_answer is not None:
        return room_answer

    occupancy_terms = (
        "bugun kac oda dolu", "bugun dolu oda sayisi", "kac oda dolu",
        "dolu oda sayisi", "konaklayan oda sayisi", "kac oda konakliyor",
        "bugun kac oda bos", "bugun bos oda sayisi", "kac oda bos",
        "bos oda sayisi", "bugun oda doluluk", "oda doluluk sayisi",
    )
    if any(term in normalized for term in occupancy_terms):
        # A checked-in room remains occupied until an actual checkout changes
        # its room-plan/reservation status. The planned checkout date alone
        # must never release the room: the guest may extend the stay.
        active_plans = ReservationRoomPlan.objects.filter(
            Q(status=Reservation.Status.CHECKED_IN) | Q(
                status__isnull=True,
                reservation__status=Reservation.Status.CHECKED_IN,
                reservation__room_count=1,
            ),
            room__isnull=False,
        )
        occupied_room_ids = set(active_plans.values_list("room_id", flat=True))
        # Legacy records without room plans use reservation status as signal.
        # Exclude multi-room parents so an unchecked-in sibling is not counted.
        legacy = Reservation.objects.filter(
            status=Reservation.Status.CHECKED_IN,
            room__isnull=False,
            room_count=1,
        ).exclude(room_plans__isnull=False)
        occupied_room_ids.update(legacy.values_list("room_id", flat=True))
        occupied_count = len(occupied_room_ids)
        total_rooms = Room.objects.count()
        vacant_count = max(0, total_rooms - occupied_count)
        if "bos" in normalized:
            return f"Bugün {vacant_count} oda boş, {occupied_count} oda dolu. (Toplam {total_rooms} oda.)"
        return f"Bugün {occupied_count} oda dolu, {vacant_count} oda boş. (Toplam {total_rooms} oda.)"

    if any(term in normalized for term in (
        "ikinci kisi", "diger kisisi gelmeyen", "gelmeyen misafir",
        "misafiri gelmeyen", "eksik misafir", "kac kisi gelmedi",
    )):
        rows = _staff_missing_guest_rooms(day)
        if not rows:
            return "Bugün check-in yapan odalarda eksik misafir kaydı görünmüyor."
        return "Bugün eksik misafir bulunan odalar: " + "; ".join(
            f"Oda {room}: {registered}/{expected} kişi kayıtlı, {expected - registered} kişi eksik"
            for room, registered, expected in rows
        ) + "."

    if any(term in normalized for term in (
        "odeme alinmamis", "odemesi alinmamis", "odeme alinmayan",
        "borcu olan oda", "bakiyesi olan oda", "odenmemis bakiye",
    )):
        rows = _staff_unpaid_rooms(day)
        if not rows:
            return "Bugün konaklayan odalarda ödenmemiş bakiye görünmüyor."
        return "Ödenmemiş bakiyesi bulunan odalar: " + ", ".join(
            f"{room}" for room, _balance in rows
        ) + "."

    return None

@login_required
@csrf_protect
@require_POST
def gemini_chat(request):
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Geçersiz JSON."}, status=400)

    message = payload.get("message", "")
    if not isinstance(message, str) or not message.strip() or len(message) > 4000:
        return JsonResponse({"error": "Mesaj 1–4000 karakter olmalıdır."}, status=400)

    # Project-status questions are answered locally from OTELSYS's locked registry.
    # This must run in the actual Gemini desktop chat endpoint before any Gemini API call.
    if is_project_status_request(message):
        return JsonResponse({
            "ok": True,
            "provider": "otelsys",
            "mode": "project_status",
            "answer": project_status_reply(),
        })

    lookup_state = payload.get("reservation_lookup")
    if isinstance(lookup_state, dict):
        return _reservation_lookup_response(payload, message)

    normalized_message = _reservation_search_text(message)
    reservation_lookup_intent = any(term in normalized_message for term in (
        "rezervasyonumu kontrol", "rezervasyon kontrol", "rezervasyon yapmistim",
        "rezervasyon yaptirmistim", "rezervasyonum var", "rezervasyonumu bul",
        "rezervasyon kaydimi kontrol",
    ))
    if reservation_lookup_intent:
        return JsonResponse({
            "ok": True, "mode": "reservation_lookup", "lookup_step": "name",
            "answer": "Elbette, kontrol edelim. İsim Soyisim alabilir miyim?",
            "lookup_state": {"step": "name"},
        })

    # Routine conversational turns should not pay the latency cost of an
    # external model request.
    if normalized_message in {
        "merhaba", "selam", "gunaydin", "iyi gunler", "iyi aksamlar",
        "iyi geceler", "tesekkurler", "tesekkur ederim", "sag ol", "sagol",
    }:
        replies = {
            "merhaba": "Merhaba! Nasıl yardımcı olayım?",
            "selam": "Selam! Nasıl yardımcı olayım?",
            "gunaydin": "Günaydın! Nasıl yardımcı olayım?",
            "iyi gunler": "İyi günler! Nasıl yardımcı olayım?",
            "iyi aksamlar": "İyi akşamlar! Nasıl yardımcı olayım?",
            "iyi geceler": "İyi geceler!",
            "tesekkurler": "Rica ederim.",
            "tesekkur ederim": "Rica ederim.",
            "sag ol": "Her zaman. Başka nasıl yardımcı olayım?",
            "sagol": "Her zaman. Başka nasıl yardımcı olayım?",
        }
        return JsonResponse({
            "ok": True, "provider": "otelsys", "mode": "smalltalk",
            "answer": replies[normalized_message],
        })

    try:
        walkin_result = _staff_walkin_flow(message, request)
    except Exception:
        logger.exception("Gemini walk-in öneri akışı başarısız")
        return JsonResponse(
            {"ok": False, "error": "Walk-in oda önerisi OTELSYS kayıtlarından hazırlanamadı."},
            status=503,
        )
    if walkin_result is not None:
        answer, action = walkin_result
        return JsonResponse({
            "ok": True, "provider": "otelsys", "mode": "walkin_assist",
            "answer": answer, "action": action,
        })

    try:
        handover_note_answer = _staff_capture_handover_note(message, request)
        if handover_note_answer is not None:
            return JsonResponse({
                "ok": True, "provider": "otelsys", "mode": "handover_note",
                "answer": handover_note_answer,
            })
        staff_answer = _staff_operational_answer(message, request)
    except Exception:
        logger.exception("Gemini resepsiyon operasyon sorgusu başarısız")
        return JsonResponse(
            {"ok": False, "error": "Operasyon bilgileri OTELSYS kayıtlarından okunamadı."},
            status=503,
        )
    if staff_answer is not None:
        return JsonResponse({
            "ok": True, "provider": "otelsys", "mode": "staff_operations",
            "answer": staff_answer,
        })

    # A direct "ODA 105" question is a room-status request even when it does
    # not contain an availability keyword. Route it to OTELSYS records rather
    # than sending it to Gemini as an open-ended prompt.
    direct_room_query = bool(
        re.search(r"\b(?:oda|room)\b", message, re.IGNORECASE)
        and extract_room_number(message)
    )
    if availability_query_requested(message) or direct_room_query:
        room_number = extract_room_number(message)
        if room_number:
            try:
                answer = answer_room_status_request(room_number)
            except Exception:
                logger.exception("Gemini OTELSYS oda numarası müsaitlik sorgusu başarısız")
                return JsonResponse(
                    {"ok": False, "error": "Oda durumu OTELSYS kayıtlarından okunamadı. Lütfen tekrar deneyin."},
                    status=503,
                )
            return JsonResponse({
                "ok": True,
                "provider": "otelsys",
                "mode": "room_status",
                "answer": answer,
                "checked_in_guest_count": _room_guest_icon_counts(
                    Room.objects.get(number__iexact=str(room_number)), timezone.localdate(),
                )[0],
                "total_guest_count": _room_guest_icon_counts(
                    Room.objects.get(number__iexact=str(room_number)), timezone.localdate(),
                )[1],
            })

        try:
            availability_context = parse_availability_request(message.strip())
            answer = answer_availability_request(
                message.strip(), availability_context=availability_context,
            )
        except GeminiUnavailable as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)
        except Exception:
            logger.exception("Gemini OTELSYS müsaitlik sorgusu başarısız")
            return JsonResponse(
                {"ok": False, "error": "Rezervasyon müsaitlik bilgileri okunamadı. Lütfen tekrar deneyin."},
                status=503,
            )
        return JsonResponse({
            "ok": True,
            "provider": "gemini",
            "mode": "reservation_availability",
            "answer": answer,
        })

    try:
        answer = ask_gemini(
            message.strip(),
            system_instruction=(
                "You are OTELSYS's authenticated hotel receptionist assistant. "
                "Answer briefly in Turkish, in clear dialogue-style lines. "
                "Use only facts supplied by the application or reliable OTELSYS knowledge. "
                "If the answer is not known, reply exactly: Uygun yanıt bulunamadı. "
                "Do not mention Night Audit or unrelated operational reminders in availability, "
                "guest, room or payment conversations. Never invent live room or guest data."
            ),
        )
    except GeminiUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)

    return JsonResponse({"ok": True, "provider": "gemini", "answer": answer})


@login_required
@csrf_protect
@require_POST
def gemini_live_diagnostic(request):
    """Receive safe browser lifecycle metadata; never accept tokens or audio."""
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Geçersiz JSON."}, status=400)
    allowed = {
        "token_request_started", "token_received", "microphone_ready",
        "websocket_open", "setup_sent", "setup_complete", "first_audio_sent",
        "first_audio_received", "websocket_error", "websocket_closed",
        "client_exception", "setup_timeout",
    }
    event = payload.get("event")
    if event not in allowed:
        return JsonResponse({"error": "Geçersiz tanılama olayı."}, status=400)
    details = payload.get("details") if isinstance(payload.get("details"), dict) else {}
    safe = {}
    for key in ("phase", "elapsedMs", "sentAudioChunks", "receivedAudioChunks",
                "code", "reason", "wasClean", "setupComplete", "firstAudioSent",
                "firstAudioReceived", "setupLatencyMs", "mimeType", "base64Length",
                "samples", "frameMs", "bytes", "readyState", "message", "audioContextRate"):
        value = details.get(key)
        if isinstance(value, (str, int, float, bool)) or value is None:
            safe[key] = str(value)[:180] if isinstance(value, str) else value
    logger.warning("Gemini Live browser diagnostic event=%s details=%s", event, safe)
    return JsonResponse({"ok": True})



@login_required
@csrf_protect
@require_POST
def gemini_live_sdk_diagnostic(request):
    """Run an isolated Google GenAI SDK Live handshake with its own one-use token."""
    import asyncio
    import datetime
    import os
    import time

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live").strip()
    if not api_key:
        return JsonResponse({"ok": False, "error": "GEMINI_API_KEY is not configured."}, status=503)

    started = time.monotonic()
    logger.warning("Gemini Live SDK diagnostic phase=token_request model=%s", model)

    async def probe():
        from google import genai
        now = datetime.datetime.now(datetime.timezone.utc)
        issuer = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        token = await asyncio.to_thread(
            issuer.auth_tokens.create,
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=5)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(seconds=45)).isoformat(),
                "http_options": {"api_version": "v1beta"},
            },
        )
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Ephemeral token response did not contain a token name.")
        logger.warning("Gemini Live SDK diagnostic phase=token_created elapsed_ms=%s", round((time.monotonic()-started)*1000))
        sdk_client = genai.Client(api_key=token_name, http_options={"api_version": "v1beta"})
        logger.warning("Gemini Live SDK diagnostic phase=sdk_connect_start model=%s", model)
        async with asyncio.timeout(18):
            async with sdk_client.aio.live.connect(
                model=model,
                config={
                    "response_modalities": ["AUDIO"],
                    "speech_config": {
                        "voice_config": {
                            "prebuilt_voice_config": {"voice_name": "Aoede"}
                        }
                    },
                    "system_instruction": (
                        "You are the OTELSYS voice assistant. Reply in Turkish. "
                        "This is a connection diagnostic; do not perform any actions."
                    ),
                },
            ):
                logger.warning("Gemini Live SDK diagnostic phase=setup_complete elapsed_ms=%s", round((time.monotonic()-started)*1000))
                return {"ok": True, "phase": "setup_complete", "elapsed_ms": round((time.monotonic()-started)*1000)}
        return {"ok": False, "phase": "closed_without_setup"}

    try:
        result = asyncio.run(probe())
        logger.warning("Gemini Live SDK diagnostic result=%s", result)
        return JsonResponse(result)
    except Exception as exc:
        logger.exception(
            "Gemini Live SDK diagnostic failed phase=sdk_handshake elapsed_ms=%s error_type=%s",
            round((time.monotonic()-started)*1000), type(exc).__name__,
        )
        return JsonResponse({
            "ok": False,
            "phase": "sdk_handshake",
            "error_type": type(exc).__name__,
            "elapsed_ms": round((time.monotonic()-started)*1000),
        }, status=502)



@login_required
@csrf_protect
@require_POST
def gemini_live_sdk_v1alpha_diagnostic(request):
    """Compare SDK Live handshake using the documented v1alpha ephemeral-token path."""
    import asyncio
    import datetime
    import os
    import time

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live").strip()
    if not api_key:
        return JsonResponse({"ok": False, "error": "GEMINI_API_KEY is not configured."}, status=503)

    started = time.monotonic()
    logger.warning("Gemini Live SDK v1alpha diagnostic phase=token_request model=%s", model)

    async def probe():
        from google import genai
        now = datetime.datetime.now(datetime.timezone.utc)
        issuer = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
        token = await asyncio.to_thread(
            issuer.auth_tokens.create,
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=5)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(seconds=45)).isoformat(),
                "http_options": {"api_version": "v1alpha"},
            },
        )
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Ephemeral token response did not contain a token name.")
        logger.warning("Gemini Live SDK v1alpha diagnostic phase=token_created elapsed_ms=%s",
                       round((time.monotonic()-started)*1000))
        sdk_client = genai.Client(api_key=token_name, http_options={"api_version": "v1alpha"})
        logger.warning("Gemini Live SDK v1alpha diagnostic phase=sdk_connect_start model=%s", model)
        connect = sdk_client.aio.live.connect(
            model=model,
            config={
                "response_modalities": ["AUDIO"],
                "speech_config": {
                    "voice_config": {
                        "prebuilt_voice_config": {"voice_name": "Aoede"}
                    }
                },
                "system_instruction": (
                    "You are the OTELSYS voice assistant. Reply in Turkish. "
                    "This is a connection diagnostic; do not perform any actions."
                ),
            },
        )
        async with asyncio.timeout(18):
            async with connect:
                logger.warning("Gemini Live SDK v1alpha diagnostic phase=setup_complete elapsed_ms=%s",
                               round((time.monotonic()-started)*1000))
                return {"ok": True, "phase": "setup_complete",
                        "elapsed_ms": round((time.monotonic()-started)*1000)}
        return {"ok": False, "phase": "closed_without_setup"}

    try:
        result = asyncio.run(probe())
        logger.warning("Gemini Live SDK v1alpha diagnostic result=%s", result)
        return JsonResponse(result)
    except Exception as exc:
        logger.exception(
            "Gemini Live SDK v1alpha diagnostic failed phase=sdk_handshake elapsed_ms=%s error_type=%s",
            round((time.monotonic()-started)*1000), type(exc).__name__,
        )
        return JsonResponse({
            "ok": False, "phase": "sdk_handshake",
            "error_type": type(exc).__name__,
            "elapsed_ms": round((time.monotonic()-started)*1000),
        }, status=502)


@login_required
@csrf_protect
@require_POST
def gemini_live_raw_v1alpha_token(request):
    """Issue a separate one-use v1alpha token for browser WebSocket handshake diagnostics."""
    import asyncio
    import datetime
    import os
    import time

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_LIVE_MODEL", "gemini-3.8-live").strip()
    if not api_key:
        return JsonResponse({"ok": False, "error": "GEMINI_API_KEY is not configured."}, status=503)
    started = time.monotonic()
    try:
        from google import genai
        now = datetime.datetime.now(datetime.timezone.utc)
        issuer = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
        token = asyncio.run(asyncio.to_thread(
            issuer.auth_tokens.create,
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=5)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(seconds=45)).isoformat(),
                "http_options": {"api_version": "v1alpha"},
            },
        ))
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Ephemeral token response did not contain a token name.")
        logger.warning("Gemini Live raw v1alpha diagnostic phase=token_created model=%s elapsed_ms=%s",
                       model, round((time.monotonic()-started)*1000))
        return JsonResponse({"ok": True, "token": token_name, "model": model})
    except Exception as exc:
        logger.exception("Gemini Live raw v1alpha diagnostic failed phase=token_request error_type=%s",
                         type(exc).__name__)
        return JsonResponse({"ok": False, "error_type": type(exc).__name__}, status=502)

def _reservation_search_text(value):
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    value = ''.join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace('ı', 'i').replace('ß', 'ss')
    return ' '.join(re.findall(r'[a-z0-9]+', value))


@login_required
@csrf_protect
@require_POST
def reservation_voice_search(request):
    try:
        payload = json.loads(request.body or b'{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'error': 'Geçersiz JSON.'}, status=400)
    query = payload.get('query', '')
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        return JsonResponse({'error': 'Arama metni 1–500 karakter olmalıdır.'}, status=400)
    normalized = _reservation_search_text(query)
    tokens = normalized.split()
    date_match = re.search(r'(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)', query)
    wanted_date = None
    if date_match:
        try:
            from datetime import date
            wanted_date = date(int(date_match.group(3)), int(date_match.group(2)), int(date_match.group(1)))
        except ValueError:
            wanted_date = None
    ranked = []
    reservations = Reservation.objects.select_related('room').order_by('-created_at')[:5000]
    for reservation in reservations:
        full_name = f'{reservation.guest_first_name} {reservation.guest_last_name}'
        reversed_name = f'{reservation.guest_last_name} {reservation.guest_first_name}'
        names = [_reservation_search_text(full_name), _reservation_search_text(reversed_name)]
        fields = names + [_reservation_search_text(reservation.reservation_id), _reservation_search_text(reservation.agency), _reservation_search_text(reservation.room.number if reservation.room_id else '')]
        name_score = max(SequenceMatcher(None, normalized, candidate).ratio() for candidate in names)
        candidate_tokens = set((names[0] + ' ' + names[1]).split())
        token_score = sum(max((SequenceMatcher(None, token, item).ratio() for item in candidate_tokens), default=0) for token in tokens) / max(1, len(tokens))
        score = max(name_score, token_score * 0.94)
        if reservation.reservation_id and _reservation_search_text(reservation.reservation_id) in normalized:
            score = 1.0
        if wanted_date:
            if wanted_date in (reservation.check_in, reservation.check_out): score = min(1.0, score + 0.12)
            elif score >= 0.55: score -= 0.08
        if score >= 0.48: ranked.append((score, reservation))
    ranked.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
    results = []
    for score, reservation in ranked[:8]:
        results.append({'reservation_id': reservation.reservation_id, 'guest_name': reservation.guest_name, 'check_in': reservation.check_in.strftime('%d.%m.%Y'), 'check_out': reservation.check_out.strftime('%d.%m.%Y'), 'room': reservation.room.number if reservation.room_id else 'Atanmadı', 'agency': reservation.agency, 'status': reservation.status, 'confidence': round(score, 2), 'url': reverse('reservation_screen', args=[reservation.pk])})
    return JsonResponse({'ok': True, 'results': results, 'query': query})


@login_required
@csrf_protect
@require_POST
def gemini_live_token(request):
    """Issue a short-lived, single-use Gemini Live token to an authenticated employee."""
    import datetime
    import os

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return JsonResponse({"error": "GEMINI_API_KEY Render ortam değişkeninde bulunamadı."}, status=503)

    now = datetime.datetime.now(datetime.timezone.utc)
    model = os.environ.get(
        "GEMINI_LIVE_MODEL",
        "gemini-3.8-live",
    ).strip()
    system_instruction = (
        "You are the voice assistant for OTELSYS hotel reservations. "
        "Speak naturally and warmly in the user's language. "
        "At the start of each new session, greet the user and ask how you can help. "
        "In Turkish, say exactly: 'Merhaba, ben OTEL S Y S asistanınız. Bugün size nasıl yardımcı olabilirim?' "
        "In English, say: 'Hello, I'm your OTELSYS assistant. How can I help you today?' "
        "When speaking Turkish, pronounce the brand name as 'O-T-E-L S-Y-S'. "
        "Use a friendly, professional feminine-sounding voice when available. "
        "You are read-only: never create, edit, cancel, or delete reservations. "
        "For reservation lookup, ask the user to use the authenticated OTELSYS "
        "reservation search tool; do not claim to have searched records unless "
        "the application supplies search results."
    )
    try:
        from google import genai

        client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta"},
        )
        # Mint a single-use token only. The browser sends the complete Live
        # setup frame after connecting, matching Google's official ephemeral
        # token WebSocket example.
        token = client.auth_tokens.create(
            config={
                "uses": 1,
                "expire_time": (now + datetime.timedelta(minutes=30)).isoformat(),
                "new_session_expire_time": (now + datetime.timedelta(minutes=1)).isoformat(),
                "http_options": {"api_version": "v1beta"},
            }
        )
        token_name = getattr(token, "name", None)
        if not token_name:
            raise RuntimeError("Gemini Live boş erişim anahtarı döndürdü.")
        return JsonResponse({
            "ok": True,
            "provider": "gemini",
            "token": token_name,
            "model": model,
            "expires_in_seconds": 1800,
            "session_start_window_seconds": 60,
        })
    except Exception:
        logger.exception("Gemini Live geçici erişim anahtarı üretilemedi")
        return JsonResponse(
            {"error": "Gemini Live oturumu başlatılamadı. API anahtarı, model erişimi ve Live API yetkisini kontrol edin."},
            status=503,
        )
