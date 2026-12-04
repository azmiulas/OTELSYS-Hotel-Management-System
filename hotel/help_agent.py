import re
import unicodedata
import uuid

from django.db import transaction
from django.utils import timezone

from .models import Reservation, Room
from .night_audit import lock_business_day


HISTORY_LIMIT = 20

def normalize_message(message):
    message = message.lower().translate(str.maketrans({"ı": "i", "İ": "i"}))
    return "".join(
        character for character in unicodedata.normalize("NFKD", message)
        if not unicodedata.combining(character)
    )


def add_message(history, role, content, *, link_url=None, link_text=None):
    history.append({
        "role": role,
        "content": content,
        "link_url": link_url,
        "link_text": link_text,
    })
    return history[-HISTORY_LIMIT:]


def _pending_action(kind, **values):
    return {"token": uuid.uuid4().hex, "kind": kind, **values}


def process_message(message, session):
    text = normalize_message(message)
    room_match = re.search(
        r"\boda(?:\s+(?:no|numara(?:si)?))?\s*[:#]?\s*([a-z0-9-]{1,10})\b",
        text,
    )
    reservation_match = re.search(
        r"\brezervasyon(?:\s+(?:no|numara(?:si)?))?\s*[:#]?\s*([a-z0-9-]{1,30})\b",
        text,
    )

    if room_match:
        room_number = room_match.group(1)
        room = Room.objects.filter(number__iexact=room_number).first()
        if room is None:
            return f"{room_number} numaralı odayı bulamadım. Oda numarasını kontrol edin."

        if re.search(r"\b(temizle|temiz yap|temize al|clean)\b", text):
            status, label = Room.HousekeepingStatus.CLEAN, "Temiz"
        elif re.search(r"\b(kirli yap|kirlet|dirty)\b", text):
            status, label = Room.HousekeepingStatus.DIRTY, "Kirli"
        elif re.search(r"\bdnd\b", text):
            status, label = Room.HousekeepingStatus.DND, "DND"
        else:
            return (
                f"Oda {room.number}: {room.get_housekeeping_status_display()}. "
                "Durumu değiştirmek için “Oda 100A'yı temiz yap” gibi yazın."
            )

        if room.housekeeping_status == status:
            return f"Oda {room.number} zaten {label}."
        session["help_agent_pending"] = _pending_action(
            "room_status",
            room_id=room.pk,
            room_number=room.number,
            expected_status=room.housekeeping_status,
            new_status=status,
            new_status_label=label,
        )
        return f"Oda {room.number} durumunu {label} yapmamı onaylıyor musunuz?"

    if reservation_match:
        reservation_number = reservation_match.group(1)
        reservation = Reservation.objects.select_related("room").filter(
            reservation_id__iexact=reservation_number
        ).first()
        if reservation is None:
            return f"{reservation_number} numaralı rezervasyonu bulamadım."

        if re.search(r"\b(check\s*-?\s*out|checkout|cikis yap)\b", text):
            if reservation.status != Reservation.Status.CHECKED_IN:
                return "Check-out yalnızca check-in yapılmış rezervasyonlarda mümkündür."
            session["help_agent_pending"] = _pending_action(
                "reservation_checkout",
                reservation_id=reservation.pk,
                reservation_number=reservation.reservation_id,
                guest_name=reservation.guest_name,
                room_number=reservation.room.number,
                expected_status=reservation.status,
            )
            return (
                f"{reservation.reservation_id} numaralı {reservation.guest_name} misafirini "
                f"{reservation.room.number} numaralı odadan check-out yapmamı onaylıyor musunuz? "
                "Check-out sonrası oda Kirli işaretlenecek."
            )

        return (
            f"Rezervasyon {reservation.reservation_id}: {reservation.guest_name}, "
            f"Oda {reservation.room.number}, {reservation.get_status_display()}, "
            f"{reservation.check_in:%d.%m.%Y}–{reservation.check_out:%d.%m.%Y}."
        )

    if "check-in" in text or "checkin" in text:
        return (
            "Check-in için misafir kimlik bilgileri gerekir. Rezervasyonu açıp mevcut "
            "Check-in formunu kullanın; bu prototip misafir kaydı oluşturmuyor."
        )

    if "kirli oda" in text or "kirli odalar" in text:
        rooms = list(Room.objects.filter(
            housekeeping_status=Room.HousekeepingStatus.DIRTY
        ).values_list("number", flat=True))
        return f"Kirli odalar: {', '.join(rooms)}." if rooms else "Kirli oda yok."

    return (
        "Bu Yardım prototipi anahtarsız ve sınırlı komutlarla çalışıyor. "
        "Oda durumu için “Oda 100A'yı temiz yap”, rezervasyon bilgisi için "
        "“Rezervasyon 1001” veya çıkış için “Rezervasyon 1001 check-out yap” yazın. "
        "Her değişiklikten önce onay istenir."
    )


def confirm_pending_action(pending):
    with transaction.atomic():
        if pending["kind"] == "room_status":
            room = Room.objects.select_for_update().filter(pk=pending["room_id"]).first()
            if room is None:
                return "Oda artık bulunamadı; işlem yapılmadı."
            if room.housekeeping_status != pending["expected_status"]:
                return "Oda durumu bu sırada değişmiş. Güncel durumu kontrol edip yeniden deneyin."
            room.housekeeping_status = pending["new_status"]
            room.housekeeping_updated_at = timezone.now()
            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            return f"Oda {room.number} {pending['new_status_label']} olarak güncellendi."

        if pending["kind"] == "reservation_checkout":
            lock_business_day()
            reservation = Reservation.objects.filter(
                pk=pending["reservation_id"]
            ).only("room_id").first()
            if reservation is None:
                return "Rezervasyon artık bulunamadı; işlem yapılmadı."
            room = Room.objects.select_for_update().get(pk=reservation.room_id)
            reservation = Reservation.objects.select_for_update().get(pk=pending["reservation_id"])
            if reservation.room_id != room.pk:
                return "Rezervasyonun odası bu sırada değişmiş. Yeniden kontrol edin."
            if reservation.status != pending["expected_status"]:
                return "Rezervasyon durumu bu sırada değişmiş. Yeniden kontrol edin."
            if reservation.status != Reservation.Status.CHECKED_IN:
                return "Check-out yalnızca check-in yapılmış rezervasyonlarda mümkündür."
            if reservation.guest_count > reservation.guests.count() and not reservation.no_show:
                return "Misafir kayıtları tamamlanmadan check-out yapılamaz."
            reservation.status = Reservation.Status.CHECKED_OUT
            reservation.checked_out_at = timezone.now()
            reservation.save(update_fields=["status", "checked_out_at"])
            room.housekeeping_status = Room.HousekeepingStatus.DIRTY
            room.housekeeping_updated_at = timezone.now()
            room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
            return (
                f"Rezervasyon {reservation.reservation_id} check-out yapıldı; "
                f"Oda {room.number} Kirli olarak işaretlendi."
            )

    return "Onay bekleyen işlem geçerli değil."
