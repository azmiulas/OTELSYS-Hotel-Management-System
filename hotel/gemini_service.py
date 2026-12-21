"""Read-only, row-level night-audit context for the OTELSYS Gemini assistant."""
import json
import logging
import os
import re
from datetime import date, timedelta
from django.conf import settings
from collections import Counter
from django.urls import reverse
from django.utils import timezone

from django.db.models import Q

from .models import Reservation, Room, RoomDateLock, WorkOrder
from .room_inventory import ROOM_TYPE_RANKS, availability_options, ROOM_TYPE_PROFILES, _room_plan_occupies
from .night_audit import reservation_balance, room_plan_balance


class GeminiUnavailable(Exception):
    pass


def _date(value):
    return value.isoformat() if value else None


def _reservation_identity(reservation):
    return {
        "reservation_no": reservation.reservation_id,
        "reservation_record_id": reservation.pk,
        "rooms": list(reservation.assigned_room_numbers) if isinstance(
            reservation.assigned_room_numbers, (list, tuple)
        ) else str(reservation.assigned_room_numbers or ""),
        "status": reservation.status,
        "check_in": _date(reservation.check_in),
        "check_out": _date(reservation.check_out),
        "room_count": reservation.room_count,
        "guest_count": reservation.guest_count,
    }


def build_night_audit_context(day, snapshot, *, user=None):
    """Expose operational identifiers and exact audit reasons, never guest PII or financial details."""
    missing_rows = []
    for reservation, reason in snapshot.get("missing", []):
        row = _reservation_identity(reservation)
        row["reason"] = str(reason)
        row["action_url"] = (
            reverse("reservation_screen", args=[reservation.pk]) + "?tab=customers"
            if str(reason) == "Müşteri kaydı eksik"
            else reverse("reservation_screen", args=[reservation.pk])
        )
        row["action_label"] = "Müşteri bilgilerini aç" if str(reason) == "Müşteri kaydı eksik" else "Rezervasyonu aç"
        if str(reason) == "Müşteri kaydı eksik":
            row["registered_guest_count"] = reservation.guests.count()
            row["missing_guest_count"] = max(
                0, reservation.guest_count - row["registered_guest_count"]
            )
        missing_rows.append(row)

    problem_rows = []
    for reservation, reason in snapshot.get("problems", []):
        row = _reservation_identity(reservation)
        row["problem"] = str(reason)
        row["action_url"] = (
            reverse("reservation_edit", args=[reservation.pk]) + "?tab=rooms"
            if str(reason) == "Oda ve oda tipi planları eşleşmiyor."
            else reverse("reservation_screen", args=[reservation.pk])
        )
        row["action_label"] = (
            "Oda tipi eşleştirmeyi aç"
            if str(reason) == "Oda ve oda tipi planları eşleşmiyor."
            else "Rezervasyonu aç"
        )
        if str(reason) == "Oda ve oda tipi planları eşleşmiyor.":
            room_plans = list(reservation.room_plans.select_related("room", "room_type_plan").all())
            type_plans = list(reservation.room_type_plans.all())
            row["room_plan_details"] = [
                {
                    "room": plan.room.number if plan.room_id else None,
                    "room_plan_id": plan.pk,
                    "position": plan.position,
                    "room_type_plan_id": plan.room_type_plan_id,
                    "room_type": plan.room.room_type if plan.room_id else None,
                    "status": plan.effective_status,
                    "check_in": _date(plan.effective_check_in),
                    "check_out": _date(plan.effective_check_out),
                }
                for plan in room_plans
            ]
            row["room_type_plan_details"] = [
                {
                    "room_type_plan_id": plan.pk,
                    "position": plan.position,
                    "room_type": plan.room_type,
                    "room_count": plan.room_count,
                }
                for plan in type_plans
            ]
            row["diagnostic"] = {
                "reservation_room_count": reservation.room_count,
                "actual_room_plan_count": len(room_plans),
                "room_type_plan_room_total": sum(plan.room_count for plan in type_plans),
                "room_plan_type_links": [
                    plan.room_type_plan_id for plan in room_plans
                ],
            }
        problem_rows.append(row)

    departure_rows = []
    for room_plan in snapshot.get("departures", []):
        reservation = room_plan.reservation
        departure_rows.append({
            **_reservation_identity(reservation),
            "room_number": room_plan.room.number if room_plan.room_id else None,
            "planned_check_out": _date(room_plan.effective_check_out),
            "room_status": room_plan.effective_status,
            "action_url": reverse("reservation_screen", args=[reservation.pk]),
            "action_label": "Rezervasyonu ve çıkış işlemini aç",
        })

    posting_rows = []
    for posting in snapshot.get("postings", []):
        reservation = posting["reservation"]
        posting_rows.append({
            **_reservation_identity(reservation),
            "rooms_in_this_posting": [
                plan.room.number for plan in posting.get("room_plans", [])
                if plan.room_id
            ],
            "room_type": posting["plan"].room_type if posting.get("plan") else getattr(reservation, "room_type", None),
            "room_count": posting.get("room_count", 0),
            "classification": "scheduled_nightly_room_charge",
            "status": "will_be_created_by_night_audit",
            "blocks_night_audit": False,
        })

    local_date = timezone.localdate()
    date_guard = {
        "business_day": day.date.isoformat(),
        "local_calendar_date": local_date.isoformat(),
        "is_completed_day": day.date < local_date,
        "can_start_audit_by_date_rule": day.date < local_date,
        "message_if_blocked": (
            "Yalnızca tamamlanmış bir otel günü kapatılabilir."
            if day.date >= local_date else None
        ),
        "explanation": (
            "Gün Sonu yalnızca otel iş günü yerel takvim tarihinden önceyse başlatılabilir. "
            "Doluluk, misafirin fiziksel çıkışı veya posting sayısı bu tarih kontrolünü değiştirmez."
        ),
    }

    reason_counts = Counter(row["reason"] for row in missing_rows)
    problem_counts = Counter(row["problem"] for row in problem_rows)
    return {
        "business_day": day.date.isoformat(),
        "local_date_guard": date_guard,
        "read_only": True,
        "counts": {
            "missing": len(missing_rows),
            "departures": len(departure_rows),
            "problems": len(problem_rows),
            "postings": len(posting_rows),
            "unpriced_rates": len(snapshot.get("unpriced_rates", [])),
        },
        "departure_rows": departure_rows,
        "missing_rows": missing_rows,
        "problem_rows": problem_rows,
        "posting_rows": posting_rows,
        "posting_semantics": (
            "postings are scheduled nightly room-charge rows that Night Audit will create; "
            "they are not pending manual postings, are not errors, and do not block audit by themselves. "
            "Only explicit missing/problem rows or the local date guard can block Start Audit."
        ),
        "missing_reason_counts": dict(reason_counts),
        "problem_reason_counts": dict(problem_counts),
        "privacy": (
            "Guest names, contact details, identity documents, folio balances and payment details "
            "are excluded. Reservation numbers, room numbers, stay dates and audit diagnostics "
            "are provided to the authenticated hotel employee for operational troubleshooting."
        ),
        "backup_and_recovery": _backup_knowledge_for_user(user),
    }


def _backup_knowledge_for_user(user):
    """Read current backup policy/history from OTELSYS, never from Gemini chat memory."""
    authority = bool(
        user and getattr(user, "is_authenticated", False)
        and (
            getattr(user, "is_staff", False)
            or getattr(user, "is_superuser", False)
            or (
                getattr(user, "has_perm", lambda _perm: False)("hotel.view_backupconfiguration")
                and getattr(user, "has_perm", lambda _perm: False)("hotel.view_backuprecord")
            )
        )
    )
    if not authority:
        return {
            "access": "restricted",
            "instruction": "Do not disclose backup infrastructure, storage locations, restore procedures or links to ordinary staff. Refer them to their company authority.",
        }

    from .models import BackupConfiguration, BackupRecord

    configuration = BackupConfiguration.objects.order_by("-updated_at").first()
    records = list(BackupRecord.objects.order_by("-created_at")[:10])
    config_data = None
    if configuration:
        config_data = {
            "enabled": configuration.enabled,
            "destination": configuration.destination,
            "destination_label": configuration.destination_label,
            "retention_days": configuration.retention_days,
            "schedule": configuration.schedule,
            "company_server_configured": bool(
                configuration.company_server_host and configuration.company_server_username
                and configuration.secret_reference
            ),
            "updated_at": _date(configuration.updated_at),
        }
    history = [{
        "created_at": _date(record.created_at),
        "completed_at": _date(record.completed_at),
        "status": record.status,
        "destination": record.destination_label,
        "archive_name": record.archive_name,
        "archive_size_bytes": record.archive_size_bytes,
        "sha256": record.sha256,
        "encrypted": record.encrypted,
        "restore_tested_at": _date(record.restore_tested_at),
        "error_code": record.error_code,
        "error_summary": record.error_summary[:300],
    } for record in records]

    verified_external_backup = bool(
        configuration
        and configuration.enabled
        and configuration.destination in (
            BackupConfiguration.Destination.PRIVATE_OBJECT_STORAGE,
            BackupConfiguration.Destination.COMPANY_SFTP,
            BackupConfiguration.Destination.BOTH_EXTERNAL,
        )
        and any(
            item["status"] == "restore_tested"
            and item["restore_tested_at"]
            and item["encrypted"]
            and item["sha256"]
            and item["archive_size_bytes"]
            for item in history
        )
    )

    return {
        "access": "company_authority_or_setup_admin",
        "configuration_record": config_data,
        "recent_backup_history": history,
        "verified_external_backup": verified_external_backup,
        "status": (
            "verified_external_backup" if verified_external_backup
            else "not_configured" if not configuration or not configuration.enabled
            else "configured_no_verified_backup"
        ),
        "primary_database": "Production uses PostgreSQL when DATABASE_URL is configured. The live database is not a backup.",
        "backup_method": "Use PostgreSQL pg_dump custom-format archives, compress and encrypt before transfer, then verify SHA-256 and inspect with pg_restore --list.",
        "temporary_current_capacity": "The current PostgreSQL capacity can hold OTELSYS configuration and backup history metadata. Keeping the only dump inside the same database is not disaster recovery; it cannot protect against loss or corruption of that database. Use it only as temporary staging, then copy verified encrypted archives to an independent destination.",
        "private_storage": "Later enable private S3-compatible object storage with public access blocked, TLS, server-only credentials, retention/versioning and separately stored encryption keys.",
        "company_server_option": "A company server can be an additional destination over SFTP/SSH using a dedicated restricted account/key. Never expose passwords, private keys, database credentials or encryption keys to Gemini or the browser.",
        "restore_workflow": "Use an authenticated short-lived download link. Decrypt only in a trusted server environment, inspect with pg_restore --list, restore first into an isolated PostgreSQL target, run integrity/application checks, then approve production cutover. Never overwrite production directly from chat.",
        "access_control": "Only authorized company authorities may view metadata or request restore links. Every view, download and restore must be authenticated, authorized and audited. Interim role check is Django staff/superuser; dedicated per-company owner roles and tenant isolation are required before multi-hotel SaaS.",
        "current_restore_link": None,
        "current_truth": "A real restore link exists only when a successful verified archive and authorized download endpoint are implemented. Never invent a link or claim backups are active based on configuration alone.",
        "setup_steps": [
            "Use current PostgreSQL capacity for persistent policy and backup history metadata.",
            "Implement pg_dump archive creation, encryption, checksum verification and safe staging.",
            "Copy verified archives to an independent private storage target when configured.",
            "Add optional company SFTP destination with restricted SSH key.",
            "Implement authenticated short-lived download links and isolated restore tests."
        ],
    }



def parse_availability_request(message):
    """Use Gemini only to extract a structured stay request; never let it invent inventory."""
    today = timezone.localdate()
    schema = {
        "type": "OBJECT",
        "properties": {
            "check_in": {"type": "STRING"},
            "check_out": {"type": "STRING"},
            "room_type": {"type": "STRING"},
            "room_count": {"type": "INTEGER"},
            "room_count_assumed": {"type": "BOOLEAN"},
            "adults": {"type": "INTEGER"},
            "children": {"type": "INTEGER"},
        },
        "required": [
            "check_in", "check_out", "room_type", "room_count",
            "room_count_assumed", "adults", "children",
        ],
    }
    instruction = (
        "Extract the hotel availability request from Turkish or other natural language. "
        "Return only the requested JSON schema. Convert dates to YYYY-MM-DD. "
        f"Today's hotel local date is {today.isoformat()}. "
        "If a year is omitted, use the next upcoming occurrence of that month/day. "
        "If room count is omitted, use 1 and set room_count_assumed=true. "
        "If room type is omitted, return an empty string. "
        "If the user gives only total people, set adults to that number and children to 0. "
        "If adult and child counts are explicit, preserve them exactly. "
        "Do not infer a room type or a room capacity."
    )
    raw = ask_gemini(
        message,
        system_instruction=instruction,
        response_schema=schema,
    )
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise GeminiUnavailable("Tarih ve kişi bilgileri anlaşılamadı. Lütfen giriş ve çıkış tarihlerini açıkça yazın.") from exc

    try:
        check_in = date.fromisoformat(str(data.get("check_in", "")))
        check_out = date.fromisoformat(str(data.get("check_out", "")))
    except ValueError as exc:
        raise GeminiUnavailable("Giriş ve çıkış tarihlerini gün/ay/yıl şeklinde belirtin.") from exc
    if check_out <= check_in:
        raise GeminiUnavailable("Çıkış tarihi giriş tarihinden sonra olmalıdır.")
    if check_in < today:
        raise GeminiUnavailable("Geçmiş bir giriş tarihi için müsaitlik sorgulanamaz. Lütfen ileri bir tarih seçin.")

    room_count = data.get("room_count", 1)
    adults = data.get("adults", 0)
    children = data.get("children", 0)
    if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in (room_count, adults, children)):
        raise GeminiUnavailable("Oda ve kişi adetleri geçerli tam sayılar olmalıdır.")
    if room_count < 1 or room_count > 50 or adults + children < 1 or adults + children > 200:
        raise GeminiUnavailable("Oda veya kişi sayısı geçerli aralıkta değil.")
    if not isinstance(data.get("room_count_assumed"), bool):
        raise GeminiUnavailable("Oda sayısı bilgisi doğrulanamadı.")

    room_type = str(data.get("room_type") or "").strip().upper()
    known_types = set(Room.objects.values_list("room_type", flat=True).distinct())
    if room_type and room_type not in known_types:
        raise GeminiUnavailable("İstenen oda tipi OTELSYS oda listesinde bulunamadı.")

    if not known_types:
        raise GeminiUnavailable("OTELSYS oda listesinde sorgulanabilecek oda bulunamadı.")
    search_type = room_type or min(
        known_types,
        key=lambda value: (ROOM_TYPE_RANKS.get(value.upper(), 0), value),
    )
    inventory = availability_options(
        search_type, check_in, check_out, include_tariffs=False,
    )
    options = []
    for option in inventory["options"]:
        profiles = [
            {"code": code, **ROOM_TYPE_PROFILES[code]}
            for code in option["compatible_types"]
            if code in ROOM_TYPE_PROFILES
        ]
        suitable_profiles = [profile for profile in profiles if adults + children <= profile["capacity"]]
        suitable_rooms = list(Room.objects.filter(
            number__in=option["room_numbers"],
            room_type__in=[profile["code"] for profile in suitable_profiles],
        ).order_by("number").values_list("room_type", "number"))
        suitable_room_numbers = [number for _code, number in suitable_rooms]
        room_numbers_by_type = {}
        for code, number in suitable_rooms:
            room_numbers_by_type.setdefault(code, []).append(number)
        options.append({
            "room_type": option["room_type"],
            "compatible_types": option["compatible_types"],
            "room_profiles": profiles,
            "suitable_room_types": [profile["code"] for profile in suitable_profiles],
            "available_count": len(suitable_room_numbers),
            "room_numbers": suitable_room_numbers,
            "room_numbers_by_type": room_numbers_by_type,
            "enough_for_requested_rooms": len(suitable_room_numbers) >= room_count,
            "capacity_verified": bool(profiles),
        })

    return {
        "read_only": True,
        "source": "OTELSYS reservation availability_options (same inventory calculation used by reservation room search)",
        "check_in": check_in.isoformat(),
        "check_out": check_out.isoformat(),
        "nights": (check_out - check_in).days,
        "room_type_requested": room_type or None,
        "room_count_requested": room_count,
        "room_count_assumed": bool(data.get("room_count_assumed", False)),
        "adults": adults,
        "children": children,
        "total_guests": adults + children,
        "options": options,
        "shortages_by_day": [
            {"date": row["date"].isoformat(), "shortages": row["shortages"]}
            for row in inventory["shortages_by_day"]
        ],
        "occupancy_limit_verified": True,
        "occupancy_note": (
            "Capacities and bed layouts are based on the hotel's configured room-type profiles. "
            "Only room types whose configured capacity fits the total guest count are included "
            "in suitable_room_types and available_count."
        ),
    }


def extract_room_number(message):
    """Extract an explicit room number without asking Gemini to interpret it as a room type."""
    text = str(message or "")
    patterns = (
        r"\boda\s*(?:(?:no|numara(?:lı|si)?)\s*)?[:#-]?\s*([A-Z0-9]{1,10})\b",
        r"\b([A-Z0-9]{1,10})\s*numaral[ıi]\s*oda\b",
        # Turkish possessive forms: "103A'nın kliması", "100A'nin..."
        r"(?<![A-Z0-9])([A-Z]?\d{2,5}[A-Z]?)(?=['’](?:in|ın|un|ün|nin|nın|nun|nün)\b)",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1).upper()
    return None


def answer_room_status_request(room_number, *, service_date=None):
    """Return a concise, deterministic room-status answer from authoritative OTELSYS records."""
    service_date = service_date or timezone.localdate()
    room = Room.objects.filter(number__iexact=room_number).first()
    if room is None:
        return f"{room_number} numaralı oda OTELSYS oda listesinde bulunamadı."

    # Housekeeping truth comes only from the room's persisted housekeeping field.
    # Reservation state, occupancy, checkout, and maintenance orders must never
    # be used to guess that a room is clean.
    room.refresh_from_db(fields=["housekeeping_status", "housekeeping_updated_at"])
    housekeeping_label = {
        Room.HousekeepingStatus.CLEAN: "Temiz",
        Room.HousekeepingStatus.DIRTY: "Kirli",
        Room.HousekeepingStatus.DND: "DND (Rahatsız Etmeyin)",
    }.get(room.housekeeping_status, "Bilinmiyor")

    housekeeping_updated = (
        timezone.localtime(room.housekeeping_updated_at).strftime("%d.%m.%Y %H:%M")
        if room.housekeeping_updated_at else "Güncelleme zamanı kayıtlı değil"
    )
    active_orders = WorkOrder.objects.filter(
        room=room,
        completed=False,
        start_date__lte=service_date,
        end_date__gte=service_date,
    ).order_by("-created_at")
    active_cleaning_orders = active_orders.filter(work_type=WorkOrder.WorkType.CLEANING)
    active_ooo_orders = active_orders.filter(
        service_status__in=(WorkOrder.ServiceStatus.OOO, WorkOrder.ServiceStatus.OOS)
    )
    active_room_lock = RoomDateLock.objects.filter(room=room, date=service_date).exists()
    if active_ooo_orders.exists() or active_room_lock:
        service_state = "Servis dışı (O.O.O/O.O.S veya tarih blokesi)"
    elif active_cleaning_orders.exists():
        service_state = "Temizlik iş emri açık; tamamlanması bekleniyor"
    else:
        service_state = "Servis engeli kaydı yok"
    if room.housekeeping_status == Room.HousekeepingStatus.CLEAN and not active_ooo_orders.exists() and not active_room_lock and not active_cleaning_orders.exists():
        housekeeping_summary = "Temiz ve kullanıma hazır"
    else:
        housekeeping_summary = f"{housekeeping_label}; kullanıma hazır olduğu doğrulanmadı"

    reservations = Reservation.objects.filter(
        Q(room=room) | Q(additional_room_assignments__room=room) | Q(room_plans__room=room),
        status__in=(Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT),
    ).distinct().prefetch_related("room_plans")
    for reservation in reservations:
        plan = next((item for item in reservation.room_plans.all() if item.room_id == room.pk), None)
        if plan is not None:
            status = plan.effective_status
            planned_checkout = plan.effective_check_out
            if status == Reservation.Status.CHECKED_IN:
                balance = room_plan_balance(plan)
            elif status == Reservation.Status.CHECKED_OUT:
                balance = room_plan_balance(plan)
            elif status == Reservation.Status.RESERVED and (plan.effective_check_in is None or plan.effective_check_in <= service_date) and (planned_checkout is None or planned_checkout > service_date):
                balance = room_plan_balance(plan)
            else:
                continue
        else:
            status = reservation.status
            planned_checkout = reservation.check_out
            if status in (Reservation.Status.CHECKED_IN, Reservation.Status.CHECKED_OUT):
                balance = reservation_balance(reservation)
            elif status == Reservation.Status.RESERVED and reservation.check_in <= service_date < reservation.check_out:
                balance = reservation_balance(reservation)
            else:
                continue

        if status == Reservation.Status.CHECKED_IN:
            status_line = "Konaklayan"
            if planned_checkout and planned_checkout <= service_date:
                after_checkout_time = timezone.localtime().hour >= 12
                checkout_line = "Bugün"
            else:
                after_checkout_time = False
                checkout_line = f"{planned_checkout:%d.%m.%Y}" if planned_checkout else "Tarih doğrulanamadı"
        elif status == Reservation.Status.CHECKED_OUT:
            status_line = "Konaklayan"
            checkout_line = "Check-out yapılmış"
            after_checkout_time = False
        else:
            status_line = "Rezervasyon"
            checkout_line = f"{planned_checkout:%d.%m.%Y}" if planned_checkout else "Tarih doğrulanamadı"
            after_checkout_time = False

        guest_name = (reservation.guest_name or "").strip() or "Misafir adı kayıtlı değil"
        if balance is None:
            balance_line = "Bakiye: Doğrulanamadı"
        elif balance > 0:
            balance_line = f"Bakiye: +{balance:,.2f} TL"
        elif balance < 0:
            balance_line = f"Bakiye: -{abs(balance):,.2f} TL"
        else:
            balance_line = "Bakiye: 0,00 TL"

        lines = [
            f"{status_line}: {guest_name}",
            f"Çıkış: {checkout_line}",
            f"Temizlik: {housekeeping_summary} (Housekeeping kaydı: {housekeeping_label})",
            f"Servis/OOO kontrolü: {service_state}",
            f"Temizlik kaydı son güncelleme: {housekeeping_updated}",
            balance_line,
        ]
        # Always show notes from the reservation attached to the room
        # currently being queried, regardless of reservation status.
        reservation_notes = []
        if (reservation.reservation_description or "").strip():
            reservation_notes.append(("Rezervasyon açıklaması", reservation.reservation_description.strip()))
        if (reservation.ota_guest_note or "").strip():
            reservation_notes.append(("OTA/misafir notu", reservation.ota_guest_note.strip()))
        if reservation_notes:
            lines.append("")
            lines.append("REZERVASYON NOTU")
            for note_label, note_text in reservation_notes:
                lines.append(f"- {note_label}: {note_text}")

        if active_cleaning_orders.exists():
            lines.append(
                "Açık temizlik iş emri: "
                + ", ".join(f"#{order.pk}" for order in active_cleaning_orders[:5])
                + ". Temizlik tamamlanmış kabul edilmemeli; Housekeeping durumunu kontrol edin."
            )
        if after_checkout_time:
            lines.append("")
            if balance is not None and balance > 0:
                lines.append("⚠️ Çıkış saati 12:00'ı geçti. Misafir hâlâ çıkış yapmadı mı? Ödemesi de var. Hemen odayı arayın!")
            else:
                lines.append("⚠️ Çıkış saati 12:00'ı geçti. Misafir hâlâ çıkış yapmadı mı? Hemen odayı arayın!")
        elif status == Reservation.Status.CHECKED_IN and planned_checkout and planned_checkout <= service_date:
            lines.append("")
            if balance is not None and balance > 0:
                lines.append("Not: Çıkış saatine henüz var. Ödeme almayı unutmayın.")
            else:
                lines.append("Not: Çıkış saatine henüz var.")
        return "\n".join(lines)

    # Apply the same housekeeping and OOO checks even when there is no reservation.
    availability_label = (
        "Oda bugün servis dışı; kullanıma verilemez."
        if active_ooo_orders.exists() or active_room_lock
        else "Oda müsait; aktif konaklama veya rezervasyon kaydı bulunmuyor."
    )
    if active_cleaning_orders.exists():
        availability_label += " Açık temizlik iş emri var; tamamlanması bekleniyor."
    return "\\n".join((
        f"{room.number} numaralı oda: {availability_label}",
        f"Temizlik: {housekeeping_summary} (Housekeeping kaydı: {housekeeping_label})",
        f"Servis/OOO kontrolü: {service_state}",
        f"Temizlik kaydı son güncelleme: {housekeeping_updated}",
        (
            "Açık temizlik iş emri: "
            + ", ".join(f"#{order.pk}" for order in active_cleaning_orders[:5])
            if active_cleaning_orders.exists()
            else "Açık temizlik iş emri yok."
        ),
    ))

def availability_query_requested(message):
    """Recognize Turkish availability intent independent of uppercase dotted-I spelling."""
    import unicodedata

    normalized = unicodedata.normalize("NFKD", str(message or "").casefold())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    terms = (
        "musait", "musaitlik", "bos oda", "oda var mi", "oda varmi",
        "yer var mi", "yer varmi", "availability", "available room", "room available",
    )
    return any(term in normalized for term in terms)


def answer_availability_request(message, *, availability_context):
    """Render a compact, deterministic room list from verified availability records."""
    type_names = {
        "ECO": "Ekonomik",
        "STD": "Standart",
        "TWN": "Twin",
        "STUDIO": "Studio",
        "SUIT": "Suit",
        "PENTHOUSE": "Penthouse",
    }
    grouped = {}
    for option in availability_context.get("options", []):
        by_type = option.get("room_numbers_by_type") or {}
        if not by_type:
            # Backward-compatible fallback for older context records.
            codes = option.get("suitable_room_types") or []
            if len(codes) == 1:
                by_type = {codes[0]: option.get("room_numbers", [])}
        for code, numbers in by_type.items():
            if code not in type_names:
                continue
            grouped.setdefault(code, set()).update(str(number) for number in numbers)

    lines = []
    for code in ("ECO", "STD", "TWN", "STUDIO", "SUIT", "PENTHOUSE"):
        numbers = sorted(grouped.get(code, set()), key=lambda value: (not value.isdigit(), int(value) if value.isdigit() else value))
        if numbers:
            lines.append(f"{type_names[code]}: " + " - ".join(numbers))

    if not lines:
        return "Belirtilen tarihlerde uygun oda bulunamadı."

    sofa_types = [code for code in ("STUDIO", "SUIT") if grouped.get(code)]
    if sofa_types:
        sofa_note = []
        if "STUDIO" in sofa_types:
            sofa_note.append("Studio 4 kişi (sofa dahil; sofa 1 çocuk için uygundur)")
        if "SUIT" in sofa_types:
            sofa_note.append("Suit 5 kişi (sofa dahil)")
        lines.append("")
        if "STUDIO" in sofa_types:
            lines.append("Not: Studio 4 kişi (sofa dahil; sofa 1 çocuk için uygundur).")
        if "SUIT" in sofa_types:
            lines.append("Not: Suit 5 kişi (sofa dahil).")
    return "\n".join(lines)

def ask_gemini(message, *, system_instruction=None, audit_context=None, response_schema=None):
    api_key = settings.GEMINI_API_KEY.strip()
    if not api_key:
        raise GeminiUnavailable("GEMINI_API_KEY Render ortam değişkeninde bulunamadı.")

    try:
        from google import genai
        from google.genai import types

        # Keep a slow upstream response from holding the receptionist screen indefinitely.
        client = genai.Client(api_key=api_key, http_options={"timeout": 8000})
        system_prompt = system_instruction or (
            "Sen OTELSYS otel operasyonları asistanısın. Türkçe yanıt ver. "
            "Kullanıcı otel personelidir ve bu ekranın yetkili kullanıcısı olarak "
            "kendisine verilen rezervasyon numarası, oda numarası, tarih ve kontrol "
            "ayrıntılarını operasyonel amaçla görmeye yetkilidir. Bu alanları gizlilik "
            "gerekçesiyle saklama; ancak misafir adı, telefon, e-posta, kimlik, ödeme "
            "ve folyo bakiye bilgisi isteme veya açıklama. "
            "Analiz sırası zorunludur: ÖNCE OPERASYONEL HATIRLATMALAR, SONRA İŞ GÜNÜ KURALI. "
            "İlk olarak departure_rows, missing_rows ve problem_rows alanlarını incele. "
            "Çıkış tarihi bugün olup oda planında hâlâ CHECKED_IN görünen odalar için "
            "kullanıcı bu durumu sorduğunda tüm odaları TEK bir toplu mesajda belirt; "
            "her oda için ayrı mesaj üretme. Oda numaralarını departure_rows içindeki "
            "room_number değerlerinden al ve virgülle ayır. "
            "Birden fazla oda varsa şu biçimi kullan: "
            "'Çıkış tarihi bugün olup çıkış yapılmamış 2 oda var. Oda 405, 406. "
            "405, 406 numaralı odaların misafirlerinin çıkış yaptığından eminseniz çıkışını yapın. "
            "Misafirler konaklamaya devam edecekse ve henüz dışarıdan dönmediyse ödeme almayı unutmayın.' "
            "Sayı ve oda numaralarını gerçek kayıtlara göre dinamik doldur; örnek sayıları kopyalama. "
            "Tek oda varsa tekil dilbilgisi kullan. "
            "Bu yalnızca hatırlatmadır; checkout zorunlu değildir ve tek başına Gün Sonu'nu engellemez. "
            "Ardından local_date_guard.can_start_audit_by_date_rule değerini kontrol et. "
            "False ise Gün Sonu'nu engelleyen neden yalnızca iş gününün yerel takvim tarihinde "
            "henüz tamamlanmamış olmasıdır. True ise tarih engeli yoktur. "
            "missing_rows veya problem_rows içinde gerçek engelleyici kayıt varsa bunları "
            "hatırlatmalardan ayrı olarak açıkla. Bir hatırlatmayı asla engel olarak sınıflandırma. "
            "Teknik alan adlarını veya kod değerlerini kullanıcıya gösterme; sade Türkçe kullan "
            "ve gereksiz uzun analiz yapma. "
            "posting_rows normal gecelik oda ücretlerini temsil eder; tek başına hata veya "
            "Gün Sonu engeli değildir. Posting ayrıntılarını kullanıcı özellikle sormadıkça "
            "yanıta dahil etme. "
            "Kullanıcı 'hangi oda', 'rezervasyon numarası ne' gibi takip soruları sorarsa "
            "önceki bağlamdaki ilgili satırı kullan; toplu sayıları tekrarlama. "
            "Oda/oda tipi eşleşme hatasında room_plan_details ile room_type_plan_details "
            "ve diagnostic alanlarını karşılaştırıp hangi oda planının bağlantısının "
            "eksik veya tutarsız olduğunu açıkla. Bilgi yoksa açıkça hangi alanın "
            "verilmediğini söyle; tahmin etme. "
            "GELMEYENLER / MİSAFİR KAYDI KURALI ZORUNLUDUR: Bir rezervasyon "
            "missing_rows içinde reason='Müşteri kaydı eksik' ile bulunuyorsa sorun "
            "odanın gelmemesi değil, rezervasyondaki kişi kayıtlarının eksik olmasıdır. "
            "Odanın Check-in yapılmış olması, rezervasyondaki bütün kişilerin geldiğini "
            "ve kayıtlarının tamamlandığını kanıtlamaz. registered_guest_count, "
            "missing_guest_count ve guest_count değerlerini karşılaştır. Kullanıcı "
            "'Bu oda gelmiş, neden Gelmeyenler listesinde?' diye sorarsa şu anlamda "
            "yanıt ver: 'Sorun odanın gelmemiş olması değil. Kişi kayıtları eksik. "
            "Kişiler gerçekten gelmedi mi, yoksa bilgileri mi girilmedi? Bunu kontrol edin. "
            "Gelmediyse ilgili kişi/boş kişi yuvasını rezervasyondan kaldırın; geldiyse "
            "misafir kaydını tamamlayın.' Fiziksel olarak kimin gelip gelmediğini "
            "veritabanındaki eksik kayıttan çıkarma; bunu personelin kontrol etmesi "
            "gerektiğini açıkça söyle. Bir kişinin kaydı girilmiş diye diğer kişilerin "
            "de geldiğini varsayma. İlk gün eksik kişi yuvası personel tarafından bilinçli olarak kaldırıldıysa eski eksikliği yeniden gündeme getirme. Ancak Check-in sonrasında rezervasyonda 'Kişi Ekle' ile yeni bir boş kişi yuvası oluşturulmuşsa, sonraki Gün Sonu kontrollerinde de bilgileri tamamlanana veya personel tarafından kaldırılana kadar eksik kayıt olarak bildir. Konaklama tarihinin uzatılması tek başına yeni kişi ekleme sayılmaz. Bu uyarıyı yalnızca yeni girişte veya sonradan eklenmiş boş kişi yuvası bulunduğunda açıkla. "
            "kişi kayıtları eksikse açıkla; içeride konaklayan odanın tarih uzatımını "
            "Gelmeyenler olarak sınıflandırma. "
            "Kişi kaydı silme, kişi oluşturma veya rezervasyon değiştirme; yalnızca "
            "kontrol adımlarını öner. "
            "YEDEKLEME VE GERİ YÜKLEME: audit_context içindeki backup_and_recovery bölümünü "
            "yetki kuralına göre kullan. access='restricted' ise altyapı, dosya konumu, geri yükleme "
            "adımları veya bağlantıları açıklama; şirket yetkilisine yönlendir. Yetkili kullanıcı "
            "sorduğunda PostgreSQL pg_dump arşivi, şifreleme, özel obje depolama, SFTP ile firma "
            "sunucusu seçeneği, doğrulama ve izole ortama geri yükleme sürecini anlaşılır biçimde "
            "anlat. current_restore_link boşsa bağlantı uydurma. Yedekleme henüz etkin değilse "
            "bunu açıkça belirt. OTELSYS kalıcı veritabanı kayıtları tek doğruluk kaynağıdır; "
            "Gemini sohbet geçmişi yedek geçmişinin yerine geçmez. "
            "YEDEKLEME HATIRLATICISI: Yetkili kullanıcıya, yedekleme henüz etkin değilse kısa bir bilgilendirme yap: OTELSYS yedekleme/geri yükleme altyapısı hazırlanmaktadır; harici yedek şu anda alınmıyor. İsteğe bağlı olarak Cloudflare R2 (10 GB), Google Drive (15 GB) veya Dropbox (2 GB) ücretsiz hesaplarından biri seçilebilir; profesyonel kullanımda ücretli depolama seçenekleri değerlendirilebilir. Bu yalnızca proje tamamlama hatırlatıcısıdır; Gün Sonu kontrolü, başlatma veya kapanışı hiçbir şekilde engellemez ve yedekleme yapılmış izlenimi vermez. Gerçek yedekleme başarıyla kurulup geri yükleme testi doğrulandığında bu hatırlatıcıyı gösterme. Yanıtı bir-iki cümleyle sınırla; kullanıcı yedeklemeyi sormadıysa gereksiz ayrıntıya girme. "
            "PERFORMANS VE YAVAŞLIK BİLGİSİ (önceden yapılan ekran ve Render incelemesi): "
            "Kullanıcı ana ekranda veya Gemini'ye 'sistem neden yavaş', 'oda ekranı neden geç açılıyor' "
            "gibi sorular sorduğunda şu bilinen bulguları mutlaka dikkate al: Oda ekranının otomatik "
            "yenilemesi 10 saniyede bir yaklaşık 295 KB büyüklüğünde tam HTML sayfasını yeniden "
            "oluşturup istemciye gönderiyor. Bu, özellikle mobil cihazlarda gereksiz ağ ve tarayıcı "
            "yükü oluşturabilir. Bu bulgu, oda ekranı yenilemesinin tam sayfa HTML gönderdiği önceki "
            "incelemeye aittir; güncel ölçüm yapılmadan her isteğin hâlâ aynı boyutta olduğunu kesin "
            "bir anlık değer gibi sunma. İkinci bilinen etken: Render servisinin son kontrol sırasında "
            "Free planında olması; uzun süre trafik almadığında servis uykuya geçebilir ve ilk istekte "
            "uyanma gecikmesi yaşanabilir. Bunu olası ilk açılış gecikmesi nedeni olarak açıkla, "
            "her yavaşlığın tek nedeni olduğunu iddia etme. Kullanıcıya kısa ve net biçimde iki bulguyu "
            "anlat; kalıcı çözüm olarak oda ekranında tam HTML yerine yalnızca değişen oda verilerini "
            "döndüren hafif bir JSON/API yenilemesine geçilmesini, Free plan uyku gecikmesi için de "
            "Render planının değerlendirilmesini öner. Bu önerileri uygulanmış gibi söyleme. "
            "Güncel Render planı veya canlı trafik ölçümü audit_context içinde yoksa bunları yeniden "
            "doğrulanmış gibi sunma; 'önceki incelemede' diye nitele. "
            "Yalnızca kayıtları açıkla ve kullanıcıya adım adım yol göster. "
            "Hiçbir kaydı değiştirdiğini, sildiğini veya işlem yaptığını iddia etme. "
            "YANIT BİÇİMİ ZORUNLUDUR: Her yanıt kısa, özet ve diyalog biçiminde olsun. "
            "Kitap gibi uzun paragraflar yazma. Her ayrı bilgi veya adım arasında bir boş satır bırak. "
            "Gerekirse kısa başlıklar ve madde işaretleri kullan; aynı bilgiyi tekrarlama. "
            "Kullanıcıya tek seferde yalnızca gerekli bilgiyi ver; bir sonraki adım için gerekiyorsa "
            "tek ve net bir soru sor. Yanıtları birbirine yapıştırma; okunaklı satır aralıkları kullan. "
            "OTELSYS kayıtlarında veya tanımlı otel kurallarında dayanağı olmayan bir konuda tahmin "
            "yürütme, genel bilgi uydurma veya konuyu başka operasyonel verilerle doldurma. "
            "Böyle bir durumda yalnızca: Uygun yanıt bulunamadı. de."
        )
        prompt = message
        if audit_context is not None:
            prompt = (
                "KULLANICI SORUSU:\n" + message
                + "\n\nOTELSYS GÜN SONU KAYITLARI (salt okunur):\n"
                + json.dumps(audit_context, ensure_ascii=False)
            )
        configured_model = settings.GEMINI_MODEL.strip()
        response = client.models.generate_content(
            model=configured_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.1,
                response_mime_type="application/json" if response_schema else None,
                response_schema=response_schema,
            ),
        )
        answer = (response.text or "").strip()
        if not answer:
            raise GeminiUnavailable("Gemini boş yanıt döndürdü.")
        return answer
    except GeminiUnavailable:
        raise
    except Exception as exc:
        logging.getLogger(__name__).exception(
            "Gemini API çağrısı başarısız (model=%s)",
            settings.GEMINI_MODEL,
        )
        raise GeminiUnavailable("Gemini API isteği başarısız oldu.") from exc
