from django.utils import timezone
from django.conf import settings

from .night_audit import current_business_day


def business_day(request):
    return {
        "business_day": current_business_day(),
        "local_datetime": timezone.localtime(),
        "tenant_database": getattr(request, "tenant_database", "default"),
        "tenant_choices": sorted(getattr(settings, "TENANT_DATABASE_ALIASES", {"default"})),
        "can_manage_hotel_users": bool(
            getattr(getattr(request, "user", None), "is_authenticated", False)
            and (getattr(request.user, "is_superuser", False)
                 or request.user.groups.filter(name="hotel_manager").exists())
        ),
        "is_housekeeping_role": bool(
            getattr(getattr(request, "user", None), "is_authenticated", False)
            and request.user.groups.filter(name__in=("housekeeping", "housekeeping_manager")).exists()
        ),
    }
