from .exchange_rates import refresh_tcmb_rates_in_background


class TCMBBackgroundRefreshMiddleware:
    """Keep TCMB rates warm for every screen without delaying requests."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        refresh_tcmb_rates_in_background()
        return self.get_response(request)
