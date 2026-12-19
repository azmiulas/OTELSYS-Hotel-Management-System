from datetime import datetime, timedelta
from threading import Thread
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from django.core.cache import cache
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import CURRENCY_CHOICES


TCMB_RATES_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
TCMB_ARCHIVE_URL = "https://www.tcmb.gov.tr/kurlar/{period}/{filename}.xml"
TCMB_CURRENCIES = {code for code, _label in CURRENCY_CHOICES if code != "TRY"}
CACHE_SECONDS = 3600
LAST_KNOWN_CACHE_SECONDS = 7 * 24 * 60 * 60


class TCMBRateUnavailable(Exception):
    pass


def _cached_fallback(cache_key):
    last_known = cache.get("tcmb_latest_published_rates")
    if not last_known:
        return None
    result = {**last_known, "is_fallback": True}
    cache.set(cache_key, result, CACHE_SECONDS)
    return result



def _fetch_last_business_day_rates():
    """Fetch the latest available TCMB bulletin on or before today."""
    today = timezone.localdate()
    for days_back in range(1, 15):
        rate_date = today - timedelta(days=days_back)
        url = TCMB_ARCHIVE_URL.format(
            period=rate_date.strftime("%Y%m"),
            filename=rate_date.strftime("%d%m%Y"),
        )
        try:
            with urlopen(Request(url, headers={"User-Agent": "OTELSYS/1.0"}), timeout=3) as response:
                xml_data = response.read(1_000_001)
        except HTTPError as error:
            if error.code == 404:
                continue
            continue
        except (HTTPException, URLError, TimeoutError, OSError):
            continue
        if len(xml_data) > 1_000_000:
            continue
        try:
            root = ElementTree.fromstring(xml_data)
            published_date = datetime.strptime(root.attrib["Tarih"], "%d.%m.%Y").date()
        except (ElementTree.ParseError, KeyError, ValueError):
            continue
        rates = {"TRY": Decimal("1")}
        for currency in root.findall("Currency"):
            code = currency.attrib.get("CurrencyCode")
            value = currency.findtext("ForexBuying")
            if code not in TCMB_CURRENCIES or not value:
                continue
            try:
                rate = Decimal(value.strip())
            except InvalidOperation:
                continue
            if rate.is_finite() and rate > 0:
                rates[code] = rate
        if TCMB_CURRENCIES.issubset(rates):
            result = {"rates": rates, "published_date": published_date, "is_fallback": True}
            cache.set("tcmb_latest_published_rates", result, LAST_KNOWN_CACHE_SECONDS)
            cache.set(f"tcmb_doviz_alis_{today.isoformat()}", result, CACHE_SECONDS)
            return result
    return _cached_fallback(f"tcmb_doviz_alis_{today.isoformat()}")


def get_tcmb_rates(force_refresh=False):
    cache_key = f"tcmb_doviz_alis_{timezone.localdate().isoformat()}"
    cached = cache.get(cache_key)
    if cached and not force_refresh:
        return cached

    # User-facing requests never wait on TCMB. Only the scheduled refresh
    # endpoint passes force_refresh=True; ordinary reads use today's cache
    # or the last known published rates and otherwise fail immediately.
    if not force_refresh:
        fallback = _cached_fallback(cache_key)
        if fallback:
            return fallback
        raise TCMBRateUnavailable(_("Henüz kayıtlı TCMB kuru yok. Arka plan güncellemesini bekleyin."))

    request = Request(TCMB_RATES_URL, headers={"User-Agent": "OTELSYS/1.0"})
    try:
        with urlopen(request, timeout=3) as response:
            xml_data = response.read(1_000_001)
    except (HTTPException, URLError, TimeoutError, OSError) as error:
        fallback = _fetch_last_business_day_rates()
        if fallback:
            return fallback
        raise TCMBRateUnavailable(_("Güncel TCMB kurları alınamadı; son TCMB iş günü kuru da bulunamadı.")) from error

    if len(xml_data) > 1_000_000:
        fallback = _cached_fallback(cache_key)
        if fallback:
            return fallback
        raise TCMBRateUnavailable(_("TCMB kur yanıtı beklenen boyutu aştı."))
    try:
        root = ElementTree.fromstring(xml_data)
        published_date = datetime.strptime(root.attrib["Tarih"], "%d.%m.%Y").date()
    except (ElementTree.ParseError, KeyError, ValueError) as error:
        fallback = _cached_fallback(cache_key)
        if fallback:
            return fallback
        raise TCMBRateUnavailable(_("TCMB kur yanıtı okunamadı.")) from error

    rates = {"TRY": Decimal("1")}
    for currency in root.findall("Currency"):
        code = currency.attrib.get("CurrencyCode")
        if code not in TCMB_CURRENCIES:
            continue
        value = currency.findtext("ForexBuying")
        if not value:
            continue
        try:
            rate = Decimal(value.strip())
        except InvalidOperation:
            continue
        if rate.is_finite() and rate > 0:
            rates[code] = rate

    missing = TCMB_CURRENCIES - rates.keys()
    if missing:
        fallback = _cached_fallback(cache_key)
        if fallback:
            return fallback
        raise TCMBRateUnavailable(
            _("TCMB döviz alış kuru bulunamadı: %(currencies)s.") % {"currencies": ", ".join(sorted(missing))}
        )

    result = {
        "rates": rates,
        "published_date": published_date,
        "is_fallback": published_date < timezone.localdate(),
    }
    cache.set(cache_key, result, CACHE_SECONDS)
    cache.set("tcmb_latest_published_rates", result, LAST_KNOWN_CACHE_SECONDS)
    return result



def refresh_tcmb_rates_in_background():
    """Refresh TCMB only on demand, without blocking the user's request."""
    cache_key = f"tcmb_doviz_alis_{timezone.localdate().isoformat()}"
    if cache.get(cache_key):
        return False

    lock_key = "tcmb_rates_background_refresh_lock"
    if not cache.add(lock_key, True, timeout=300):
        return False

    def refresh():
        try:
            get_tcmb_rates(force_refresh=True)
        except TCMBRateUnavailable:
            # Keep using the last known published rates, if available.
            pass
        finally:
            cache.delete(lock_key)

    try:
        Thread(target=refresh, name="otelsys-tcmb-refresh", daemon=True).start()
    except RuntimeError:
        cache.delete(lock_key)
        return False
    return True


def get_tcmb_rate(currency):
    if currency == "TRY":
        return Decimal("1"), None
    if currency not in TCMB_CURRENCIES:
        raise TCMBRateUnavailable(_("%(currency)s için TCMB döviz alış kuru bulunamadı.") % {"currency": currency})
    result = get_tcmb_rates()
    try:
        return result["rates"][currency], result["published_date"]
    except KeyError as error:
        raise TCMBRateUnavailable(_("%(currency)s için TCMB döviz alış kuru bulunamadı.") % {"currency": currency}) from error


def get_tcmb_rate_for_date(currency, target_date):
    if currency == "TRY":
        return Decimal("1"), None
    if currency not in TCMB_CURRENCIES:
        raise TCMBRateUnavailable(_("%(currency)s için TCMB döviz alış kuru bulunamadı.") % {"currency": currency})

    # One archive download contains every currency. Cache the complete daily
    # rate table so EUR/USD (and other currencies) do not download the same
    # TCMB XML separately while a folio is being rendered.
    daily_cache_key = f"tcmb_doviz_alis_all_{target_date.isoformat()}"
    daily_rates = cache.get(daily_cache_key)
    if daily_rates is None:
        daily_rates = None
        for days_back in range(11):
            rate_date = target_date - timedelta(days=days_back)
            url = TCMB_ARCHIVE_URL.format(
                period=rate_date.strftime("%Y%m"),
                filename=rate_date.strftime("%d%m%Y"),
            )
            try:
                with urlopen(Request(url, headers={"User-Agent": "OTELSYS/1.0"}), timeout=3) as response:
                    xml_data = response.read(1_000_001)
            except HTTPError as error:
                if error.code == 404:
                    continue
                raise TCMBRateUnavailable(
                    _("%(currency)s için %(date)s tarihli TCMB kuru bulunamadı.") % {
                        "currency": currency, "date": target_date.strftime("%d.%m.%Y"),
                    }
                ) from error
            except (HTTPException, URLError, TimeoutError, OSError) as error:
                raise TCMBRateUnavailable(
                    _("%(currency)s için %(date)s tarihli TCMB kuru bulunamadı.") % {
                        "currency": currency, "date": target_date.strftime("%d.%m.%Y"),
                    }
                ) from error
            if len(xml_data) > 1_000_000:
                continue
            try:
                root = ElementTree.fromstring(xml_data)
                published_date = datetime.strptime(root.attrib["Tarih"], "%d.%m.%Y").date()
            except (ElementTree.ParseError, KeyError, ValueError):
                continue
            if published_date > target_date:
                continue
            parsed_rates = {}
            for currency_node in root.findall("Currency"):
                code = currency_node.attrib.get("CurrencyCode")
                value = currency_node.findtext("ForexBuying")
                if code not in TCMB_CURRENCIES or not value:
                    continue
                try:
                    rate = Decimal(value.strip())
                except InvalidOperation:
                    continue
                if rate.is_finite() and rate > 0:
                    parsed_rates[code] = rate
            daily_rates = (parsed_rates, published_date)
            cache.set(daily_cache_key, daily_rates, LAST_KNOWN_CACHE_SECONDS)
            break

    if daily_rates:
        rates, published_date = daily_rates
        if currency in rates:
            result = (rates[currency], published_date)
            cache.set(f"tcmb_doviz_alis_{currency}_{target_date.isoformat()}", result, LAST_KNOWN_CACHE_SECONDS)
            return result

    raise TCMBRateUnavailable(
        _("%(currency)s için %(date)s tarihli TCMB kuru bulunamadı.") % {
            "currency": currency, "date": target_date.strftime("%d.%m.%Y"),
        }
    )
