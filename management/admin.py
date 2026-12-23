from django.contrib import admin

from .models import Hotel, HotelPayment, HotelSubscription, HotelUserAccess, SubscriptionPlan


@admin.register(Hotel)
class HotelAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "database_alias", "is_active")
    search_fields = ("name", "slug")
    list_filter = ("is_active",)


@admin.register(HotelUserAccess)
class HotelUserAccessAdmin(admin.ModelAdmin):
    list_display = ("hotel", "user_id", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("hotel__name", "user_id")


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "annual_price", "currency", "trial_days", "is_active")
    list_filter = ("is_active",)


@admin.register(HotelSubscription)
class HotelSubscriptionAdmin(admin.ModelAdmin):
    list_display = ("hotel", "plan", "status", "starts_at", "ends_at")
    list_filter = ("status", "plan")


@admin.register(HotelPayment)
class HotelPaymentAdmin(admin.ModelAdmin):
    list_display = ("hotel", "amount", "currency", "payment_date", "status")
    list_filter = ("status", "currency")
    search_fields = ("hotel__name", "reference")
