from django.contrib.auth import views as auth_views
from django.conf import settings

from management.models import HotelUserAccess


class HotelAwareLoginView(auth_views.LoginView):
    """Resolve hotel membership once at login, not on every page request."""

    def form_valid(self, form):
        response = super().form_valid(form)
        user = form.get_user()
        # Never carry a previously selected tenant across account changes.
        self.request.session.pop("active_hotel_slug", None)
        self.request.session.pop("hotel_account_requires_selection", None)
        if user.is_superuser:
            self.request.session["hotel_account_requires_selection"] = True
        elif "management" in settings.DATABASES:
            has_hotel_access = HotelUserAccess.objects.using("management").filter(
                user_id=user.pk, is_active=True, hotel__is_active=True
            ).exists()
            if has_hotel_access:
                self.request.session["hotel_account_requires_selection"] = True
        self.request.session.modified = True
        return response
