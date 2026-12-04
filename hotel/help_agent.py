import re
import unicodedata
import uuid
from datetime import date
from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Reservation, ReservationNightlyRate, Room
from .night_audit import lock_business_day
from .room_inventory import (
    ACTIVE_STATUSES, ROOM_TYPE_RANKS, availability_options, room_available_for_stay, tariff_schedule,
    tariff_total,
)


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


def _parse_dates(text):
    values = re.findall(r"\b\d{2}\.\d{2}\.\d{4}\b|\b\d{4}-\d{2}-\d{2}\b", text)
    if len(values) < 2:
        return None
    try:
        parsed = [
            date.fromisoformat(value) if "-" in value else datetime.strptime(value, "%d.%m.%Y").date()
            for value in values[:2]
        ]
    except ValueError:
        return None
    return parsed if 0 < (parsed[1] - parsed[0]).days <= 365 else None


def _availability_reply(room_type, check_in, check_out, *, ignore_reservation_id=None):
    general_check = room_type.upper() == "ALL"
    requested_type = "ECO" if general_check else room_type
    result = availability_options(
        requested_type,
        check_in,
        check_out,
        ignore_reservation_id=ignore_reservation_id,
    )
    dates = f"{check_in:%d.%m.%Y}–{check_out:%d.%m.%Y}"
    if general_check:
        reply = f"{dates} otel kısa kontrolü:"
        for option in result["options"]:
            room_types = "/".join(option["compatible_types"])
            reply += (
                f" {room_types}: {option['available_count']} oda müsait"
                f" ({', '.join(option['room_numbers'])});"
            )
        if not result["options"]:
            reply += " hiçbir tipte tüm tarihler için müsait oda yok."
        if result["shortages_by_day"]:
            shortage_items = []
            for item in result["shortages_by_day"]:
                values = ", ".join(
                    f"{room_type} {count} oda" for room_type, count in item["shortages"].items()
                )
                shortage_items.append(f"{item['date']:%d.%m.%Y}: {values}")
            reply += " Garantili, atanmamış taleplerde açık: " + "; ".join(shortage_items) + "."
        else:
            reply += " Garantili, atanmamış taleplerde kapasite açığı görünmüyor."
        if result["tentative_bookings"]:
            reply += " Ön ödemesiz atanmamış (garantisiz) kayıtlar: " + ", ".join(
                f"#{item['reservation_id']} {item['room_type']} ({item['guest_name']})"
                for item in result["tentative_bookings"]
            ) + "; gelmeme ihtimalleri var ve garanti kapasiteden düşülmedi."
        return reply, result

    same_rank = next((option for option in result["options"] if option["is_same_rank"]), None)
    if same_rank:
        reply = (
            f"{dates}: {room_type} / eşdeğer ECO-STD için tüm konaklama boyunca "
            f"{same_rank['available_count']} oda müsait ({', '.join(same_rank['room_numbers'])})."
        )
    else:
        reply = f"{dates}: {room_type} ve eşdeğer ECO-STD için tüm gece müsait oda yok; kısa oluşuyor."

    upgrades = [option for option in result["options"] if not option["is_same_rank"]]
    if upgrades:
        parts = []
        for option in upgrades:
            if option["upgrade_difference"] is None:
                difference = "tarife eksik, fiyat farkı hesaplanamadı"
            elif option["upgrade_difference"] > 0:
                difference = (
                    f"{option['upgrade_difference']:.2f} TL toplam fark; "
                    "ücretli upgrade veya ücretsiz upgrade için onayınızı sorun"
                )
            else:
                difference = "tarife farkı yok"
            parts.append(
                f"{option['room_type']}: {option['available_count']} oda "
                f"({', '.join(option['room_numbers'])}), {difference}"
            )
        reply += " Üst oda seçenekleri: " + "; ".join(parts) + "."

    if result["shortages_by_day"]:
        shortages = []
        for item in result["shortages_by_day"]:
            room_shortage = ", ".join(
                f"{room_type} {count} oda" for room_type, count in item["shortages"].items()
            )
            shortages.append(f"{item['date']:%d.%m.%Y}: {room_shortage}")
        reply += " Garantili, oda atanmamış taleplerde mevcut açık: " + "; ".join(shortages) + "."

    if result["tentative_bookings"]:
        bookings = ", ".join(
            f"#{item['reservation_id']} {item['guest_name']} ({item['room_type']}, ön ödemesiz)"
            for item in result["tentative_bookings"]
        )
        reply += (
            f" Bilgi: çakışan oda atanmamış ön ödemesiz kayıtlar garanti kapasiteden düşülmedi "
            f"ve gelmeme riski var: {bookings}."
        )
    else:
        reply += " Bu aralıkta çakışan ön ödemesiz, oda atanmamış kayıt yok."
    return reply, result


def _room_move_request(reservation, text, session):
    if reservation.room_count != 1:
        return "İlk sürümde yalnızca tek odalı rezervasyonlarda oda atama/değiştirme yapılabilir. Çok odalı rezervasyonları ayrı ayrı planlayın."
    target_match = re.search(
        r"\boda\s+(?:(?:no|numara(?:si)?)\s*)?(\d{1,3}[a-z]?)\b",
        text,
    )
    if not target_match:
        reply, _result = _availability_reply(
            reservation.room_type,
            reservation.check_in,
            reservation.check_out,
            ignore_reservation_id=reservation.pk,
        )
        return (
            f"Rezervasyon {reservation.reservation_id} için mevcut oda: "
            f"{reservation.room.number if reservation.room else 'atanmamış'}. {reply} "
            "Bir oda seçip “Rezervasyon 1001 oda 100A yap” şeklinde belirtin."
        )

    target = Room.objects.filter(number__iexact=target_match.group(1)).first()
    if target is None:
        return f"{target_match.group(1)} numaralı odayı bulamadım."
    requested_rank = ROOM_TYPE_RANKS.get(reservation.room_type.upper(), 0)
    target_rank = ROOM_TYPE_RANKS.get(target.room_type.upper(), 0)
    if target_rank < requested_rank:
        return "Bu öneri daha düşük oda tipine geçiş olur; ilk sürümde yalnızca eşdeğer veya üst oda öneriyorum."
    if not room_available_for_stay(
        target,
        reservation.check_in,
        reservation.check_out,
        ignore_reservation_id=reservation.pk,
    ):
        return f"Oda {target.number} bu konaklamanın tüm tarihleri için müsait değil veya garantili talebe ayrılmış."

    source_total = tariff_total(reservation.room_type, reservation.check_in, reservation.check_out)
    target_total = tariff_total(target.room_type, reservation.check_in, reservation.check_out)
    difference = target_total - source_total if source_total is not None and target_total is not None else None
    rates = tariff_schedule(target.room_type, reservation.check_in, reservation.check_out)
    session["help_agent_pending"] = _pending_action(
        "room_assignment",
        reservation_id=reservation.pk,
        reservation_number=reservation.reservation_id,
        expected_room_id=reservation.room_id,
        expected_status=reservation.status,
        expected_room_count=reservation.room_count,
        expected_room_type=reservation.room_type,
        expected_check_in=reservation.check_in.isoformat(),
        expected_check_out=reservation.check_out.isoformat(),
        target_room_id=target.pk,
        target_room_number=target.number,
        target_room_type=target.room_type,
        price_difference=str(difference) if difference is not None else None,
        requires_upgrade_decision=difference is not None and difference > 0,
        paid_rates=[
            {"service_date": row["service_date"].isoformat(), "amount": str(row["amount"])}
            for row in rates
        ] if rates else None,
    )
    if difference is None:
        return (
            f"Oda {target.number} tüm tarihler için müsait. Tarife farkı hesaplanamadı; "
            "oda atamasını mevcut fiyatı koruyarak onaylıyor musunuz?"
        )
    if difference > 0:
        return (
            f"Oda {target.number} ({target.room_type}) uygun. Toplam tarife farkı "
            f"{difference:.2f} TL. Ücretli yükseltme mi, ücretsiz upgrade mi uygulayayım?"
        )
    return f"Oda {target.number} tüm tarihler için müsait. Oda değişikliğini onaylıyor musunuz?"


def process_message(message, session):
    text = normalize_message(message)
    dates = _parse_dates(text)
    requested_type = next(
        (room_type for room_type in ROOM_TYPE_RANKS if re.search(rf"\b{room_type.lower()}\b", text)),
        None,
    )
    if dates and re.search(
        r"\b(musait|musaitlik|doluluk|short|kisa|acik|kapasite|oda bul|blokaj)\b", text
    ):
        reply, _result = _availability_reply(requested_type or "ALL", *dates)
        return reply
    if re.search(r"\b(musait|musaitlik|doluluk|short|kisa|kapasite|blokaj)\b", text):
        return "Müsaitlik/kısa kontrolü için oda tipiyle birlikte giriş ve çıkış tarihlerini yazın; ör. “STD müsaitlik 10.01.2027 12.01.2027” veya tüm tipleri kontrol edin."

    room_match = re.search(
        r"\boda(?:\s+(?:no|numara(?:si)?))?\s*[:#]?\s*([a-z0-9-]{1,10})\b",
        text,
    )
    reservation_match = re.search(
        r"\brezervasyon(?:\s+(?:no|numara(?:si)?))?\s*[:#]?\s*([a-z0-9-]{1,30})\b",
        text,
    )

    if reservation_match:
        reservation_number = reservation_match.group(1)
        reservation = Reservation.objects.select_related("room").filter(
            reservation_id__iexact=reservation_number
        ).first()
        if reservation is not None and re.search(
            r"\b(oda(?:si(?:ni)?)? degis|oda ata|oda degisikligi|oda \d{1,3}[a-z]? yap)\b",
            text,
        ):
            return _room_move_request(reservation, text, session)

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
            if reservation.room is None:
                return "Check-out öncesinde bu ön rezervasyona müsait bir oda atayın."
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
            f"Oda {reservation.room.number if reservation.room else 'atanmamış'}, {reservation.get_status_display()}, "
            f"{reservation.check_in:%d.%m.%Y}–{reservation.check_out:%d.%m.%Y}. "
            + (
                "Ön ödeme var; garanti kabul ediliyor."
                if reservation.payments.filter(total_try__gt=0).exists()
                else "Ön ödeme yok; garanti değil, gelmeme riski var."
            )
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
        "Oda durumu için “Oda 100A'yı temiz yap”, müsaitlik için "
        "“STD müsaitlik 10.01.2027 12.01.2027”, rezervasyon bilgisi için "
        "“Rezervasyon 1001”, oda değiştirmek için “Rezervasyon 1001 oda değiştir” "
        "veya çıkış için “Rezervasyon 1001 check-out yap” yazın. Değişiklikten önce onay istenir."
    )


def confirm_pending_action(pending, decision="confirm"):
    with transaction.atomic():
        if pending["kind"] == "pre_reservation":
            lock_business_day()
            check_in = date.fromisoformat(pending["check_in"])
            check_out = date.fromisoformat(pending["check_out"])
            current_rates = tariff_schedule(pending["room_type"], check_in, check_out)
            submitted_rates = pending["nightly_rates"]
            if not current_rates or [
                {"service_date": row["service_date"].isoformat(), "amount": str(row["amount"])}
                for row in current_rates
            ] != submitted_rates:
                return "Sezon tarifesi değişmiş; ön rezervasyon oluşturulmadı. Lütfen yeniden kontrol edin."
            existing_ids = Reservation.objects.values_list("reservation_id", flat=True)
            numeric_ids = [int(value) for value in existing_ids if value.isdigit()]
            reservation = Reservation.objects.create(
                reservation_id=str(max(numeric_ids, default=999) + 1),
                guest_first_name=pending["guest_first_name"],
                guest_last_name=pending["guest_last_name"],
                phone=pending["phone"],
                email=pending["email"],
                room=None,
                room_type=pending["room_type"],
                room_count=pending["room_count"],
                guest_count=pending["guest_count"],
                children_count=pending["children_count"],
                board=pending["board"],
                price=current_rates[0]["amount"],
                currency="TRY",
                check_in=check_in,
                check_out=check_out,
                status=Reservation.Status.RESERVED,
            )
            ReservationNightlyRate.objects.bulk_create([
                ReservationNightlyRate(
                    reservation=reservation,
                    service_date=row["service_date"],
                    amount=row["amount"],
                )
                for row in current_rates
            ])
            return (
                f"Ön rezervasyon #{reservation.reservation_id} oluşturuldu, oda henüz atanmadı. "
                "Ön ödeme alınana kadar garanti değildir ve müsaitlik hesabında bekleyen talep olarak görünür."
            )

        if pending["kind"] == "room_assignment":
            lock_business_day()
            Room.objects.select_for_update().order_by("pk").first()
            reservation_snapshot = Reservation.objects.filter(
                pk=pending["reservation_id"]
            ).only("room_id").first()
            if reservation_snapshot is None:
                return "Rezervasyon artık bulunamadı; işlem yapılmadı."
            room_ids = {pending["target_room_id"], reservation_snapshot.room_id}
            list(Room.objects.select_for_update().filter(pk__in=room_ids).order_by("pk"))
            reservation = Reservation.objects.select_for_update().get(pk=pending["reservation_id"])
            target_room = Room.objects.get(pk=pending["target_room_id"])
            if reservation.room_id != pending["expected_room_id"]:
                return "Rezervasyona başka bir oda atanmış; müsaitliği yeniden kontrol edin."
            if reservation.room_count != pending["expected_room_count"]:
                return "Rezervasyon oda sayısı değişmiş; oda ataması yeniden değerlendirilmelidir."
            if (
                reservation.status != pending["expected_status"]
                or reservation.room_type != pending["expected_room_type"]
                or reservation.check_in.isoformat() != pending["expected_check_in"]
                or reservation.check_out.isoformat() != pending["expected_check_out"]
            ):
                return "Rezervasyon bilgileri bu sırada değişmiş; oda ve fiyat teklifini yeniden kontrol edin."
            if reservation.status not in ACTIVE_STATUSES:
                return "İptal edilmiş veya tamamlanmış rezervasyona oda atanamaz."
            if not room_available_for_stay(
                target_room,
                reservation.check_in,
                reservation.check_out,
                ignore_reservation_id=reservation.pk,
            ):
                return "Hedef oda artık tüm tarihler için müsait değil; başka bir oda seçin."

            difference = (
                Decimal(pending["price_difference"])
                if pending.get("price_difference") is not None else None
            )
            if difference is not None and difference > 0:
                if decision not in ("confirm_paid", "confirm_free"):
                    return "Ücretli veya ücretsiz upgrade seçin; oda değişikliği yapılmadı."
                if decision == "confirm_paid":
                    check_in, check_out = reservation.check_in, reservation.check_out
                    current_rates = tariff_schedule(target_room.room_type, check_in, check_out)
                    submitted_rates = pending.get("paid_rates")
                    if not current_rates or [
                        {"service_date": row["service_date"].isoformat(), "amount": str(row["amount"])}
                        for row in current_rates
                    ] != submitted_rates:
                        return "Üst oda tarifesi değişmiş; fiyat farkını yeniden kontrol edin."
                    for row in current_rates:
                        ReservationNightlyRate.objects.update_or_create(
                            reservation=reservation,
                            service_date=row["service_date"],
                            defaults={"amount": row["amount"]},
                        )
                    reservation.price = current_rates[0]["amount"]
            elif decision == "confirm_free" and difference is not None:
                pass
            elif decision not in ("confirm", "confirm_paid"):
                return "Oda değişikliği onayı geçersiz; işlem yapılmadı."

            reservation.room = target_room
            reservation.room_type = target_room.room_type
            reservation.save(update_fields=["room", "room_type", "price"])
            if difference is not None and difference > 0:
                if decision == "confirm_paid":
                    return (
                        f"Oda değiştirildi: {target_room.number}. "
                        f"{difference:.2f} TL'lik ücretli yükseltme, gecelik tarifelere uygulandı."
                    )
                return (
                    f"Oda değiştirildi: {target_room.number}. Ücretsiz upgrade yapıldı; "
                    "önceki gecelik fiyatlar korundu."
                )
            return f"Rezervasyona Oda {target_room.number} atandı."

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
