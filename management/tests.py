from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory, SimpleTestCase, override_settings

from .db_router import HotelDatabaseRouter
from .middleware import HotelDatabaseMiddleware
from .models import Hotel
from .tenant import get_current_database, reset_current_database, set_current_database


class HotelDatabaseRouterTests(SimpleTestCase):
    def setUp(self):
        self.router = HotelDatabaseRouter()

    def test_hotel_models_route_to_selected_database(self):
        token = set_current_database("aston")
        try:
            model = SimpleNamespace(_meta=SimpleNamespace(app_label="hotel"))
            self.assertEqual(self.router.db_for_read(model), "aston")
            self.assertEqual(self.router.db_for_write(model), "aston")
        finally:
            reset_current_database(token)

    def test_no_tenant_preserves_legacy_default_routing(self):
        model = SimpleNamespace(_meta=SimpleNamespace(app_label="hotel"))
        self.assertIsNone(self.router.db_for_read(model))
        self.assertIsNone(self.router.db_for_write(model))

    def test_management_models_route_to_central_database(self):
        model = SimpleNamespace(_meta=SimpleNamespace(app_label="management"))
        self.assertEqual(self.router.db_for_read(model), "management")
        self.assertEqual(self.router.db_for_write(model), "management")

    def test_management_migrations_are_isolated(self):
        self.assertTrue(self.router.allow_migrate("management", "management"))
        self.assertFalse(self.router.allow_migrate("default", "management"))
        self.assertFalse(self.router.allow_migrate("aston", "management"))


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

        with patch("management.middleware.Hotel.objects", query), patch(
            "management.middleware.transaction.atomic", return_value=nullcontext()
        ):
            middleware = HotelDatabaseMiddleware(response)
            self.assertEqual(middleware(request), "ok")

        self.assertEqual(observed, ["aston"])
        self.assertIsNone(get_current_database())

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "aston": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_selected_hotel_rechecks_non_superuser_membership(self):
        from django.core.exceptions import PermissionDenied

        request = RequestFactory().get("/")
        request.session = {"active_hotel_slug": "aston"}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=False, pk=42)
        hotel = SimpleNamespace(resolve_database=lambda: "aston")
        hotel_manager = SimpleNamespace(get=lambda **kwargs: hotel)
        hotel_query = SimpleNamespace(using=lambda alias: hotel_manager)
        access_query = SimpleNamespace(
            using=lambda alias: SimpleNamespace(
                filter=lambda **kwargs: SimpleNamespace(exists=lambda: False)
            )
        )
        with patch("management.middleware.Hotel.objects", hotel_query), patch(
            "management.middleware.HotelUserAccess.objects", access_query
        ):
            with self.assertRaises(PermissionDenied):
                HotelDatabaseMiddleware(lambda _request: "must not reach tenant")(request)
        self.assertNotIn("active_hotel_slug", request.session)

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_selected_hotel_fails_closed_without_management_database(self):
        request = RequestFactory().get("/")
        request.session = {"active_hotel_slug": "aston"}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=True)
        middleware = HotelDatabaseMiddleware(lambda _request: "legacy")
        with self.assertRaises(ImproperlyConfigured):
            middleware(request)

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_hotel_account_without_selection_is_sent_to_selector(self):
        request = RequestFactory().get("/")
        request.session = {"hotel_account_requires_selection": True}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=False, pk=42)
        response = HotelDatabaseMiddleware(lambda _request: "legacy")(request)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/hotels/")

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_legacy_account_without_selection_never_queries_management_database(self):
        request = RequestFactory().get("/")
        request.session = {}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=False, pk=42)
        with patch("management.middleware.Hotel.objects") as hotel_manager:
            response = HotelDatabaseMiddleware(lambda _request: "legacy")(request)
        self.assertEqual(response, "legacy")
        hotel_manager.using.assert_not_called()

    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_central_user_without_selection_is_sent_to_selector(self):
        request = RequestFactory().get("/")
        request.session = {}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=True)
        response = HotelDatabaseMiddleware(lambda _request: "legacy")(request)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/hotels/")

    def test_central_paths_remain_accessible_without_hotel_selection(self):
        request = RequestFactory().get("/hotels/")
        request.session = {}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=True)
        response = HotelDatabaseMiddleware(lambda _request: "central")(request)
        self.assertEqual(response, "central")

    def test_no_selection_preserves_legacy_cheya_route(self):
        request = RequestFactory().get("/")
        request.session = {}
        middleware = HotelDatabaseMiddleware(lambda _request: "legacy")
        self.assertEqual(middleware(request), "legacy")


    @override_settings(DATABASES={
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        "management": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
    })
    def test_legacy_user_request_does_not_touch_central_database(self):
        request = RequestFactory().get("/")
        request.session = {}
        request.user = SimpleNamespace(is_authenticated=True, is_superuser=False, pk=42)
        with patch("management.middleware.HotelUserAccess.objects") as access_manager:
            response = HotelDatabaseMiddleware(lambda _request: "legacy")(request)
        self.assertEqual(response, "legacy")
        access_manager.using.assert_not_called()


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
