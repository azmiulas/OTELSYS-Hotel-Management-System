from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import MAX_GUESTS_PER_CHECK_IN, CashDateForm, ReservationForm, guest_formset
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
def cash_dashboard(request):
    form = CashDateForm(request.GET if "date" in request.GET else None, initial={"date": timezone.localdate()})
    return render(request, "hotel/cash_dashboard.html", {"date_form": form})


@login_required
def housekeeping(request):
    if request.method == "POST":
        action = request.POST.get("action", "")
        selected_ids = request.POST.getlist("room")
        status_actions = {
            "clean": Room.HousekeepingStatus.CLEAN,
            "dirty": Room.HousekeepingStatus.DIRTY,
            "dnd": Room.HousekeepingStatus.DND,
        }
        if action == "all_clean":
            updated = Room.objects.filter(
                housekeeping_status__in=[
                    Room.HousekeepingStatus.DIRTY,
                    Room.HousekeepingStatus.CLEAN,
                ]
            ).update(
                housekeeping_status=Room.HousekeepingStatus.CLEAN,
                housekeeping_updated_at=timezone.now(),
            )
            messages.success(
                request,
                f"{updated} oda temiz olarak işaretlendi. DND odaları olduğu gibi bırakıldı.",
            )
            return redirect("housekeeping")

        if action not in status_actions:
            messages.error(request, "Geçersiz oda durumu işlemi.")
            return redirect("housekeeping")
        if not selected_ids:
            messages.error(request, "İşlem yapmak için en az bir oda seçin.")
            return redirect("housekeeping")
        if (
            len(selected_ids) > 100 or len(set(selected_ids)) != len(selected_ids)
            or any(not value.isascii() or not value.isdigit() or len(value) > 18 for value in selected_ids)
        ):
            messages.error(request, "Geçerli oda seçimi yapın.")
            return redirect("housekeeping")

        rooms = Room.objects.filter(pk__in=selected_ids)
        if rooms.count() != len(selected_ids):
            messages.error(request, "Seçilen odalardan biri bulunamadı; listeyi yenileyin.")
            return redirect("housekeeping")
        updated = rooms.update(
            housekeeping_status=status_actions[action],
            housekeeping_updated_at=timezone.now(),
        )
        messages.success(request, f"{updated} odanın durumu güncellendi.")
        return redirect("housekeeping")

    rooms = list(Room.objects.prefetch_related("reservations").all())
    room_rows = [
        {
            "room": room,
            "reservation": room_reservation_for_today(room.reservations.all()),
        }
        for room in rooms
    ]
    status_counts = {
        status: sum(room.housekeeping_status == status for room in rooms)
        for status, _label in Room.HousekeepingStatus.choices
    }
    return render(
        request,
        "hotel/housekeeping.html",
        {"room_rows": room_rows, "status_counts": status_counts},
    )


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
    if reservation.guest_count > MAX_GUESTS_PER_CHECK_IN:
        messages.error(request, "Bir check-in işleminde en fazla 50 misafir alanı açılabilir.")
        return redirect("reservation_detail", pk=pk)
    formset = guest_formset(reservation, request.POST if request.method == "POST" else None)
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            Room.objects.select_for_update().get(pk=reservation.room_id)
            reservation = get_object_or_404(Reservation.objects.select_for_update(), pk=pk)
            if reservation.status == Reservation.Status.CHECKED_OUT:
                messages.error(request, "Check-out yapılmış bir rezervasyona misafir eklenemez.")
                return redirect("reservation_detail", pk=pk)
            if reservation.status == Reservation.Status.RESERVED and Reservation.objects.filter(
                room=reservation.room, status=Reservation.Status.CHECKED_IN
            ).exclude(pk=reservation.pk).exists():
                messages.error(request, "Bu odada halen konaklayan bir rezervasyon var.")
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
def group_check_in(request):
    selected_ids = (
        request.POST.getlist("reservation") if request.method == "POST"
        else request.GET.getlist("reservation")
    )
    if not selected_ids and request.method == "GET":
        reservations = Reservation.objects.filter(
            status=Reservation.Status.RESERVED
        ).select_related("room").order_by("check_in", "room__number", "pk")
        return render(request, "hotel/group_check_in_select.html", {"reservations": reservations})

    if (
        not selected_ids or len(selected_ids) > MAX_GUESTS_PER_CHECK_IN
        or len(set(selected_ids)) != len(selected_ids)
        or any(not value.isascii() or not value.isdigit() or len(value) > 18 for value in selected_ids)
    ):
        messages.error(request, "Check-in için geçerli rezervasyonlar seçin.")
        return redirect("group_check_in")

    reservations = list(
        Reservation.objects.filter(pk__in=selected_ids)
        .select_related("room").order_by("room_id", "pk")
    )
    if len(reservations) != len(selected_ids) or any(
        reservation.status != Reservation.Status.RESERVED for reservation in reservations
    ):
        messages.error(request, "Seçilen rezervasyonlardan biri artık check-in için uygun değil.")
        return redirect("group_check_in")
    if len({reservation.room_id for reservation in reservations}) != len(reservations):
        messages.error(request, "Aynı odadan yalnızca bir rezervasyon seçebilirsiniz.")
        return redirect("group_check_in")
    if sum(max(1, reservation.guest_count) for reservation in reservations) > MAX_GUESTS_PER_CHECK_IN:
        messages.error(request, "Bir grup işleminde en fazla 50 misafir alanı açılabilir.")
        return redirect("group_check_in")

    groups = [
        {
            "reservation": reservation,
            "formset": guest_formset(
                reservation, request.POST if request.method == "POST" else None,
                prefix=f"reservation-{reservation.pk}",
            ),
        }
        for reservation in reservations
    ]
    if request.method == "POST":
        form_counts = sum(group["formset"].total_form_count() for group in groups)
        valid = [group["formset"].is_valid() for group in groups]
        if form_counts > MAX_GUESTS_PER_CHECK_IN:
            messages.error(request, "Bir grup işleminde en fazla 50 misafir alanı açılabilir.")
        elif all(valid):
            room_ids = [reservation.room_id for reservation in reservations]
            with transaction.atomic():
                list(Room.objects.select_for_update().filter(pk__in=room_ids).order_by("pk"))
                locked = {
                    reservation.pk: reservation
                    for reservation in Reservation.objects.select_for_update()
                    .filter(pk__in=selected_ids).order_by("pk")
                }
                if len(locked) != len(reservations) or any(
                    locked[reservation.pk].status != Reservation.Status.RESERVED
                    or locked[reservation.pk].room_id != reservation.room_id
                    for reservation in reservations
                ):
                    messages.error(request, "Bir rezervasyon değişti; lütfen yeniden seçim yapın.")
                    return redirect("group_check_in")
                if Reservation.objects.filter(
                    room_id__in=room_ids, status=Reservation.Status.CHECKED_IN
                ).exists():
                    messages.error(request, "Seçilen odalardan en az birinde halen konaklayan misafir var.")
                    return redirect("group_check_in")
                for group in groups:
                    reservation = locked[group["reservation"].pk]
                    for form in group["formset"]:
                        if form.cleaned_data:
                            guest = form.save(commit=False)
                            guest.reservation = reservation
                            guest.save()
                    reservation.status = Reservation.Status.CHECKED_IN
                    reservation.save(update_fields=["status"])
            messages.success(request, "Seçilen odaların check-in işlemleri tamamlandı.")
            return redirect("rooms")
    return render(request, "hotel/group_check_in.html", {"groups": groups})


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
