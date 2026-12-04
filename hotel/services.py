from django.utils import timezone

from .models import Reservation


def reservation_is_active(reservation, today=None):
    today = today or timezone.localdate()
    if reservation.status == Reservation.Status.CHECKED_IN:
        return True
    if reservation.status in (Reservation.Status.CHECKED_OUT, Reservation.Status.CANCELLED):
        return False
    return reservation.check_out is None or reservation.check_out >= today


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
