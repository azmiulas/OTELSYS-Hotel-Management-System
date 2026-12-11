from django.conf import settings
from django.utils import translation


class DefaultTurkishLanguageMiddleware:
    """Use Turkish by default; respect an explicitly selected language cookie."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        language_cookie = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")
        if language_cookie not in request.COOKIES:
            language = settings.LANGUAGE_CODE
            translation.activate(language)
            request.LANGUAGE_CODE = language
        response = self.get_response(request)
        return response
