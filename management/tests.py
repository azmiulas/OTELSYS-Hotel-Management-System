from django.test import RequestFactory, SimpleTestCase, override_settings
from django.core.exceptions import ImproperlyConfigured
from unittest.mock import patch

from .db_router import HotelDatabaseRouter
from .tenant import get_current_database, reset_current_database, set_current_database


class HotelDatabaseRouterTests(SimpleTestCase):
    def setUp(self):
        self.router = HotelDatabaseRouter()

    def test_hotel_models_route_to_selected_database(self):
        token = set_current_database("aston")
        try:
            class Meta: app_label = "hotel"
            Model = type("FakeHotelModel", (), {"_meta": Meta})
            self.assertEqual(self.router.db_for_read(Model), "aston")
            self.assertEqual(self.router.db_for_write(Model), "aston")
        finally:
            reset_current_database(token)

    def test_no_tenant_preserves_legacy_default_routing(self):
        class Meta: app_label = "hotel"
        Model = type("FakeHotelModel", (), {"_meta": Meta})
        self.assertIsNone(self.router.db_for_read(Model))
        self.assertIsNone(self.router.db_for_write(Model))

    def test_management_models_never_route_to_hotel_database(self):
        class Meta: app_label = "management"
        Model = type("FakeManagementModel", (), {"_meta": Meta})
        self.assertIsNone(self.router.db_for_read(Model))
        self.assertIsNone(self.router.db_for_write(Model))

    def test_management_migrations_are_isolated(self):
        self.assertTrue(self.router.allow_migrate("management", "management"))
        self.assertFalse(self.router.allow_migrate("default", "management"))
        self.assertFalse(self.router.allow_migrate("aston", "management"))
