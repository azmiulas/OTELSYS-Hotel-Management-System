from django.utils import timezone

from .night_audit import current_business_day


def business_day(request):
    return {
        "business_day": current_business_day(),
        "local_datetime": timezone.localtime(),
    }
