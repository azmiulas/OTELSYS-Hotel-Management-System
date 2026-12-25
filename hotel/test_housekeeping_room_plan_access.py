from django.contrib.auth.models import Group, User
from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from .role_middleware import RoleAccessMiddleware


class HousekeepingRoomPlanAccessTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username="housekeeping-test", password="test-password")
        self.user.groups.add(Group.objects.create(name="housekeeping"))
        self.middleware = RoleAccessMiddleware(lambda request: HttpResponse("ok"))

    def request_as_housekeeper(self, path, method="get"):
        request = getattr(self.factory, method)(path)
        request.user = self.user
        return self.middleware(request)

    def test_housekeeping_can_open_shared_room_plan(self):
        response = self.request_as_housekeeper("/rooms/")
        self.assertEqual(response.status_code, 200)

    def test_housekeeping_cannot_open_other_room_operations(self):
        response = self.request_as_housekeeper("/rooms/123/transfer/")
        self.assertEqual(response.status_code, 403)

    def test_housekeeping_can_update_housekeeping_status(self):
        response = self.request_as_housekeeper("/rooms/123/housekeeping/", method="post")
        self.assertEqual(response.status_code, 200)

    def test_housekeeping_can_log_out(self):
        response = self.request_as_housekeeper("/accounts/logout/", method="post")
        self.assertEqual(response.status_code, 200)
