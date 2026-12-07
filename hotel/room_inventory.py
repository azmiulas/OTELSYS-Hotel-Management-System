from datetime import timedelta

from django.db.models import Q

from .models import Reservation, Room, RoomTypeRate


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
    reservations = Reservation.objects.filter(
        room=room,
        check_in__lte=service_date,
        check_out__gt=service_date,
        status__in=ACTIVE_STATUSES,
    )
    if ignore_reservation_id:
        reservations = reservations.exclude(pk=ignore_reservation_id)
    return reservations.exists()


def _guaranteed_roomless_reservations(service_date, *, ignore_reservation_id=None):
    reservations = _overlapping_reservations(service_date, service_date + timedelta(days=1)).filter(
        Q(booking_status__in=[
            Reservation.BookingStatus.GUARANTEED, Reservation.BookingStatus.OPTIONAL,
            Reservation.BookingStatus.TEMP, Reservation.BookingStatus.WAITLIST,
        ]) | Q(booking_status="", payments__total_try__gt=0),
        room__isnull=True,
    ).select_related().distinct()
    if ignore_reservation_id:
        reservations = reservations.exclude(pk=ignore_reservation_id)
    return list(reservations)


def _allocate_guaranteed_reservations(service_date, free_rooms, *, ignore_reservation_id=None):
    room_ranks = {
        room.pk: ROOM_TYPE_RANKS.get(room.room_type.upper(), 0)
        for room in free_rooms
    }
    reservations = _guaranteed_roomless_reservations(
        service_date, ignore_reservation_id=ignore_reservation_id,
    )
    demands = []
    for reservation in reservations:
        requested_type = reservation.room_type.upper()
        rank = ROOM_TYPE_RANKS.get(requested_type, 0)
        for _ in range(max(1, reservation.room_count)):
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


def availability_options(room_type, check_in, check_out, *, ignore_reservation_id=None):
    requested_type = room_type.upper()
    requested_rank = ROOM_TYPE_RANKS.get(requested_type, 0)
    all_rooms = list(Room.objects.all())
    room_types = sorted({
        room.room_type.upper() for room in all_rooms
        if ROOM_TYPE_RANKS.get(room.room_type.upper(), 0) >= requested_rank
    }, key=lambda value: (ROOM_TYPE_RANKS.get(value, 0), value))
    available_by_type = {candidate_type: set(
        Room.objects.filter(room_type__iexact=candidate_type).values_list("pk", flat=True)
    ) for candidate_type in room_types}
    shortages_by_day = []

    for service_date in _nights(check_in, check_out):
        occupied = Reservation.objects.filter(
            check_in__lte=service_date,
            check_out__gt=service_date,
            status__in=ACTIVE_STATUSES,
            room__isnull=False,
        )
        if ignore_reservation_id:
            occupied = occupied.exclude(pk=ignore_reservation_id)
        occupied_ids = set(occupied.values_list("room_id", flat=True))
        free_rooms = [
            room for room in all_rooms
            if room.pk not in occupied_ids
        ]
        guaranteed_assigned, shortages = _allocate_guaranteed_reservations(
            service_date,
            free_rooms,
            ignore_reservation_id=ignore_reservation_id,
        )
        if shortages:
            shortages_by_day.append({"date": service_date, "shortages": shortages})
        for room_type in room_types:
            for room in all_rooms:
                if room.room_type.upper() == room_type and (
                    room not in free_rooms or room.pk in guaranteed_assigned
                ):
                    available_by_type[room_type].discard(room.pk)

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
        source_total = tariff_total(requested_type, check_in, check_out)
        candidate_total = tariff_total(tariff_type, check_in, check_out)
        options.append({
            "room_type": tariff_type,
            "compatible_types": interchangeable_types,
            "room_numbers": list(
                Room.objects.filter(pk__in=room_ids).order_by("number").values_list("number", flat=True)
            ),
            "available_count": len(room_ids),
            "upgrade_difference": (
                candidate_total - source_total
                if source_total is not None and candidate_total is not None
                else None
            ),
            "is_same_rank": candidate_rank == requested_rank,
        })

    tentative = _overlapping_reservations(check_in, check_out).filter(
        room__isnull=True,
        booking_status="",
        payments__isnull=True,
    ).distinct()
    if ignore_reservation_id:
        tentative = tentative.exclude(pk=ignore_reservation_id)
    tentative_bookings = [
        {
            "reservation_id": reservation.reservation_id,
            "guest_name": reservation.guest_name,
            "room_type": reservation.room_type,
            "check_in": reservation.check_in,
            "check_out": reservation.check_out,
        }
        for reservation in tentative
    ]
    return {
        "options": options,
        "shortages_by_day": shortages_by_day,
        "tentative_bookings": tentative_bookings,
        "source_rate_total": tariff_total(requested_type, check_in, check_out),
    }


def free_rooms_for_stay(room_type, check_in, check_out, *, ignore_reservation_id=None):
    result = availability_options(
        room_type,
        check_in,
        check_out,
        ignore_reservation_id=ignore_reservation_id,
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
