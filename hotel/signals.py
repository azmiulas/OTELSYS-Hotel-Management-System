from django.db.models import Max
from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver

from .models import Guest, Reservation, ReservationAdditionalRoom, ReservationFolio, ReservationRoomPlan


def _append_room_plan(reservation, room_id=None, using=None):
    position = (
        ReservationRoomPlan.objects.using(using).filter(reservation=reservation)
        .aggregate(max_position=Max("position"))["max_position"] or 0
    ) + 1
    return ReservationRoomPlan.objects.using(using).create(
        reservation=reservation,
        room_id=room_id,
        position=position,
    )


def _attach_room_to_plan(reservation, room, previous_room=None, using=None):
    room_id = getattr(room, "pk", room)
    previous_room_id = getattr(previous_room, "pk", previous_room)
    plans = ReservationRoomPlan.objects.using(using).filter(reservation=reservation)
    if previous_room_id is not None:
        plan = plans.filter(room_id=previous_room_id).first()
        if plan:
            plan.room_id = room_id
            plan.save(update_fields=["room"])
            Guest.objects.using(using).filter(room_plan=plan).update(room_id=room_id)
            return
    if plans.filter(room_id=room_id).exists():
        return
    plan = plans.filter(room__isnull=True).order_by("position").first()
    if plan:
        plan.room_id = room_id
        plan.save(update_fields=["room"])
    else:
        _append_room_plan(reservation, room_id, using=using)


@receiver(pre_save, sender=Reservation)
def remember_reservation_room_plan_state(sender, instance, raw=False, using=None, **kwargs):
    if raw or not instance.pk:
        instance._room_plan_previous_state = None
        return
    instance._room_plan_previous_state = (
        sender.objects.using(using).filter(pk=instance.pk).values("room_id", "room_count").first()
    )


@receiver(post_save, sender=Reservation)
def create_or_update_reservation_room_plans(sender, instance, created, raw=False, using=None, **kwargs):
    if raw:
        return
    plans = ReservationRoomPlan.objects.using(using).filter(reservation=instance)
    if created:
        plan_count = max(1, instance.room_count, instance.assigned_room_count)
        assigned_room_ids = []
        if instance.room_id:
            assigned_room_ids.append(instance.room_id)
        assigned_room_ids.extend(
            instance.additional_room_assignments.using(using)
            .order_by("pk")
            .values_list("room_id", flat=True)
        )
        for position in range(1, plan_count + 1):
            room_id = assigned_room_ids[position - 1] if position <= len(assigned_room_ids) else None
            ReservationRoomPlan.objects.using(using).create(
                reservation_id=instance.pk,
                room_id=room_id,
                position=position,
                planned_guest_count=instance.guest_count if plan_count == 1 else None,
            )
        # Every reservation gets its own empty MASTER immediately. It is not
        # tied to a room plan and receives no room movements until manual transfer.
        ReservationFolio.objects.using(using).get_or_create(
            reservation_id=instance.pk,
            kind=ReservationFolio.Kind.MASTER,
            defaults={"room_plan": None, "agency": instance.agency},
        )
        return

    previous_state = getattr(instance, "_room_plan_previous_state", None)
    if previous_state and previous_state["room_id"] != instance.room_id:
        _attach_room_to_plan(
            instance, instance.room_id, previous_room=previous_state["room_id"], using=using,
        )
    if instance.room_count == 1:
        single_room_plan = plans.filter(position=1).first()
        if single_room_plan and single_room_plan.planned_guest_count != instance.guest_count:
            single_room_plan.planned_guest_count = instance.guest_count
            single_room_plan.save(update_fields=["planned_guest_count"])
    required_count = max(1, instance.room_count, instance.assigned_room_count)
    for surplus_plan in plans.filter(position__gt=required_count):
        if (
            surplus_plan.room_id is None
            and surplus_plan.planned_guest_count == 0
            and not surplus_plan.guests.exists()
            and not surplus_plan.guest_drafts.exists()
            and not surplus_plan.payments.exists()
            and not surplus_plan.manual_postings.exists()
            and not surplus_plan.audit_postings.exists()
        ):
            surplus_plan.delete()
    existing_count = plans.count()
    for position in range(existing_count + 1, required_count + 1):
        ReservationRoomPlan.objects.using(using).create(
            reservation_id=instance.pk,
            room_id=None,
            position=position,
        )


@receiver(post_save, sender=ReservationAdditionalRoom)
def assign_additional_room_plan(sender, instance, created, raw=False, using=None, **kwargs):
    if raw:
        return
    previous_room_id = getattr(instance, "_room_plan_previous_room_id", None)
    if created:
        _attach_room_to_plan(instance.reservation, instance.room, using=using)
    elif previous_room_id != instance.room_id:
        _attach_room_to_plan(
            instance.reservation, instance.room, previous_room=previous_room_id, using=using,
        )


@receiver(pre_save, sender=ReservationAdditionalRoom)
def remember_additional_room_plan_state(sender, instance, raw=False, using=None, **kwargs):
    if raw or not instance.pk:
        instance._room_plan_previous_room_id = None
        return
    instance._room_plan_previous_room_id = (
        sender.objects.using(using).filter(pk=instance.pk).values_list("room_id", flat=True).first()
    )


@receiver(pre_delete, sender=ReservationAdditionalRoom)
def unassign_additional_room_plan(sender, instance, using=None, **kwargs):
    ReservationRoomPlan.objects.using(using).filter(
        reservation_id=instance.reservation_id,
        room_id=instance.room_id,
    ).update(room=None)


@receiver(post_save, sender=Guest)
def assign_guest_to_room_plan(sender, instance, raw=False, using=None, **kwargs):
    if raw or instance.room_plan_id:
        return
    plans = ReservationRoomPlan.objects.using(using).filter(
        reservation_id=instance.reservation_id,
    )
    if instance.room_id:
        plan = plans.filter(room_id=instance.room_id).first()
    elif Reservation.objects.using(using).filter(
        pk=instance.reservation_id, room_count=1,
    ).exists():
        plan = plans.first() if plans.count() == 1 else None
    else:
        plan = None
    if plan:
        sender.objects.using(using).filter(pk=instance.pk).update(room_plan_id=plan.pk)
