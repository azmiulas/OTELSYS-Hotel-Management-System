from django.contrib import admin

from .models import Reservation, Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("number", "room_type")
    search_fields = ("number", "room_type")


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("reservation_id", "guest_first_name", "guest_last_name", "room", "status", "check_in", "check_out")
    list_filter = ("status", "room_type", "check_in")
    search_fields = ("reservation_id", "guest_first_name", "guest_last_name", "room__number")
