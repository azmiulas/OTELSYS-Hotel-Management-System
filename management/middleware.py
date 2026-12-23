from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.db import transaction

from .models import Hotel, HotelUserAccess
from .tenant import reset_current_database, set_current_database


class HotelDatabaseMiddleware:
    """Select and transaction-wrap one operational DB for a tenant session."""

    session_key = "active_hotel_slug"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        slug = request.session.get(self.session_key)
        if not slug:
            return self.get_response(request)  # legacy Cheya/default experience

        if "management" not in __import__("django.conf", fromlist=["settings"]).settings.DATABASES:
            raise ImproperlyConfigured("MANAGEMENT_DATABASE_URL is required for hotel selection.")
        try:
            hotel = Hotel.objects.using("management").get(slug=slug, is_active=True)
        except Hotel.DoesNotExist as exc:
            raise ImproperlyConfigured(f"Selected hotel '{slug}' is not registered or active.") from exc

        user = getattr(request, "user", None)\n        if not user or not user.is_authenticated:\n            raise PermissionDenied("Otel seçimi için giriş yapmalısınız.")\n        if not user.is_superuser and not HotelUserAccess.objects.using("management").filter(\n            hotel=hotel, user_id=user.pk, is_active=True\n        ).exists():\n            request.session.pop(self.session_key, None)\n            raise PermissionDenied("Bu otele erişim yetkiniz bulunmuyor.")\n\n        alias = hotel.resolve_database()
        token = set_current_database(alias)
        try:
            # The request-wide transaction ensures atomic() blocks without an explicit
            # alias still execute on the selected tenant connection through the router.
            with transaction.atomic(using=alias):
                return self.get_response(request)
        finally:
            reset_current_database(token)
