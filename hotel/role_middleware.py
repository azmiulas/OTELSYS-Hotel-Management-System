from django.http import HttpResponseForbidden


ROLE_PATHS = {
    "hotel_manager": ("/",),
    "front_office_manager": ("/",),
    "night_manager": ("/",),
    "receptionist": (
        "/", "/rooms/", "/reservations/", "/guests/", "/folios/",
        "/help/", "/exchange-rates/", "/api/ai/gemini/",
    ),
    "cashier": (
        "/", "/cash/", "/folios/", "/invoices/", "/reports/",
        "/movements/", "/logs/",
    ),
    "housekeeping": (
        "/", "/housekeeping/", "/work-orders/",
    ),
    "housekeeping_manager": (
        "/", "/housekeeping/", "/work-orders/", "/reports/",
    ),
    "technical": (
        "/", "/work-orders/",
    ),
    "service": ("/",),
    "bellboy": ("/",),
}


class RoleAccessMiddleware:
    """Restrict newly role-assigned hotel staff to their operational modules."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        path = request.path

        # Authentication endpoints must remain reachable for every role.
        if path in {"/accounts/login/", "/accounts/logout/"}:
            return self.get_response(request)

        if user and user.is_authenticated and not user.is_superuser and not user.is_staff:
            role_names = set(user.groups.values_list("name", flat=True))
            assigned_roles = role_names.intersection(ROLE_PATHS)
            if assigned_roles:
                unrestricted_roles = {"hotel_manager", "front_office_manager", "night_manager"}
                allowed = bool(assigned_roles.intersection(unrestricted_roles)) or path == "/" or any(
                    path.startswith(prefix)
                    for role in assigned_roles
                    for prefix in ROLE_PATHS[role]
                    if prefix != "/"
                )
                if assigned_roles.intersection({"housekeeping", "housekeeping_manager"}) and path == "/rooms/" and request.method == "GET":
                    # Room plan is a read-only destination for housekeeping staff.
                    allowed = True
                if assigned_roles.intersection({"housekeeping", "housekeeping_manager"}) and path.startswith("/rooms/") and path.endswith("/housekeeping/"):
                    allowed = True
                if not allowed:
                    return HttpResponseForbidden(
                        "Bu modüle erişim yetkiniz bulunmuyor."
                    )
        return self.get_response(request)
