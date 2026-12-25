import json
import re

from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.contrib.auth.decorators import login_required

from .models import UserLayoutPreference


_SCREEN = "reservation"
_KEY_RE = re.compile(r"^[a-z0-9:_-]{1,80}$")
_MAX_BODY_BYTES = 32768


def _valid_layout(value):
    if not isinstance(value, dict) or set(value) - {"order", "columns", "table_widths", "items"}:
        return False
    order = value.get("order", {})
    columns = value.get("columns", {})
    table_widths = value.get("table_widths", {})
    items = value.get("items", {})
    if not all(isinstance(part, dict) for part in (order, columns, table_widths, items)):
        return False
    if len(order) > 250 or len(columns) > 20 or len(table_widths) > 250 or len(items) > 600:
        return False
    for key, placement in items.items():
        if not isinstance(key, str) or not _KEY_RE.fullmatch(key) or not isinstance(placement, dict):
            return False
        if set(placement) - {"x", "y", "w", "h", "parent"}:
            return False
        for dimension, minimum, maximum in (("x", 1, 48), ("y", 1, 200), ("w", 1, 48), ("h", 1, 100)):
            number = placement.get(dimension)
            if isinstance(number, bool) or not isinstance(number, int) or not minimum <= number <= maximum:
                return False
        if placement["x"] + placement["w"] - 1 > 48:
            return False
        parent = placement.get("parent", "")
        if not isinstance(parent, str) or len(parent) > 80 or (parent and not _KEY_RE.fullmatch(parent)):
            return False
    for key, position in order.items():
        if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
            return False
        if isinstance(position, bool) or not isinstance(position, int) or not 0 <= position <= 250:
            return False
    for key, width in columns.items():
        if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
            return False
        if isinstance(width, bool) or not isinstance(width, (int, float)) or not 20 <= width <= 80:
            return False
    for key, width in table_widths.items():
        if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
            return False
        if isinstance(width, bool) or not isinstance(width, int) or not 36 <= width <= 1200:
            return False
    return True


@login_required
@require_http_methods(["GET", "POST"])
def reservation_layout_preference(request):
    """Read or save the signed-in user's reservation layout in the active hotel DB."""
    database = getattr(request, "tenant_database", "default")
    preferences = UserLayoutPreference.objects.using(database)
    if request.method == "GET":
        preference = preferences.filter(user_id=request.user.pk, screen=_SCREEN).first()
        return JsonResponse({"layout": preference.layout if preference else {}})

    if len(request.body) > _MAX_BODY_BYTES:
        return JsonResponse({"error": "Layout payload is too large."}, status=413)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid JSON."}, status=400)
    layout = payload.get("layout") if isinstance(payload, dict) else None
    if not _valid_layout(layout):
        return JsonResponse({"error": "Invalid layout data."}, status=400)

    preferences.update_or_create(
        user_id=request.user.pk,
        screen=_SCREEN,
        defaults={"layout": layout},
    )
    return JsonResponse({"saved": True})
