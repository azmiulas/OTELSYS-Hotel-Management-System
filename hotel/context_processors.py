from django.utils import timezone
from django.conf import settings

from .night_audit import current_business_day


def business_day(request):
    return {
        "business_day": current_business_day(),
        "local_datetime": timezone.localtime(),
        "tenant_database": getattr(request, "tenant_database", "default"),
        "tenant_choices": sorted(getattr(settings, "TENANT_DATABASE_ALIASES", {"default"})),
    }
