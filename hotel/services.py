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
    return ""


def room_plan_check_in_cancellation_error(room_plan, today):
    if room_plan is None or room_plan.room_id is None:
        return _("Oda planı bulunamadı veya odaya atanmamış.")
    if room_plan.effective_status != Reservation.Status.CHECKED_IN:
        return _("Check-in iptali yalnızca check-in yapılmış odalarda kullanılabilir.")
    if room_plan.checked_in_on is None:
        return _("Check-in işlem tarihi bilinmediği için iptal yapılamaz.")
    if room_plan.checked_in_on != today:
        return _("Check-in yalnızca giriş yapılan gün iptal edilebilir.")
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


# Shared identity fields are mirrored between the customer master and stay
# records. A checked-out guest remains an immutable historical snapshot.
CUSTOMER_GUEST_SYNC_FIELDS = (
    "first_name", "last_name", "nationality", "turkish_identity_number",
    "document_number", "document_type", "title", "birth_date", "marital_status",
    "gender", "residence_address", "birthplace", "registry_province", "registry_district",
)


def sync_customer_to_active_guests(customer, today=None):
    """Refresh linked current/future stay snapshots, never checked-out history."""
    from django.db.models import Q
    from .models import Guest

    today = today or current_business_day().date
    values = {field: getattr(customer, field) for field in CUSTOMER_GUEST_SYNC_FIELDS}
    values.update({
        "vehicle_plate": customer.vehicle_plate,
        "citizenship": (
            Guest.Citizenship.TURKISH if customer.nationality == "TC"
            else Guest.Citizenship.FOREIGN
        ),
    })
    return Guest.objects.filter(
        customer=customer,
        checked_out_at__isnull=True,
    ).filter(
        Q(check_out_date__isnull=True) | Q(check_out_date__gte=today)
    ).update(**values)


def sync_guest_to_customer(guest, customer=None):
    """Copy a guest's identity snapshot to its linked customer master."""
    from .models import Customer

    customer = customer or guest.customer
    if customer is None:
        customer = Customer()
    for field in CUSTOMER_GUEST_SYNC_FIELDS:
        setattr(customer, field, getattr(guest, field))
    customer.vehicle_plate = guest.vehicle_plate or ""
    customer.save()
    guest.customer = customer
    if guest.pk:
        guest.save(update_fields=["customer"])
    return customer
