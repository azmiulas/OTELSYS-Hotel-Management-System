from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from management.auth_views import HotelAwareLoginView


urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("accounts/login/", HotelAwareLoginView.as_view(template_name="registration/login.html"), name="login"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("hotels/", include("management.urls")),
    path("", include("hotel.urls")),
]
