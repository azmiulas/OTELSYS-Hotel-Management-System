from types import SimpleNamespace

from django.conf import settings
from django.core import signing
from django.test import RequestFactory, SimpleTestCase, override_settings

from .tenant_views import switch_hotel


class TenantHotelSwitchTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @override_settings(
        DEBUG=False,
        DATABASES={"default": {}, "aston": {}},
        TENANT_DATABASE_ALIASES={"default", "aston"},
        TENANT_COOKIE_NAME="otelsys_tenant",
        TENANT_COOKIE_MAX_AGE=3600,
    )
    def test_superuser_switch_sets_signed_cookie_and_requires_login_again(self):
        request = self.factory.post("/hotel/switch/", {"hotel": "aston"})
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=True)
        request.tenant_database = "default"

        response = switch_hotel(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/accounts/login/")
        cookie = response.cookies["otelsys_tenant"]
        self.assertTrue(cookie["httponly"])
        self.assertTrue(cookie["secure"])
        self.assertEqual(
            signing.loads(cookie.value, salt="otelsys.tenant-selection"),
            "aston",
        )

    def test_get_after_login_redirects_to_rooms_in_selected_tenant(self):
        request = self.factory.get("/hotel/switch/")
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=True)

        response = switch_hotel(request)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    @override_settings(
        DATABASES={"default": {}, "aston": {}},
        TENANT_DATABASE_ALIASES={"default", "aston"},
    )
    def test_non_superuser_cannot_switch_hotel(self):
        request = self.factory.post("/hotel/switch/", {"hotel": "aston"})
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=False)
        request.tenant_database = "default"

        response = switch_hotel(request)

        self.assertEqual(response.status_code, 403)

    @override_settings(
        DATABASES={"default": {}},
        TENANT_DATABASE_ALIASES={"default"},
    )
    def test_unconfigured_hotel_is_rejected(self):
        request = self.factory.post("/hotel/switch/", {"hotel": "aston"})
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=True)
        request.tenant_database = "default"

        response = switch_hotel(request)

        self.assertEqual(response.status_code, 400)
