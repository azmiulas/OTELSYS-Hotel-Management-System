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


from django.test import override_settings
from django.core.exceptions import ImproperlyConfigured
from unittest.mock import patch
from .models import Hotel


class HotelDatabaseResolutionTests(SimpleTestCase):
    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "aston": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_hotel_cannot_resolve_to_default_cheya_database(self):
        hotel = Hotel(
            name="Misconfigured hotel",
            slug="misconfigured",
            database_alias="default",
            connection_env="DATABASE_URL_DEFAULT",
        )
        with patch.dict("os.environ", {"DATABASE_URL_DEFAULT": "sqlite:///unused"}):
            with self.assertRaises(ImproperlyConfigured):
                hotel.resolve_database()

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "aston": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_hotel_cannot_resolve_to_central_management_database(self):
        hotel = Hotel(
            name="Misconfigured hotel",
            slug="misconfigured",
            database_alias="management",
            connection_env="DATABASE_URL_MANAGEMENT",
        )
        with patch.dict("os.environ", {"DATABASE_URL_MANAGEMENT": "sqlite:///unused"}):
            with self.assertRaises(ImproperlyConfigured):
                hotel.resolve_database()

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "aston": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_aston_resolves_only_through_its_dedicated_connection(self):
        hotel = Hotel(
            name="Aston Hotel Taksim",
            slug="aston",
            database_alias="aston",
            connection_env="DATABASE_URL_ASTON",
        )
        with patch.dict("os.environ", {"DATABASE_URL_ASTON": "sqlite:///aston"}):
            self.assertEqual(hotel.resolve_database(), "aston")

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "aston": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_aston_requires_its_dedicated_environment_variable(self):
        hotel = Hotel(
            name="Aston Hotel Taksim",
            slug="aston",
            database_alias="aston",
            connection_env="DATABASE_URL_ASTON",
        )
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ImproperlyConfigured):
                hotel.resolve_database()


import unittest
from django.conf import settings
from django.db import connections
from django.test import TransactionTestCase


@unittest.skipUnless(
    "aston" in settings.DATABASES,
    "A dedicated Aston database alias is required for physical isolation tests.",
)
class TenantDatabasePhysicalIsolationTests(TransactionTestCase):
    databases = "__all__"
    table_name = "management_tenant_isolation_probe"

    def setUp(self):
        for alias in ("default", "aston"):
            with connections[alias].cursor() as cursor:
                cursor.execute(
                    f"CREATE TABLE IF NOT EXISTS {self.table_name} "
                    "(marker VARCHAR(64) NOT NULL)"
                )
                cursor.execute(f"DELETE FROM {self.table_name}")

    def test_aston_operational_write_is_not_visible_in_cheya_default_database(self):
        with connections["aston"].cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {self.table_name} (marker) VALUES (%s)",
                ["aston-only"],
            )
        with connections["default"].cursor() as cursor:
            cursor.execute(
                f"SELECT COUNT(*) FROM {self.table_name} WHERE marker = %s",
                ["aston-only"],
            )
            self.assertEqual(cursor.fetchone()[0], 0)

    def test_cheya_default_write_is_not_visible_in_aston_operational_database(self):
        with connections["default"].cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {self.table_name} (marker) VALUES (%s)",
                ["default-only"],
            )
        with connections["aston"].cursor() as cursor:
            cursor.execute(
                f"SELECT COUNT(*) FROM {self.table_name} WHERE marker = %s",
                ["default-only"],
            )
            self.assertEqual(cursor.fetchone()[0], 0)
