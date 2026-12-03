import os
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Guest, Reservation, Room
from .services import reservation_is_active, room_reservation_for_today


class ReservationWorkflowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="frontdesk", password="secure-pass-123")
        self.room = Room.objects.get(number="100A")
        self.client.force_login(self.user)
        self.today = timezone.localdate()

    def create_reservation(self, **overrides):
        defaults = {
            "reservation_id": "1000",
            "guest_first_name": "Ada",
            "guest_last_name": "Yilmaz",
            "room": self.room,
            "room_type": self.room.room_type,
            "check_in": timezone.localdate() + timedelta(days=1),
            "check_out": timezone.localdate() + timedelta(days=3),
            "price": Decimal("120.00"),
        }
        defaults.update(overrides)
        return Reservation.objects.create(**defaults)

    def guest_data(self, **overrides):
        data = {
            "citizenship": Guest.Citizenship.FOREIGN,
            "nationality": "Almanya",
            "document_number": "TEST-DOCUMENT",
            "document_type": "Pasaport",
            "title": "Bay",
            "last_name": "Yilmaz",
            "first_name": "Ada",
            "birth_date": "1990-01-01",
            "marital_status": "Bekar",
            "gender": "Erkek",
            "residence_address": "Test adresi",
            "birthplace": "Berlin",
        }
        data.update(overrides)
        return data

    def guest_formset(self, *guests):
        data = {
            "form-TOTAL_FORMS": str(len(guests)),
            "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "1",
            "form-MAX_NUM_FORMS": "50",
        }
        for index, guest in enumerate(guests):
            data.update({f"form-{index}-{key}": value for key, value in guest.items()})
        return data

    def test_operational_pages_require_login(self):
        self.client.logout()
        response = self.client.get(reverse("rooms"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('rooms')}")

    def test_create_reservation_and_reject_overlapping_room_dates(self):
        self.create_reservation()
        response = self.client.post(
            reverse("reservation_create"),
            {
                "guest_first_name": "Mina",
                "guest_last_name": "Kaya",
                "room": self.room.pk,
                "room_type": self.room.room_type,
                "room_count": "1",
                "guest_count": "2",
                "children_count": "0",
                "board": "Oda kahvaltı",
                "price": "120.00",
                "currency": "TRY",
                "check_in": (self.today + timedelta(days=2)).isoformat(),
                "check_out": (self.today + timedelta(days=4)).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "bu oda için aktif bir rezervasyon var")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_create_reservation_and_render_dashboard_list_and_detail(self):
        response = self.client.post(
            reverse("reservation_create"),
            {
                "guest_first_name": "Mina",
                "guest_last_name": "Kaya",
                "room": self.room.pk,
                "room_type": self.room.room_type,
                "room_count": "1",
                "guest_count": "2",
                "children_count": "0",
                "board": "Oda kahvaltı",
                "price": "120.00",
                "currency": "TRY",
                "check_in": (self.today + timedelta(days=1)).isoformat(),
                "check_out": (self.today + timedelta(days=3)).isoformat(),
            },
        )
        reservation = Reservation.objects.get()
        self.assertEqual(reservation.reservation_id, "1000")
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))

        dashboard = self.client.get(reverse("rooms"))
        self.assertContains(dashboard, "100A")
        self.assertContains(dashboard, "Mina Kaya")
        self.assertContains(self.client.get(reverse("reservation_list")), "Mina Kaya")
        self.assertContains(
            self.client.get(reverse("reservation_detail", args=[reservation.pk])),
            "Check-in yap",
        )

    def test_check_in_and_check_out_follow_legacy_status_rules(self):
        reservation = self.create_reservation()
        response = self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset(self.guest_data()),
        )
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)

        self.client.post(reverse("check_out", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        self.assertIsNotNone(reservation.checked_out_at)

        self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset(self.guest_data()),
        )
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        self.assertEqual(reservation.guests.count(), 1)

    def test_check_in_requires_guest_details_and_valid_turkish_identity(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        self.assertContains(self.client.get(url), "Misafir bilgileri")

        response = self.client.post(url, self.guest_formset(self.guest_data(
            citizenship=Guest.Citizenship.TURKISH, turkish_identity_number="123",
        )))
        self.assertContains(response, "11 haneli T.C. kimlik numarası girin.")
        self.assertContains(response, "T.C. vatandaşları için bu alan zorunludur.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertFalse(reservation.guests.exists())

        self.client.post(url, {})
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)

    def test_multiple_guests_at_check_in_and_add_guest_later(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        response = self.client.post(url, self.guest_formset(
            self.guest_data(),
            self.guest_data(first_name="Deniz", citizenship=Guest.Citizenship.TURKISH,
                            turkish_identity_number="12345678901",
                            registry_province="Ankara", registry_district="Çankaya"),
        ))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.guests.count(), 2)

        response = self.client.post(url, self.guest_formset(self.guest_data(first_name="Mina")))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(reservation.guests.count(), 3)

    def test_guest_batch_is_atomic_when_one_guest_is_invalid(self):
        reservation = self.create_reservation()
        self.client.post(reverse("check_in", args=[reservation.pk]), self.guest_formset(
            self.guest_data(), self.guest_data(first_name=""),
        ))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertEqual(reservation.guests.count(), 0)

    def test_room_actions_match_reservation_status(self):
        reservation = self.create_reservation()
        response = self.client.get(reverse("rooms"))
        self.assertContains(response, "Hızlı Check-in")
        self.assertContains(response, reverse("check_in", args=[reservation.pk]))
        self.assertContains(response, "Walk-in (rezervasyon oluştur)")

    def test_room_state_keeps_checked_in_guest_and_hides_checked_out(self):
        current = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        later = self.create_reservation(
            reservation_id="1001",
            status=Reservation.Status.RESERVED,
            check_in=self.today + timedelta(days=2),
            check_out=self.today + timedelta(days=4),
        )
        self.assertEqual(room_reservation_for_today([later, current], self.today), current)

        current.status = Reservation.Status.CHECKED_OUT
        current.save(update_fields=["status"])
        self.assertEqual(room_reservation_for_today([current, later], self.today), later)

    def test_reserved_room_is_active_through_checkout_day(self):
        reservation = self.create_reservation(check_out=self.today)
        self.assertTrue(reservation_is_active(reservation, self.today))
        reservation.status = Reservation.Status.CHECKED_OUT
        self.assertFalse(reservation_is_active(reservation, self.today))


class BootstrapAdminCommandTests(TestCase):
    def test_bootstrap_creates_admin_from_environment(self):
        variables = {
            "DJANGO_BOOTSTRAP_ADMIN_USERNAME": "firstadmin",
            "DJANGO_BOOTSTRAP_ADMIN_EMAIL": "admin@example.com",
            "DJANGO_BOOTSTRAP_ADMIN_PASSWORD": "A-strong-password-935!",
        }
        with patch.dict(os.environ, variables):
            call_command("bootstrap_admin", stdout=StringIO())

        admin = get_user_model().objects.get(username="firstadmin")
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.check_password(variables["DJANGO_BOOTSTRAP_ADMIN_PASSWORD"]))

    def test_bootstrap_requires_credentials_when_no_admin_exists(self):
        variables = {
            "DJANGO_BOOTSTRAP_ADMIN_USERNAME": "",
            "DJANGO_BOOTSTRAP_ADMIN_EMAIL": "",
            "DJANGO_BOOTSTRAP_ADMIN_PASSWORD": "",
        }
        with patch.dict(os.environ, variables):
            with self.assertRaises(CommandError):
                call_command("bootstrap_admin", stdout=StringIO(), stderr=StringIO())
