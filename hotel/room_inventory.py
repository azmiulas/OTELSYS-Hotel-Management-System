from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Exists, OuterRef, Q

from .models import Reservation, ReservationAdditionalRoom, ReservationRoomPlan, Room, RoomDateLock, RoomPayment, RoomTypeRate, WorkOrder


ROOM_TYPE_PROFILES = {
    "ECO": {"name": "Ekonomik", "capacity": 2, "beds": "1 büyük yatak", "description": "2 kişi; tek büyük yatak."},
    "STD": {"name": "Standart French Bed", "capacity": 2, "beds": "1 French Bed (büyük yatak)", "description": "2 kişi; 1 büyük yatak."},
    "TWN": {"name": "Twin", "capacity": 2, "beds": "2 ayrı tek kişilik yatak", "description": "2 kişi; ayrı yataklar."},
    "STUDIO": {"name": "Studio", "capacity": 4, "beds": "1 büyük yatak + 1 sofa + 1 ek yatak", "description": "4 kişi; sofa 1 çocuk için uygundur, aile konaklamasına uygun."},
    "SUIT": {"name": "Suit", "capacity": 5, "beds": "1 büyük yatak + 2 ayrı tek kişilik yatak + 1 sofa", "description": "5 kişi; aile konaklamasına uygun."},
    "PENTHOUSE": {"name": "Penthouse", "capacity": 3, "beds": "1 büyük yatak + salonda 1 koltuk", "description": "3 kişi; deniz manzaralı."},
}

ROOM_TYPE_RANKS = {
    "ECO": 0,
    "STD": 0,
    "TWN": 1,
    "SUIT": 2,
    "STUDIO": 3,
    "QUAD": 4,
    "PENTHOUSE": 5,
}

ACTIVE_STATUSES = (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN)


def _nights(check_in, check_out):
    day = check_in
    while day < check_out:
        yield day
        day += timedelta(days=1)


def _overlapping_reservations(start, end):
    return Reservation.objects.filter(
        check_in__lt=end,
        check_out__gt=start,
        status__in=ACTIVE_STATUSES,
    )


def _room_unavailable(room, service_date, *, ignore_reservation_id=None):
    if RoomDateLock.objects.filter(room=room, date=service_date).exists():
        return True
    if WorkOrder.objects.filter(room=room, completed=False, start_date__lte=service_date, end_date__gte=service_date).exists():
        return True
    reservations = Reservation.objects.filter(
        Q(room=room) | Q(additional_room_assignments__room=room),
        check_in__lte=service_date,
        check_out__gt=service_date,
        status__in=ACTIVE_STATUSES,
    ).distinct()
    if ignore_reservation_id:
        reservations = reservations.exclude(pk=ignore_reservation_id)
    for reservation in reservations.prefetch_related("room_plans"):
        plan = next((p for p in reservation.room_plans.all() if p.room_id == room.pk), None)
        if plan is None or _room_plan_occupies(plan, service_date):
            return True
    return False


def _room_plan_occupies(plan, service_date):
    if plan.effective_status == Reservation.Status.CANCELLED:
        return False
    end = plan.effective_check_out
    if plan.effective_status == Reservation.Status.CHECKED_OUT and plan.checked_out_on:
        end = min(end, plan.checked_out_on)
    return plan.effective_check_in <= service_date < end


def _guaranteed_roomless_reservations(service_date, *, ignore_reservation_id=None):
    reservations = _overlapping_reservations(service_date, service_date + timedelta(days=1)).filter(
        Q(booking_status__in=[
            Reservation.BookingStatus.GUARANTEED, Reservation.BookingStatus.OPTIONAL,
            Reservation.BookingStatus.TEMP, Reservation.BookingStatus.WAITLIST,
        ]) | Q(booking_status="", payments__total_try__gt=0),
        room__isnull=True, additional_room_assignments__isnull=True,
    ).annotate(
        additional_room_count=Count("additional_room_assignments", distinct=True),
    ).select_related().distinct()
    if ignore_reservation_id:
        reservations = reservations.exclude(pk=ignore_reservation_id)
    return list(reservations)


def _allocate_guaranteed_reservations(
    service_date, free_rooms, *, ignore_reservation_id=None, reservations=None, demand_counts=None,
):
    room_ranks = {
        room.pk: ROOM_TYPE_RANKS.get(room.room_type.upper(), 0)
        for room in free_rooms
    }
    if reservations is None:
        reservations = _guaranteed_roomless_reservations(
            service_date, ignore_reservation_id=ignore_reservation_id,
        )
    demands = []
    for reservation in reservations:
        requested_type = reservation.room_type.upper()
        rank = ROOM_TYPE_RANKS.get(requested_type, 0)
        assigned_count = int(reservation.room_id is not None) + reservation.additional_room_count
        count = (
            demand_counts[reservation.pk] if demand_counts is not None
            else max(0, reservation.room_count - assigned_count)
        )
        for _ in range(count):
            demands.append((rank, requested_type, reservation.pk))

    assigned = set()
    shortages = {}
    demands.sort(key=lambda demand: (-demand[0], demand[2]))
    for requested_rank, requested_type, reservation_id in demands:
        candidates = [
            room for room in free_rooms
            if room.pk not in assigned
            and room_ranks[room.pk] >= requested_rank
        ]
        if requested_rank == 0:
            same_rank = [room for room in candidates if room_ranks[room.pk] == requested_rank]
            candidates = same_rank + [room for room in candidates if room_ranks[room.pk] > requested_rank]
        else:
            exact = [room for room in candidates if room.room_type.upper() == requested_type]
            candidates = exact + [room for room in candidates if room.room_type.upper() != requested_type]
        candidates.sort(key=lambda room: (room_ranks[room.pk], room.number))
        if candidates:
            assigned.add(candidates[0].pk)
        else:
            shortages[requested_type] = shortages.get(requested_type, 0) + 1
    return assigned, shortages


def _nightly_tariff(room_type, service_date):
    rate = RoomTypeRate.objects.filter(
        room_type__iexact=room_type,
        valid_from__lte=service_date,
        valid_to__gte=service_date,
    ).first()
    return rate.nightly_rate if rate else None


def tariff_total(room_type, check_in, check_out):
    total = 0
    for service_date in _nights(check_in, check_out):
        nightly_rate = _nightly_tariff(room_type, service_date)
        if nightly_rate is None:
            return None
        total += nightly_rate
    return total


def tariff_schedule(room_type, check_in, check_out):
    schedule = []
    for service_date in _nights(check_in, check_out):
        nightly_rate = _nightly_tariff(room_type, service_date)
        if nightly_rate is None:
            return None
        schedule.append({"service_date": service_date, "amount": nightly_rate})
    return schedule


def availability_options(
    room_type, check_in, check_out, *, ignore_reservation_id=None, include_tariffs=True,
):
    requested_type = room_type.upper()
    requested_rank = ROOM_TYPE_RANKS.get(requested_type, 0)
    all_rooms = list(Room.objects.all())
    room_types = sorted({
        room.room_type.upper() for room in all_rooms
        if ROOM_TYPE_RANKS.get(room.room_type.upper(), 0) >= requested_rank
    }, key=lambda value: (ROOM_TYPE_RANKS.get(value, 0), value))
    room_ids_by_type = defaultdict(set)
    for room in all_rooms:
        room_ids_by_type[room.room_type.upper()].add(room.pk)
    available_by_type = {
        candidate_type: room_ids_by_type[candidate_type].copy()
        for candidate_type in room_types
    }

    overlapping_reservations = _overlapping_reservations(check_in, check_out)
    if ignore_reservation_id:
        overlapping_reservations = overlapping_reservations.exclude(pk=ignore_reservation_id)
    reservations = list(overlapping_reservations.annotate(
        additional_room_count=Count("additional_room_assignments", distinct=True),
        has_payment=Exists(
            RoomPayment.objects.filter(reservation_id=OuterRef("pk"))
        ),
        has_paid_payment=Exists(
            RoomPayment.objects.filter(reservation_id=OuterRef("pk"), total_try__gt=0)
        ),
    ).only(
        "pk", "reservation_id", "guest_first_name", "guest_last_name", "room_id",
        "room_type", "room_count", "booking_status", "status", "check_in", "check_out",
    ))
    additional_room_ids = defaultdict(set)
    plans_by_reservation = defaultdict(dict)
    unassigned_plans_by_reservation = defaultdict(list)
    if reservations:
        for reservation_id, room_id in ReservationAdditionalRoom.objects.filter(
            reservation_id__in=[reservation.pk for reservation in reservations],
        ).values_list("reservation_id", "room_id"):
            additional_room_ids[reservation_id].add(room_id)
        for plan in ReservationRoomPlan.objects.filter(
            reservation_id__in=[reservation.pk for reservation in reservations],
        ).select_related("reservation"):
            if plan.room_id:
                plans_by_reservation[plan.reservation_id][plan.room_id] = plan
            else:
                unassigned_plans_by_reservation[plan.reservation_id].append(plan)
    occupied_by_day = defaultdict(set)
    guaranteed_by_day = defaultdict(list)
    guaranteed_counts_by_day = defaultdict(dict)
    tentative_bookings = []
    guaranteed_statuses = {
        Reservation.BookingStatus.GUARANTEED,
        Reservation.BookingStatus.OPTIONAL,
        Reservation.BookingStatus.TEMP,
        Reservation.BookingStatus.WAITLIST,
    }
    active_statuses = set(ACTIVE_STATUSES)
    for reservation in reservations:
        if (
            reservation.room_id is None
            and not additional_room_ids[reservation.pk]
            and reservation.booking_status == ""
            and not reservation.has_payment
        ):
            tentative_bookings.append({
                "reservation_id": reservation.reservation_id,
                "guest_name": reservation.guest_name,
                "room_type": reservation.room_type,
                "check_in": reservation.check_in,
                "check_out": reservation.check_out,
            })

        if reservation.status not in active_statuses:
            continue
        start = max(check_in, reservation.check_in)
        end = min(check_out, reservation.check_out)
        assigned_room_ids = set(additional_room_ids[reservation.pk])
        if reservation.room_id is not None:
            assigned_room_ids.add(reservation.room_id)
        if assigned_room_ids:
            for service_date in _nights(start, end):
                occupied_by_day[service_date].update(
                    room_id for room_id in assigned_room_ids
                    if room_id not in plans_by_reservation[reservation.pk]
                    or _room_plan_occupies(plans_by_reservation[reservation.pk][room_id], service_date)
                )
        if (
            reservation.booking_status in guaranteed_statuses
            or (reservation.booking_status == "" and reservation.has_paid_payment)
        ) and len(assigned_room_ids) < reservation.room_count:
            for service_date in _nights(start, end):
                unassigned = unassigned_plans_by_reservation[reservation.pk]
                known_plan_count = len(unassigned) + len(plans_by_reservation[reservation.pk])
                demand_count = (
                    sum(_room_plan_occupies(plan, service_date) for plan in unassigned)
                    if known_plan_count == reservation.room_count
                    else reservation.room_count - len(assigned_room_ids)
                )
                if demand_count:
                    guaranteed_by_day[service_date].append(reservation)
                    guaranteed_counts_by_day[service_date][reservation.pk] = demand_count

    locked_by_day = defaultdict(set)
    for service_date, room_id in RoomDateLock.objects.filter(
        date__gte=check_in, date__lt=check_out,
    ).values_list("date", "room_id"):
        locked_by_day[service_date].add(room_id)
    shortages_by_day = []

    for service_date in _nights(check_in, check_out):
        occupied_ids = occupied_by_day[service_date] | locked_by_day[service_date]
        free_rooms = [
            room for room in all_rooms
            if room.pk not in occupied_ids
        ]
        guaranteed_assigned, shortages = _allocate_guaranteed_reservations(
            service_date,
            free_rooms,
            reservations=guaranteed_by_day[service_date],
            demand_counts=guaranteed_counts_by_day[service_date],
        )
        if shortages:
            shortages_by_day.append({"date": service_date, "shortages": shortages})
        unavailable_ids = occupied_ids | guaranteed_assigned
        for room_type in room_types:
            available_by_type[room_type].difference_update(
                unavailable_ids & room_ids_by_type[room_type]
            )

    options = []
    seen_ranks = set()
    for candidate_type in room_types:
        candidate_rank = ROOM_TYPE_RANKS.get(candidate_type, 0)
        if candidate_rank in seen_ranks:
            continue
        seen_ranks.add(candidate_rank)
        interchangeable_types = [
            value for value in room_types
            if ROOM_TYPE_RANKS.get(value, 0) == candidate_rank
        ]
        room_ids = set().union(*(available_by_type[value] for value in interchangeable_types))
        tariff_type = requested_type if candidate_rank == requested_rank else candidate_type
        if not room_ids:
            continue
        source_total = tariff_total(requested_type, check_in, check_out) if include_tariffs else None
        candidate_total = tariff_total(tariff_type, check_in, check_out) if include_tariffs else None
        options.append({
            "room_type": tariff_type,
            "compatible_types": interchangeable_types,
            "room_numbers": sorted(room.number for room in all_rooms if room.pk in room_ids),
            "available_count": len(room_ids),
            "upgrade_difference": (
                candidate_total - source_total
                if source_total is not None and candidate_total is not None
                else None
            ),
            "is_same_rank": candidate_rank == requested_rank,
        })

    return {
        "options": options,
        "shortages_by_day": shortages_by_day,
        "tentative_bookings": tentative_bookings,
        "source_rate_total": (
            tariff_total(requested_type, check_in, check_out) if include_tariffs else None
        ),
    }


def free_rooms_for_stay(room_type, check_in, check_out, *, ignore_reservation_id=None):
    result = availability_options(
        room_type,
        check_in,
        check_out,
        ignore_reservation_id=ignore_reservation_id,
        include_tariffs=False,
    )
    matching = [
        option for option in result["options"]
        if option["room_type"].upper() == room_type.upper()
        or (
            ROOM_TYPE_RANKS.get(room_type.upper(), 0) == 0
            and option["is_same_rank"]
        )
    ]
    available_numbers = {name for option in matching for name in option["room_numbers"]}
    return list(Room.objects.filter(number__in=available_numbers).order_by("number"))


def room_available_for_stay(room, check_in, check_out, *, ignore_reservation_id=None):
    available = free_rooms_for_stay(
        room.room_type,
        check_in,
        check_out,
        ignore_reservation_id=ignore_reservation_id,
    )
    return any(candidate.pk == room.pk for candidate in available)
