import json
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.utils.translation import gettext as _


HOTEL_SEARCH_QUERY = "Cheya Hotel & Suites Beşiktaş İstanbul"
SERPAPI_ENDPOINT = "https://serpapi.com/search.json"
CACHE_SECONDS = 15 * 60


class OnlineRateUnavailable(Exception):
    pass


def _positive_rate(value):
    if value is None:
        return None
    try:
        rate = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return rate if rate.is_finite() and rate > 0 else None


def _property_rates(properties):
    matching = [
        item for item in properties
        if isinstance(item, dict)
        and "cheya" in str(item.get("name", "")).casefold()
    ]
    if not matching:
        raise OnlineRateUnavailable(
            _("Fiyat sağlayıcısı Cheya Hotel & Suites Beşiktaş için eşleşen bir otel bulamadı.")
        )

    property_result = matching[0]
    offers = []
    prices = property_result.get("prices")
    if isinstance(prices, list):
        for price in prices:
            if not isinstance(price, dict):
                continue
            rate_per_night = price.get("rate_per_night")
            if isinstance(rate_per_night, dict):
                rate = _positive_rate(rate_per_night.get("extracted_lowest"))
                source = str(price.get("source", "")).strip()
                if rate is not None:
                    offers.append({"source": source, "rate": rate})

    if not offers:
        rate_per_night = property_result.get("rate_per_night")
        if isinstance(rate_per_night, dict):
            rate = _positive_rate(rate_per_night.get("extracted_lowest"))
            if rate is not None:
                offers.append({"source": "", "rate": rate})

    if not offers:
        raise OnlineRateUnavailable(
            _("Fiyat sağlayıcısı bu otel ve tarih aralığı için fiyat teklifi döndürmedi.")
        )

    average = sum((offer["rate"] for offer in offers), Decimal("0")) / len(offers)
    return {
        "property_name": str(property_result.get("name", HOTEL_SEARCH_QUERY)),
        "average_rate": average.quantize(Decimal("0.01")),
        "offer_count": len(offers),
        "sources": sorted({offer["source"] for offer in offers if offer["source"]}),
    }


def search_online_hotel_rates(check_in, check_out, adults):
    api_key = getattr(settings, "SERPAPI_API_KEY", "")
    if not api_key:
        raise OnlineRateUnavailable(
            _("Çevrimiçi fiyat sorgusu ayarlı değil. Sunucuda SERPAPI_API_KEY tanımlayın.")
        )

    cache_key = (
        f"hotel-rates:{check_in.isoformat()}:{check_out.isoformat()}:{adults}"
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    query = urlencode({
        "engine": "google_hotels",
        "q": HOTEL_SEARCH_QUERY,
        "check_in_date": check_in.isoformat(),
        "check_out_date": check_out.isoformat(),
        "adults": adults,
        "currency": "TRY",
        "api_key": api_key,
    })
    request = Request(f"{SERPAPI_ENDPOINT}?{query}", headers={
        "Accept": "application/json",
        "User-Agent": "OTELSYS/1.0",
    })
    try:
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise OnlineRateUnavailable(
            _("Çevrimiçi fiyat sağlayıcısına şu anda ulaşılamıyor; daha sonra tekrar deneyin.")
        ) from error

    if not isinstance(payload, dict):
        raise OnlineRateUnavailable(_("Fiyat sağlayıcısından geçersiz yanıt alındı."))
    if payload.get("error"):
        raise OnlineRateUnavailable(
            _("Fiyat sağlayıcısı sorguyu tamamlayamadı; API ayarınızı kontrol edin.")
        )

    properties = payload.get("properties")
    if not isinstance(properties, list):
        raise OnlineRateUnavailable(_("Fiyat sağlayıcısından geçersiz yanıt alındı."))
    result = _property_rates(properties)
    cache.set(cache_key, result, CACHE_SECONDS)
    return result
