from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from .db_router import TenantDatabaseRouter
from .tenant_context import get_current_database, reset_current_database, set_current_database
from .tenant_middleware import TenantDatabaseMiddleware


class TenantDatabaseRouterTests(SimpleTestCase):
    @override_settings(
        DATABASES={"default": {}, "aston": {}, "management": {}},
        TENANT_DATABASE_ALIASES={"default", "aston"},
    )
    def test_router_uses_selected_hotel_database(self):
        router = TenantDatabaseRouter()
        token = set_current_database("aston")
        try:
            self.assertEqual(router.db_for_read(object), "aston")
            self.assertEqual(router.db_for_write(object), "aston")
        finally:
            reset_current_database(token)
        self.assertEqual(router.db_for_read(object), "default")

    def test_aston_metadata_is_never_created_in_cheya_or_management(self):
        router = TenantDatabaseRouter()
        self.assertFalse(router.allow_migrate("default", "hotel", "astonroommetadata"))
        self.assertTrue(router.allow_migrate("aston", "hotel", "astonroommetadata"))
        self.assertFalse(router.allow_migrate("management", "hotel", "astonroommetadata"))

    @override_settings(
        DATABASES={"default": {}, "aston": {}},
        TENANT_DATABASE_ALIASES={"default", "aston"},
        DEBUG=True,
        ALLOWED_HOSTS=["localhost"],
    )
    def test_query_selection_sets_tenant_and_signed_cookie(self):
        request = RequestFactory().get("/login/?hotel=aston", HTTP_HOST="localhost")
        middleware = TenantDatabaseMiddleware(
            lambda req: HttpResponse(req.tenant_database)
        )
        response = middleware(request)
        self.assertEqual(response.content, b"aston")
        self.assertIn("otelsys_tenant", response.cookies)
        self.assertEqual(get_current_database(), "default")
