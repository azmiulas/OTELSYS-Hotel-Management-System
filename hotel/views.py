from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import GuestFormSet, ReservationForm
from .models import Reservation, Room
from .services import room_reservation_for_today


@login_required
def rooms_dashboard(request):
    rooms = Room.objects.prefetch_related("reservations").all()
    room_cards = [
        {
            "room": room,
            "reservation": room_reservation_for_today(room.reservations.all()),
        }
        for room in rooms
    ]
    return render(request, "hotel/rooms.html", {"room_cards": room_cards})


@login_required
def reservation_list(request):
    reservations = Reservation.objects.select_related("room")
    return render(request, "hotel/reservation_list.html", {"reservations": reservations})


@login_required
def reservation_create(request):
    form = ReservationForm(request.POST if request.method == "POST" else None)
    if request.method == "GET" and request.GET.get("room"):
        form.fields["room"].initial = request.GET["room"]
    if request.method == "POST":
        room_id = request.POST.get("room")
        with transaction.atomic():
            if room_id and room_id.isdecimal() and Room.objects.filter(pk=room_id).exists():
                # Serialize reference allocation and same-room availability checks.
                Room.objects.select_for_update().order_by("pk").first()
                Room.objects.select_for_update().get(pk=room_id)
            if form.is_valid():
                reservation = form.save(commit=False)
                existing_ids = Reservation.objects.values_list("reservation_id", flat=True)
                numeric_ids = [int(value) for value in existing_ids if value.isdigit()]
                reservation.reservation_id = str(max(numeric_ids, default=999) + 1)
                reservation.save()
                messages.success(request, "Rezervasyon oluşturuldu.")
                return redirect("reservation_detail", pk=reservation.pk)
    return render(request, "hotel/reservation_form.html", {"form": form})


@login_required
def reservation_detail(request, pk):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room").prefetch_related("guests"), pk=pk
    )
    return render(request, "hotel/reservation_detail.html", {"reservation": reservation})


@login_required
def check_in(request, pk):
    reservation = get_object_or_404(Reservation.objects.select_related("room"), pk=pk)
    if reservation.status == Reservation.Status.CHECKED_OUT:
        messages.error(request, "Check-out yapılmış bir rezervasyona misafir eklenemez.")
        return redirect("reservation_detail", pk=pk)
    formset = GuestFormSet(
        request.POST if request.method == "POST" else None,
        initial=[{"first_name": reservation.guest_first_name, "last_name": reservation.guest_last_name}]
        if reservation.status == Reservation.Status.RESERVED else None,
    )
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            if reservation.status == Reservation.Status.CHECKED_OUT:
                messages.error(request, "Check-out yapılmış bir rezervasyona misafir eklenemez.")
                return redirect("reservation_detail", pk=pk)
            for form in formset:
                if form.cleaned_data:
                    guest = form.save(commit=False)
                    guest.reservation = reservation
                    guest.save()
            if reservation.status == Reservation.Status.RESERVED:
                reservation.status = Reservation.Status.CHECKED_IN
                reservation.save(update_fields=["status"])
                messages.success(request, "Misafir kaydedildi ve check-in tamamlandı.")
            else:
                messages.success(request, "Misafir eklendi.")
        return redirect("reservation_detail", pk=pk)
    return render(request, "hotel/check_in.html", {"reservation": reservation, "formset": formset})


@login_required
def check_out(request, pk):
    if request.method != "POST":
        return redirect("reservation_detail", pk=pk)
    with transaction.atomic():
        reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
        if reservation.status != Reservation.Status.CHECKED_IN:
            messages.error(request, "Check-out öncesinde check-in yapılmış olmalıdır.")
        else:
            reservation.status = Reservation.Status.CHECKED_OUT
            reservation.checked_out_at = timezone.now()
            reservation.save(update_fields=["status", "checked_out_at"])
            messages.success(request, "Check-out tamamlandı.")
    return redirect("reservation_detail", pk=pk)
