from django.test import RequestFactory, SimpleTestCase, override_settings
from django.core.exceptions import ImproperlyConfigured
from types import SimpleNamespace

from .db_router import HotelDatabaseRouter
from .tenant import get_current_database, reset_current_database, set_current_database


class HotelDatabaseRouterTests(SimpleTestCase):
    def setUp(self):
        self.router = HotelDatabaseRouter()

    def test_hotel_models_route_to_selected_database(self):
        token = set_current_database("aston")
        try:
            Model = SimpleNamespace(_meta=SimpleNamespace(app_label="hotel"))
            self.assertEqual(self.router.db_for_read(Model), "aston")
            self.assertEqual(self.router.db_for_write(Model), "aston")
        finally:
            reset_current_database(token)

    def test_no_tenant_preserves_legacy_default_routing(self):
        Model = SimpleNamespace(_meta=SimpleNamespace(app_label="hotel"))
        self.assertIsNone(self.router.db_for_read(Model))
        self.assertIsNone(self.router.db_for_write(Model))

    def test_management_models_never_route_to_hotel_database(self):
        Model = SimpleNamespace(_meta=SimpleNamespace(app_label="management"))
        self.assertIsNone(self.router.db_for_read(Model))
        self.assertIsNone(self.router.db_for_write(Model))

    def test_management_migrations_are_isolated(self):
        self.assertTrue(self.router.allow_migrate("management", "management"))
        self.assertFalse(self.router.allow_migrate("default", "management"))
        self.assertFalse(self.router.allow_migrate("aston", "management"))


from unittest.mock import patch
from django.test import RequestFactory
from django.core.exceptions import ImproperlyConfigured
from .middleware import HotelDatabaseMiddleware


class HotelSelectionMiddlewareTests(SimpleTestCase):
    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "aston": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_selected_hotel_sets_and_resets_database_context(self):
        request = RequestFactory().get("/")
        request.session = {"active_hotel_slug": "aston"}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=True)
        hotel = SimpleNamespace(resolve_database=lambda: "aston")
        manager = SimpleNamespace(get=lambda **kwargs: hotel)
        query = SimpleNamespace(using=lambda alias: manager)
        observed = []

        def response(_request):
            observed.append(get_current_database())
            return "ok"

        with patch("management.middleware.Hotel.objects", query):
            middleware = HotelDatabaseMiddleware(response)
            self.assertEqual(middleware(request), "ok")

        self.assertEqual(observed, ["aston"])
        self.assertIsNone(get_current_database())

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_selected_hotel_fails_closed_without_management_database(self):
        request = RequestFactory().get("/")
        request.session = {"active_hotel_slug": "aston"}
        middleware = HotelDatabaseMiddleware(lambda _request: "legacy")
        with self.assertRaises(ImproperlyConfigured):
            middleware(request)

    def test_no_selection_preserves_legacy_cheya_route(self):
        request = RequestFactory().get("/")
        request.session = {}
        middleware = HotelDatabaseMiddleware(lambda _request: "legacy")
        self.assertEqual(middleware(request), "legacy")
