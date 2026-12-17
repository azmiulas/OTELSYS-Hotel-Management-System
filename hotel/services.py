from django.utils.translation import gettext as _

from .models import Reservation
from .night_audit import current_business_day


def check_in_cancellation_error(reservation, today):
    if reservation.status != Reservation.Status.CHECKED_IN:
        return _("Check-in iptali yalnızca check-in yapılmış rezervasyonlarda kullanılabilir.")
    if reservation.checked_in_on is None:
        return _("Check-in işlem tarihi bilinmediği için iptal yapılamaz.")
    if reservation.checked_in_on != today:
        return _("Check-in yalnızca giriş yapılan gün iptal edilebilir.")
    # Payments block cancellation only for single-room reservations.
    # In multi-room stays, room-plan cancellation must remain independent.
    if reservation.room_count == 1 and reservation.payments.exists():
        return _("Ödemesi bulunan rezervasyonun check-in işlemi iptal edilemez.")
    return ""


def reservation_is_active(reservation, today=None):
    today = today or current_business_day().date
    if reservation.status == Reservation.Status.CHECKED_IN:
        return True
    if reservation.status in (Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED):
        return False
    return reservation.check_in <= today and (reservation.check_out is None or reservation.check_out >= today)


def room_reservation_for_today(reservations, today=None):
    active = [reservation for reservation in reservations if reservation_is_active(reservation, today)]
    if not active:
        return None
    active.sort(
        key=lambda reservation: (
            reservation.status == Reservation.Status.CHECKED_IN,
            reservation.pk,
        ),
        reverse=True,
    )
    return active[0]
