from django.contrib import admin

from .forms import RoomTypeRateForm
from .models import Reservation, Room, RoomTypeRate


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("number", "room_type")
    search_fields = ("number", "room_type")


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("reservation_id", "guest_first_name", "guest_last_name", "room", "status", "check_in", "check_out")
    list_filter = ("status", "room_type", "check_in")
    search_fields = ("reservation_id", "guest_first_name", "guest_last_name", "room__number")


@admin.register(RoomTypeRate)
class RoomTypeRateAdmin(admin.ModelAdmin):
    form = RoomTypeRateForm
    list_display = ("room_type", "valid_from", "valid_to", "nightly_rate")
    list_filter = ("room_type", "valid_from")
    ordering = ("room_type", "valid_from")
