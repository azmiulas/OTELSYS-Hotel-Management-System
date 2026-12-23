"""Safe, append-only allocation of room folio movements to a reservation MASTER."""
from decimal import Decimal
from functools import wraps

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from management.tenant import get_current_database

from .models import (
    FolioMovementTransfer, ManualPosting, NightAuditPosting, Reservation,
    ReservationFolio, ReservationRoomPlan, RoomPayment,
)


def master_folio_balance(folio):
    """Return the signed balance allocated to this MASTER folio."""
    return FolioMovementTransfer.objects.filter(
        master_folio=folio,
    ).aggregate(total=Sum("amount_try"))["total"] or Decimal("0.00")

def tenant_atomic(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        with transaction.atomic(using=get_current_database()):
            return func(*args, **kwargs)
    return wrapped


@tenant_atomic
def transfer_selected_movements_to_master(
    reservation, payments, manual_postings, audit_postings, user,
):
    """Append selected room movements to MASTER without changing their source rows."""
    locked_reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
    if (
        locked_reservation.room_count <= 1
        and locked_reservation.room_plans.filter(room_id__isnull=False).count() <= 1
    ):
        raise ValidationError("Tek odalı rezervasyonda MASTER transferi yapılamaz.")
    source_plan_ids = {
        item.room_plan_id
        for item in [*payments, *manual_postings, *audit_postings]
    }
    if len(source_plan_ids) != 1 or None in source_plan_ids:
        raise ValidationError("MASTER aktarımı için aynı oda folyosundan hareket seçilmelidir.")

    source_plan = ReservationRoomPlan.objects.select_for_update().get(
        pk=next(iter(source_plan_ids)), reservation=locked_reservation,
    )
    master, _ = ReservationFolio.objects.get_or_create(
        reservation=locked_reservation,
        kind=ReservationFolio.Kind.MASTER,
        defaults={"room_plan": None},
    )

    for payment in payments:
        locked = RoomPayment.objects.select_for_update().get(
            pk=payment.pk, reservation=locked_reservation, room_plan=source_plan,
        )
        if locked_reservation.opening_balance_at and locked.created_at <= locked_reservation.opening_balance_at:
            raise ValidationError("Açılış bakiyesi tarihindeki veya öncesindeki ödeme MASTER'a aktarılamaz.")
        if FolioMovementTransfer.objects.filter(payment=locked).exists():
            raise ValidationError("Seçilen ödeme daha önce MASTER'a aktarılmış.")
        FolioMovementTransfer.objects.create(
            master_folio=master, source_room_plan=source_plan, payment=locked,
            amount_try=-locked.total_try, created_by=user,
        )

    for posting in manual_postings:
        locked = ManualPosting.objects.select_for_update().get(
            pk=posting.pk, reservation=locked_reservation, room_plan=source_plan,
        )
        if locked_reservation.opening_balance_at and locked.created_at <= locked_reservation.opening_balance_at:
            raise ValidationError("Açılış bakiyesi tarihindeki veya öncesindeki posting MASTER'a aktarılamaz.")
        if FolioMovementTransfer.objects.filter(manual_posting=locked).exists():
            raise ValidationError("Seçilen posting daha önce MASTER'a aktarılmış.")
        FolioMovementTransfer.objects.create(
            master_folio=master, source_room_plan=source_plan, manual_posting=locked,
            amount_try=locked.total_try, created_by=user,
        )

    for posting in audit_postings:
        locked = NightAuditPosting.objects.select_for_update().select_related("audit").get(
            pk=posting.pk, reservation=locked_reservation, room_plan=source_plan,
        )
        if (
            locked_reservation.opening_balance_at
            and locked.audit.completed_at <= locked_reservation.opening_balance_at
        ):
            raise ValidationError("Açılış bakiyesi tarihindeki veya öncesindeki gece postingi MASTER'a aktarılamaz.")
        if FolioMovementTransfer.objects.filter(audit_posting=locked).exists():
            raise ValidationError("Seçilen gece postingi daha önce MASTER'a aktarılmış.")
        FolioMovementTransfer.objects.create(
            master_folio=master, source_room_plan=source_plan, audit_posting=locked,
            amount_try=locked.total_try, created_by=user,
        )

    return master
