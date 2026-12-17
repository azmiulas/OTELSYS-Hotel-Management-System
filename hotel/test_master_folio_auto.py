from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from hotel.models import (
    Reservation, ReservationAdditionalRoom, ReservationFolio, Room,
)
from hotel.night_audit import current_business_day


class AutomaticMasterFolioTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="master-folio-check", password="test-password-123",
        )
        self.client.force_login(self.user)
        self.today = current_business_day().date
        self.room_101 = Room.objects.create(number="9101", room_type="STD")
        self.room_102 = Room.objects.create(number="9102", room_type="STD")

    def create_reservation(self, *, reservation_id, room, room_count=1):
        return Reservation.objects.create(
            reservation_id=reservation_id,
            guest_first_name="ADA",
            guest_last_name="YILMAZ",
            room=room,
            room_type=room.room_type,
            room_count=room_count,
            guest_count=room_count,
            check_in=self.today + timedelta(days=1),
            check_out=self.today + timedelta(days=3),
            price=Decimal("0.00"),
            currency="TRY",
        )

    def test_every_new_reservation_immediately_gets_one_empty_master(self):
        reservation = self.create_reservation(
            reservation_id="AUTO-MASTER-1", room=self.room_101,
        )

        master = ReservationFolio.objects.get(
            reservation=reservation, kind=ReservationFolio.Kind.MASTER,
        )
        self.assertIsNone(master.room_plan_id)
        self.assertEqual(
            ReservationFolio.objects.filter(
                reservation=reservation, kind=ReservationFolio.Kind.MASTER,
            ).count(),
            1,
        )
        self.assertEqual(master.transfers.count(), 0)

    def test_two_room_reservation_has_separate_room_rows_and_master_row(self):
        reservation = self.create_reservation(
            reservation_id="AUTO-MASTER-2", room=self.room_101, room_count=2,
        )
        ReservationAdditionalRoom.objects.create(
            reservation=reservation, room=self.room_102,
        )

        response = self.client.get(reverse("active_folios"))

        self.assertEqual(response.status_code, 200)
        rows = [
            row for row in response.context["folio_rows"]
            if row["reservation"].pk == reservation.pk
        ]
        room_rows = [row for row in rows if row["folio_type"] == "ODA"]
        master_rows = [row for row in rows if row["folio_type"] == "MASTER"]
        self.assertEqual(len(room_rows), 2)
        self.assertEqual({row["room_names"] for row in room_rows}, {"9101", "9102"})
        self.assertEqual(len(master_rows), 1)
        self.assertEqual(master_rows[0]["folio_number"], "AUTO-MASTER-2-02")
        self.assertEqual(master_rows[0]["balance"], Decimal("0.00"))
        self.assertTrue(all(row["url"].startswith("/reservations/") for row in rows))

    def test_single_room_master_can_be_opened_and_starts_empty(self):
        reservation = self.create_reservation(
            reservation_id="AUTO-MASTER-3", room=self.room_101,
        )

        response = self.client.get(
            reverse("room_folio", args=[reservation.pk]),
            {"folio": "master"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["master_folio_selected"])
        self.assertEqual(response.context["balance"], Decimal("0.00"))
        self.assertEqual(response.context["displayed_price"], Decimal("0.00"))
        self.assertEqual(response.context["displayed_currency"], reservation.currency)
        self.assertEqual(list(response.context["movement_page"].object_list), [])
