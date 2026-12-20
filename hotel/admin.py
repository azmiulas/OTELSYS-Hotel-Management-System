from django.contrib import admin

from .forms import RoomTypeRateForm
from .models import BackupConfiguration, BackupRecord, Reservation, Room, RoomTypeRate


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



@admin.register(BackupConfiguration)
class BackupConfigurationAdmin(admin.ModelAdmin):
    list_display = ("enabled", "destination", "retention_days", "schedule", "updated_at")
    readonly_fields = ("updated_at",)
    fieldsets = (
        ("Yedekleme politikası", {"fields": ("enabled", "destination", "retention_days", "schedule", "destination_label")}),
        ("Firma sunucusu (isteğe bağlı)", {"fields": ("company_server_host", "company_server_username", "secret_reference")}),
        ("Kayıt", {"fields": ("updated_at", "updated_by")}),
    )


@admin.register(BackupRecord)
class BackupRecordAdmin(admin.ModelAdmin):
    list_display = ("created_at", "status", "destination_label", "archive_size_bytes", "encrypted", "restore_tested_at")
    list_filter = ("status", "encrypted", "destination_label")
    search_fields = ("archive_name", "sha256", "error_code")
    readonly_fields = [field.name for field in BackupRecord._meta.fields]
