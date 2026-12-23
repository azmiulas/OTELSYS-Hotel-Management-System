from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods


_COOKIE_SALT = "otelsys.tenant-selection"


@login_required
@require_http_methods(["GET", "POST"])
def switch_hotel(request):
    """Switch the signed hotel-selection cookie for a central administrator.

    Hotel users and operational data remain isolated in each hotel's database.
    Changing the selected database intentionally requires a fresh login because
    Django sessions and user records are stored in the selected hotel database.

    A login redirect can return to this URL with GET after the POST has already
    changed the tenant cookie. Treat that GET as completion of the switch, not
    as a second switch request; the POST-only endpoint must never produce 405
    during the required re-authentication flow.
    """
    if request.method == "GET":
        return redirect("rooms")

    if not request.user.is_superuser:
        return HttpResponseForbidden("Otel değiştirme yetkiniz bulunmuyor.")

    alias = request.POST.get("hotel", "").strip().lower()
    allowed = set(getattr(settings, "TENANT_DATABASE_ALIASES", {"default"}))
    if alias not in allowed or alias not in settings.DATABASES:
        return HttpResponseBadRequest("Seçilen otel kullanıma açık değil.")

    if alias == getattr(request, "tenant_database", "default"):
        return redirect("rooms")

    response = redirect("login")
    response.set_cookie(
        getattr(settings, "TENANT_COOKIE_NAME", "otelsys_tenant"),
        signing.dumps(alias, salt=_COOKIE_SALT),
        max_age=getattr(settings, "TENANT_COOKIE_MAX_AGE", 60 * 60 * 24 * 30),
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Lax",
    )
    return response
