import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .forms import ReservationPlanDateForm
from .models import Reservation, Room
from .night_audit import current_business_day


@login_required
@require_GET
def reservation_plan(request):
    business_date = current_business_day().date
    has_dates = "start" in request.GET or "end" in request.GET
    form = ReservationPlanDateForm(
        request.GET if has_dates else None,
        initial={"start": business_date, "end": business_date + timedelta(days=31)},
    )
    dates = []
    selected_date = business_date
    if not has_dates or form.is_valid():
        start = form.cleaned_data["start"] if has_dates else business_date
        end = form.cleaned_data["end"] if has_dates else business_date + timedelta(days=31)
        selected_date = start
        dates = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]

    reservations = Reservation.objects.select_related("room").filter(
        status__in=[Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN]
    )
    filters = {
        "agency": request.GET.get("agency", "").strip(),
        "source": request.GET.get("source", "").strip(),
        "payment_type": request.GET.get("payment_type", "").strip(),
        "room_type": request.GET.get("room_type", "").strip(),
        "reservation_id": request.GET.get("reservation_id", "").strip(),
        "agency_reference": request.GET.get("agency_reference", "").strip(),
    }
    if filters["agency"]:
        reservations = reservations.filter(agency=filters["agency"])
    if filters["source"]:
        reservations = reservations.filter(source=filters["source"])
    if filters["payment_type"]:
        reservations = reservations.filter(payment_type=filters["payment_type"])
    if filters["room_type"]:
        reservations = reservations.filter(Q(room_type=filters["room_type"]) | Q(room__room_type=filters["room_type"]))
    if filters["reservation_id"]:
        reservations = reservations.filter(reservation_id__icontains=filters["reservation_id"])
    if filters["agency_reference"]:
        reservations = reservations.filter(agency_reference__icontains=filters["agency_reference"])
    reservation_rows = list(reservations)
    capacity = Room.objects.count()
    days = []
    for day in dates:
        active = [
            item for item in reservation_rows
            if item.check_in <= day < item.check_out
        ]
        assigned_room_ids = {item.room_id for item in active if item.room_id}
        arrivals = [item for item in reservation_rows if item.check_in == day]
        departures = [item for item in reservation_rows if item.check_out == day]
        def booking_count(status):
            return sum(max(1, item.room_count) for item in active if item.booking_status == status)
        occupied = len(assigned_room_ids)
        people = sum(max(0, item.guest_count) for item in active)
        days.append({
            "date": day,
            "capacity": capacity,
            "occupied": occupied,
            "empty": max(0, capacity - occupied),
            "occupancy": (Decimal(occupied) * Decimal("100") / Decimal(capacity)).quantize(Decimal("0.01")) if capacity else Decimal("0.00"),
            "guaranteed": booking_count(Reservation.BookingStatus.GUARANTEED),
            "optional": booking_count(Reservation.BookingStatus.OPTIONAL),
            "waitlist": booking_count(Reservation.BookingStatus.WAITLIST),
            "quota": booking_count(Reservation.BookingStatus.TEMP),
            "blocked_guaranteed": 0,
            "blocked_quota": 0,
            "arrivals": sum(max(1, item.room_count) for item in arrivals),
            "departures": sum(max(1, item.room_count) for item in departures),
            "people": people,
            "remaining": 0,
            "ooo": 0,
            "oos": 0,
        })

    def month_range(year, month):
        first = date(year, month, 1)
        last = date(year, month, calendar.monthrange(year, month)[1])
        return {"first": first.isoformat(), "last": last.isoformat(), "date": first}

    totals = {
        "capacity": sum(row["capacity"] for row in days),
        "occupied": max((row["occupied"] for row in days), default=0),
        "empty": min((row["empty"] for row in days), default=capacity),
        "arrivals": sum(row["arrivals"] for row in days),
        "departures": sum(row["departures"] for row in days),
        "people": max((row["people"] for row in days), default=0),
    }
    totals["occupancy"] = (
        (Decimal(totals["occupied"]) * Decimal("100") / Decimal(capacity)).quantize(Decimal("0.01"))
        if capacity else Decimal("0.00")
    )
    return render(request, "hotel/reservation_plan.html", {
        "date_form": form,
        "dates": days,
        "selected_date": selected_date,
        "years": [month_range(year, selected_date.month) for year in range(max(1, selected_date.year - 3), min(9999, selected_date.year + 4) + 1)],
        "months": [month_range(selected_date.year, month) for month in range(1, 13)],
        "agencies": [name for name in Reservation.objects.exclude(agency="").values_list("agency", flat=True).distinct().order_by("agency") if name.strip()],
        "room_types": Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type"),
        "source_choices": Reservation.Source.choices,
        "payment_choices": Reservation.PaymentType.choices,
        "filters": filters,
        "totals": totals,
    })
