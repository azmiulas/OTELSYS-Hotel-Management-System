from django.contrib import admin
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.shortcuts import redirect
from django.urls import include, path


def mobile_logout(request):
    # Allow a direct browser navigation to sign out the current device.
    logout(request)
    return redirect("login")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("accounts/login/", auth_views.LoginView.as_view(template_name="registration/login.html"), name="login"),
    path("accounts/logout/", mobile_logout, name="logout"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("hotel.urls")),
]
