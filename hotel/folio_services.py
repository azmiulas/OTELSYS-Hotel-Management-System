"""Safe, append-only allocation of room folio movements to a reservation MASTER."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    FolioMovementTransfer, ManualPosting, NightAuditPosting, Reservation,
    ReservationFolio, ReservationRoomPlan, RoomPayment,
)


@transaction.atomic
def transfer_room_plan_to_master(room_plan, user):
    """Allocate every untransferred movement on one room plan to its shared MASTER."""
    reservation = Reservation.objects.select_for_update().get(pk=room_plan.reservation_id)
    plan = ReservationRoomPlan.objects.select_for_update().get(
        pk=room_plan.pk, reservation=reservation,
    )
    assigned_plan_count = reservation.room_plans.filter(room_id__isnull=False).count()
    if reservation.room_count <= 1 and assigned_plan_count <= 1:
        raise ValidationError("MASTER aktarımı yalnızca çok odalı rezervasyonlarda kullanılabilir.")

    master, _ = ReservationFolio.objects.get_or_create(
        reservation=reservation,
        kind=ReservationFolio.Kind.MASTER,
        defaults={"room_plan": None},
    )
    room_folio, _ = ReservationFolio.objects.get_or_create(
        reservation=reservation,
        room_plan=plan,
        kind=ReservationFolio.Kind.ROOM,
    )

    transfers = []
    payments = RoomPayment.objects.select_for_update().filter(
        reservation=reservation, room_plan=plan,
    )
    manual_postings = ManualPosting.objects.select_for_update().filter(
        reservation=reservation, room_plan=plan,
    )
    audit_postings = NightAuditPosting.objects.select_for_update().filter(
        reservation=reservation, room_plan=plan,
    )
    if reservation.opening_balance_at:
        payments = payments.filter(created_at__gt=reservation.opening_balance_at)
        manual_postings = manual_postings.filter(created_at__gt=reservation.opening_balance_at)
        audit_postings = audit_postings.filter(
            audit__completed_at__gt=reservation.opening_balance_at,
        )

    for payment in payments.order_by("pk"):
        if not FolioMovementTransfer.objects.filter(payment=payment).exists():
            transfers.append(FolioMovementTransfer(
                master_folio=master, source_room_plan=plan, payment=payment,
                amount_try=-payment.total_try, created_by=user,
            ))

    for posting in manual_postings.order_by("pk"):
        if not FolioMovementTransfer.objects.filter(manual_posting=posting).exists():
            transfers.append(FolioMovementTransfer(
                master_folio=master, source_room_plan=plan, manual_posting=posting,
                amount_try=posting.total_try, created_by=user,
            ))

    for posting in audit_postings.order_by("pk"):
        if not FolioMovementTransfer.objects.filter(audit_posting=posting).exists():
            transfers.append(FolioMovementTransfer(
                master_folio=master, source_room_plan=plan, audit_posting=posting,
                amount_try=posting.total_try, created_by=user,
            ))

    if transfers:
        FolioMovementTransfer.objects.bulk_create(transfers)

    room_folio.is_open = False
    room_folio.closed_at = room_folio.closed_at or timezone.now()
    room_folio.save(update_fields=["is_open", "closed_at"])
    return master


def master_folio_balance(folio):
    """Return the signed balance allocated to this MASTER folio."""
    return FolioMovementTransfer.objects.filter(
        master_folio=folio,
    ).aggregate(total=Sum("amount_try"))["total"] or Decimal("0.00")

