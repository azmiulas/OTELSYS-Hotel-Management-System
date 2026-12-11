from django.contrib import admin

from .models import Hotel, HotelMembership, Subscription, SubscriptionPlan, TenantDomain


class TenantDomainInline(admin.TabularInline):
    model = TenantDomain
    extra = 0


class HotelMembershipInline(admin.TabularInline):
    model = HotelMembership
    extra = 0


@admin.register(Hotel)
class HotelAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("name", "slug", "contact_email")
    prepopulated_fields = {"slug": ("name",)}
    inlines = (TenantDomainInline, HotelMembershipInline)


@admin.register(HotelMembership)
class HotelMembershipAdmin(admin.ModelAdmin):
    list_display = ("hotel", "user", "role", "is_active", "created_at")
    list_filter = ("role", "is_active", "hotel")
    search_fields = ("hotel__name", "user__username", "user__email")


@admin.register(TenantDomain)
class TenantDomainAdmin(admin.ModelAdmin):
    list_display = ("hostname", "hotel", "is_primary", "is_verified")
    list_filter = ("is_primary", "is_verified")
    search_fields = ("hostname", "hotel__name")


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "annual_price", "currency", "is_active")
    list_filter = ("is_active", "currency")
    search_fields = ("name", "code")


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("hotel", "plan", "status", "trial_starts_at", "trial_ends_at", "period_ends_at")
    list_filter = ("status", "plan")
    search_fields = ("hotel__name",)
