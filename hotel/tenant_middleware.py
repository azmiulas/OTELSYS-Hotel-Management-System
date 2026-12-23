from django.conf import settings
from django.core import signing
from django.http import HttpResponseBadRequest, HttpResponseServiceUnavailable

from .tenant_context import reset_current_database, set_current_database


_COOKIE_SALT = "otelsys.tenant-selection"


class TenantDatabaseMiddleware:
    """Select a hotel DB before sessions/authentication middleware runs.

    Aston can be selected by a configured host or by ?hotel=aston on the
    shared OTELSYS host. The signed, HTTP-only cookie preserves that choice.
    Unknown/unconfigured aliases fail closed; they never fall back to Cheya.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        allowed = getattr(settings, "TENANT_DATABASE_ALIASES", {"default"})
        host = request.get_host().split(":")[0].lower()
        requested = request.GET.get("hotel", "").strip().lower()
        host_alias = "aston" if host in getattr(settings, "ASTON_HOSTS", set()) else None

        cookie_alias = None
        cookie_value = request.COOKIES.get(
            getattr(settings, "TENANT_COOKIE_NAME", "otelsys_tenant")
        )
        if cookie_value:
            try:
                candidate = signing.loads(
                    cookie_value,
                    salt=_COOKIE_SALT,
                    max_age=getattr(settings, "TENANT_COOKIE_MAX_AGE", 86400),
                )
                if candidate in allowed:
                    cookie_alias = candidate
            except signing.BadSignature:
                cookie_alias = None

        alias = host_alias or (requested if requested else cookie_alias) or "default"
        if alias not in {"default", "aston"}:
            return HttpResponseBadRequest("Unknown hotel selection.")
        if alias not in allowed:
            return HttpResponseServiceUnavailable(
                "This hotel's database is not configured."
            )

        request.tenant_database = alias
        token = set_current_database(alias)
        try:
            response = self.get_response(request)
            if requested:
                response.set_cookie(
                    getattr(settings, "TENANT_COOKIE_NAME", "otelsys_tenant"),
                    signing.dumps(alias, salt=_COOKIE_SALT),
                    max_age=getattr(settings, "TENANT_COOKIE_MAX_AGE", 86400),
                    httponly=True,
                    secure=not settings.DEBUG,
                    samesite="Lax",
                )
            return response
        finally:
            reset_current_database(token)
