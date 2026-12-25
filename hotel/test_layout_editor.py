import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import UserLayoutPreference


class ReservationLayoutPreferenceTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="layout-user", password="test-password")
        self.other_user = user_model.objects.create_user(username="other-layout-user", password="test-password")
        self.url = reverse("reservation_layout_preference")
        self.client.force_login(self.user)

    def test_get_returns_empty_layout_for_new_user(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"layout": {}})

    def test_layout_is_saved_and_loaded_for_the_signed_in_account(self):
        layout = {
            "order": {"field:guest_last_name": 1, "field:guest_first_name": 0},
            "columns": {"workspace": 42.5},
            "table_widths": {"table-0-col-0": 120},
        }
        response = self.client.post(
            self.url,
            data=json.dumps({"layout": layout}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"saved": True})
        self.assertEqual(
            UserLayoutPreference.objects.get(user=self.user, screen="reservation").layout,
            layout,
        )
        self.assertEqual(self.client.get(self.url).json(), {"layout": layout})

    def test_another_users_layout_is_not_returned(self):
        UserLayoutPreference.objects.create(
            user=self.other_user,
            screen="reservation",
            layout={"order": {"field:phone": 0}, "columns": {}, "table_widths": {}},
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"layout": {}})

    def test_invalid_layout_values_are_rejected(self):
        response = self.client.post(
            self.url,
            data=json.dumps({"layout": {"columns": {"workspace": 95}, "order": {}, "table_widths": {}}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            UserLayoutPreference.objects.filter(user=self.user, screen="reservation").exists()
        )
