from datetime import date, timedelta

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from hotel.models import Customer, Guest, Reservation, ReservationActivityLog
from hotel.services import sync_customer_to_active_guests, sync_guest_to_customer


class GuestCustomerSynchronizationTests(TestCase):
    def setUp(self):
        today = date.today()
        self.reservation = Reservation.objects.create(
            reservation_id="SYNC-TEST-1",
            room_type="STD",
            check_in=today,
            check_out=today + timedelta(days=3),
        )
        self.customer = Customer.objects.create(
            first_name="AYSE",
            last_name="YILMAZ",
            nationality="TC",
            turkish_identity_number="12345678901",
            document_type="Nüfus Hüviyet Cüzdanı",
            vehicle_plate="34ABC123",
        )

    def make_guest(self, **overrides):
        values = {
            "reservation": self.reservation,
            "customer": self.customer,
            "first_name": "AYSE",
            "last_name": "YILMAZ",
            "nationality": "TC",
            "turkish_identity_number": "12345678901",
            "document_type": "Nüfus Hüviyet Cüzdanı",
            "vehicle_plate": "34ABC123",
            "check_in_date": date.today(),
            "check_out_date": date.today() + timedelta(days=2),
        }
        values.update(overrides)
        return Guest.objects.create(**values)

    def test_customer_changes_update_active_guest_snapshot(self):
        guest = self.make_guest()
        self.customer.first_name = "ZEYNEP"
        self.customer.last_name = "KAYA"
        self.customer.vehicle_plate = "06XYZ06"
        self.customer.save()

        changed = sync_customer_to_active_guests(self.customer, today=date.today())
        guest.refresh_from_db()

        self.assertEqual(changed, 1)
        self.assertEqual((guest.first_name, guest.last_name), ("ZEYNEP", "KAYA"))
        self.assertEqual(guest.vehicle_plate, "06XYZ06")

    def test_customer_changes_never_rewrite_checked_out_history(self):
        historical = self.make_guest(
            checked_out_at=timezone.now(),
            check_out_date=date.today() - timedelta(days=1),
        )
        self.customer.first_name = "NEWNAME"
        self.customer.save()

        sync_customer_to_active_guests(self.customer, today=date.today())
        historical.refresh_from_db()

        self.assertEqual(historical.first_name, "AYSE")
        self.assertEqual(historical.last_name, "YILMAZ")

    def test_guest_without_customer_can_create_and_link_customer(self):
        guest = self.make_guest(customer=None, first_name="MEHMET", last_name="DEMIR")
        customer = sync_guest_to_customer(guest)

        guest.refresh_from_db()
        self.assertIsNotNone(guest.customer_id)
        self.assertEqual(guest.customer_id, customer.pk)
        self.assertEqual((customer.first_name, customer.last_name), ("MEHMET", "DEMIR"))
        self.assertEqual(customer.vehicle_plate, "34ABC123")

    def test_guest_changes_update_existing_customer_master(self):
        guest = self.make_guest(first_name="MEHMET", last_name="DEMIR")
        customer = sync_guest_to_customer(guest, self.customer)

        self.assertEqual(customer.pk, self.customer.pk)
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.first_name, self.customer.last_name), ("MEHMET", "DEMIR"))

    def test_editing_existing_guest_name_logs_rename_without_creating_guest(self):
        guest = self.make_guest()
        user = get_user_model().objects.create_user(username="folio-editor", password="test-password")
        self.client.force_login(user)

        response = self.client.post(
            reverse("reservation_guest_field", args=[self.reservation.pk, guest.pk]),
            {"field": "first_name", "value": "MEHMET", "expected": "AYSE"},
        )

        self.assertEqual(response.status_code, 200)
        guest.refresh_from_db()
        self.assertEqual((guest.first_name, guest.last_name), ("MEHMET", "YILMAZ"))
        self.assertEqual(self.reservation.guests.count(), 1)
        log = ReservationActivityLog.objects.get(activity_code="guest_name_changed")
        self.assertEqual(log.old_value, "AYSE YILMAZ")
        self.assertEqual(log.new_value, "MEHMET YILMAZ")
        self.assertEqual(log.reservation_id, self.reservation.pk)
