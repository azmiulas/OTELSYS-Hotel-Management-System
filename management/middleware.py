from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db import transaction
from django.shortcuts import redirect

from .models import Hotel, HotelUserAccess
from .tenant import reset_current_database, set_current_database


class HotelDatabaseMiddleware:
    """Select and transaction-wrap one operational DB for a tenant session."""

    session_key = "active_hotel_slug"
    central_paths = ("/hotels/", "/admin/", "/accounts/", "/static/", "/media/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        slug = request.session.get(self.session_key)
        user = getattr(request, "user", None)

        if not slug:
            # Central-management, authentication and static paths must remain
            # reachable while a user is choosing a hotel or signing out.
            if request.path_info.startswith(self.central_paths):
                return self.get_response(request)

            if user and user.is_authenticated:
                if user.is_superuser:
                    if "management" not in settings.DATABASES:
                        raise ImproperlyConfigured(
                            "MANAGEMENT_DATABASE_URL is required for central management."
                        )
                    return redirect("hotel_selector")

                # Accounts already registered for a hotel must choose that
                # hotel explicitly. Never silently route them to the legacy
                # default database (Cheya) when their session has no tenant.
                if "management" in settings.DATABASES and HotelUserAccess.objects.using(
                    "management"
                ).filter(user_id=user.pk).exists():
                    return redirect("hotel_selector")

            # Preserve the existing Cheya/default flow for legacy users that
            # have not been provisioned in the central hotel registry.
            return self.get_response(request)

        if not user or not user.is_authenticated:
            raise PermissionDenied("Otel seçimi için giriş yapmalısınız.")

        if "management" not in settings.DATABASES:
            raise ImproperlyConfigured(
                "MANAGEMENT_DATABASE_URL is required for hotel selection."
            )

        try:
            hotel = Hotel.objects.using("management").get(
                slug=slug, is_active=True
            )
        except Hotel.DoesNotExist as exc:
            raise ImproperlyConfigured(
                f"Selected hotel '{slug}' is not registered or active."
            ) from exc

        if not user.is_superuser and not HotelUserAccess.objects.using(
            "management"
        ).filter(hotel=hotel, user_id=user.pk, is_active=True).exists():
            request.session.pop(self.session_key, None)
            raise PermissionDenied("Bu otele erişim yetkiniz bulunmuyor.")

        alias = hotel.resolve_database()
        token = set_current_database(alias)
        try:
            with transaction.atomic(using=alias):
                return self.get_response(request)
        finally:
            reset_current_database(token)
