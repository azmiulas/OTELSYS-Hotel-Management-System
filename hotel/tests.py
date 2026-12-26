import json
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from io import BytesIO, StringIO
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override

from .forms import (
    AssistantOnlineRateForm, AssistantPreReservationForm, AuditReservationForm,
    CustomerForm, GuestForm, ReservationForm, RoomTypeRateForm,
)
from .ai_assistant import AssistantAIUnavailable, interpret_message, process_ai_message
from .exchange_rates import TCMBRateUnavailable, get_tcmb_rate_for_date, get_tcmb_rates, refresh_tcmb_rates_in_background
from .models import (
    BusinessDay, Customer, CustomerPhoto, Guest, ManualPosting, NightAudit, NightAuditPosting, Reservation, ReservationAdditionalRoom,
    ReservationGuestDraft, ReservationNightlyRate, ReservationRoomPlan, ReservationRoomTypePlan, Room, RoomDateLock,
    FolioMovementTransfer, ReservationFolio, RoomPayment, RoomTypeRate,
)
from .night_audit import (
    audit_snapshot, current_business_day, reservation_balance, room_plan_balance,
    unassigned_reservation_balance,
)
from .help_agent import confirm_pending_action, process_message
from .online_rates import OnlineRateUnavailable, search_online_hotel_rates
from .room_inventory import availability_options, room_available_for_stay
from .services import reservation_is_active, room_reservation_for_today


class TCMBRateServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_parses_supported_forex_buying_rates_and_caches_them(self):
        currencies = {
            "USD": "35.1234",
            "EUR": "36.2345",
            "GBP": "43.3456",
            "CHF": "38.4567",
            "AUD": "22.5678",
            "CAD": "24.6789",
        }
        entries = "".join(
            f'<Currency CurrencyCode="{code}"><ForexBuying>{rate}</ForexBuying></Currency>'
            for code, rate in currencies.items()
        )
        xml_data = f'<Tarih_Date Tarih="02.01.2025">{entries}</Tarih_Date>'.encode()
        with patch("hotel.exchange_rates.urlopen", return_value=BytesIO(xml_data)) as fetch:
            result = get_tcmb_rates(force_refresh=True)
            cached_result = get_tcmb_rates()

        self.assertEqual(result["rates"]["TRY"], Decimal("1"))
        self.assertEqual(result["rates"]["USD"], Decimal("35.1234"))
        self.assertEqual(result["published_date"].isoformat(), "2025-01-02")
        self.assertTrue(result["is_fallback"])
        self.assertEqual(cached_result, result)
        fetch.assert_called_once()

    def test_network_failure_is_reported_without_a_fallback_rate(self):
        with patch("hotel.exchange_rates.urlopen", side_effect=OSError("offline")):
            with self.assertRaises(TCMBRateUnavailable):
                get_tcmb_rates(force_refresh=True)

    def test_network_failure_uses_recent_rate_with_original_bulletin_date(self):
        published_date = date(2025, 1, 2)
        cached_rates = {
            "rates": {"TRY": Decimal("1"), "USD": Decimal("35.1234")},
            "published_date": published_date,
            "is_fallback": False,
        }
        cache.set("tcmb_latest_published_rates", cached_rates, 60)
        with patch("hotel.exchange_rates.urlopen", side_effect=OSError("offline")):
            result = get_tcmb_rates(force_refresh=True)

        self.assertEqual(result["rates"]["USD"], Decimal("35.1234"))
        self.assertEqual(result["published_date"], published_date)
        self.assertTrue(result["is_fallback"])

    def test_user_facing_rate_read_never_calls_tcmb_without_a_cache(self):
        with patch("hotel.exchange_rates.urlopen") as fetch:
            with self.assertRaises(TCMBRateUnavailable):
                get_tcmb_rates()
        fetch.assert_not_called()

    def test_user_facing_rate_read_uses_last_known_cache_without_network(self):
        published_date = date(2026, 12, 14)
        cached_rates = {
            "rates": {"TRY": Decimal("1"), "USD": Decimal("42.1234")},
            "published_date": published_date,
            "is_fallback": False,
        }
        cache.set("tcmb_latest_published_rates", cached_rates, 60)
        with patch("hotel.exchange_rates.urlopen") as fetch:
            result = get_tcmb_rates()
        self.assertEqual(result["rates"]["USD"], Decimal("42.1234"))
        self.assertTrue(result["is_fallback"])
        fetch.assert_not_called()

    def test_background_refresh_is_scheduled_without_blocking(self):
        with patch("hotel.exchange_rates.Thread") as thread_class, patch(
            "hotel.exchange_rates.get_tcmb_rates"
        ) as fetch:
            scheduled = refresh_tcmb_rates_in_background()
            self.assertTrue(scheduled)
            thread_class.assert_called_once()
            fetch.assert_not_called()
            thread_class.call_args.kwargs["target"]()
            fetch.assert_called_once_with(force_refresh=True)

        self.assertIsNone(cache.get("tcmb_rates_background_refresh_lock"))

    def test_background_refresh_is_not_scheduled_when_today_is_cached(self):
        cache.set(
            f"tcmb_doviz_alis_{timezone.localdate().isoformat()}",
            {"rates": {"TRY": Decimal("1")}},
            60,
        )
        with patch("hotel.exchange_rates.Thread") as thread_class:
            self.assertFalse(refresh_tcmb_rates_in_background())
        thread_class.assert_not_called()

    def test_historical_rate_uses_the_most_recent_available_archive_date(self):
        xml_data = (
            b'<Tarih_Date Tarih="03.01.2025">'
            b'<Currency CurrencyCode="USD"><ForexBuying>35.1234</ForexBuying></Currency>'
            b'</Tarih_Date>'
        )
        with patch("hotel.exchange_rates.urlopen", return_value=BytesIO(xml_data)) as fetch:
            rate, published_date = get_tcmb_rate_for_date("USD", date(2025, 1, 4))

        self.assertEqual(rate, Decimal("35.1234"))
        self.assertEqual(published_date, date(2025, 1, 3))
        self.assertIn("/202501/04012025.xml", fetch.call_args.args[0].full_url)


class OnlineHotelRateTests(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @override_settings(SERPAPI_API_KEY="")
    def test_online_rate_search_requires_provider_key(self):
        with self.assertRaisesMessage(OnlineRateUnavailable, "SERPAPI_API_KEY"):
            search_online_hotel_rates(date(2030, 1, 1), date(2030, 1, 2), 2)

    @override_settings(SERPAPI_API_KEY="test-api-key")
    def test_averages_offers_and_uses_google_hotels_parameters(self):
        payload = {
            "properties": [{
                "name": "Cheya Hotel & Suites Beşiktaş",
                "prices": [
                    {"source": "Booking.com", "rate_per_night": {"extracted_lowest": 140}},
                    {"source": "Expedia", "rate_per_night": {"extracted_lowest": 180}},
                    {"source": "Unavailable", "rate_per_night": {"extracted_lowest": None}},
                ],
            }],
        }
        with patch(
            "hotel.online_rates.urlopen",
            return_value=BytesIO(json.dumps(payload).encode()),
        ) as fetch:
            result = search_online_hotel_rates(date(2030, 1, 1), date(2030, 1, 3), 2)

        self.assertEqual(result["average_rate"], Decimal("160.00"))
        self.assertEqual(result["offer_count"], 2)
        self.assertEqual(result["sources"], ["Booking.com", "Expedia"])
        query = fetch.call_args.args[0].full_url
        self.assertIn("engine=google_hotels", query)
        self.assertIn("check_in_date=2030-01-01", query)
        self.assertIn("currency=TRY", query)


@override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="gemini-2.5-flash")
class AssistantAITests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="ai-test")
        self.client.force_login(self.user)
        self.room = Room.objects.get(number="100A")
        self.result = {
            "intent": "room_status_change",
            "reservation_id": None,
            "room_number": "100A",
            "room_type": None,
            "check_in": None,
            "check_out": None,
            "status": "clean",
        }

    def test_project_status_phrasings_bypass_gemini_api(self):
        questions = (
            "OTELSYS proje ne aşamada?",
            "Projede ne aşamadayız?",
            "Proje ne durumda?",
            "OTELSYS projesi ne durumda?",
            "Kilitli alanlar neler?",
            "Arayüz standartları nedir?",
            "Neler kilitlendi?",
            "Sıradaki iş ne?",
            "Proje",
            "Proje durumu",
            "Tamamlananlar",
        )
        for question in questions:
            with self.subTest(question=question), patch(
                "hotel.ai_assistant.ask_gemini",
                side_effect=AssertionError("Project status must not call Gemini API"),
            ):
                reply = process_ai_message(question, {}, date(2030, 1, 1))
            self.assertIn("OTELSYS PROJE CHECKLIST", reply)
            self.assertIn("✅ Folyo kaydı sonrası ekran akışı", reply)
            self.assertIn("\n", reply)
            self.assertNotIn("\\n", reply)
            self.assertNotIn("**", reply)
            self.assertNotIn("## ", reply)
            self.assertIn("────────────────────────", reply)
            self.assertIn("Folyo kaydı başarıyla tamamlandığında", reply)
            self.assertIn("OTELSYS Ön Büro üst alanı ve navigasyon", reply)
            self.assertIn("pembe rezervasyon durumundaki oda", reply)
            self.assertIn("Mavi bilgi penceresinin metin içeriği", reply)
            self.assertIn("Alt döviz kurları alanı", reply)
            self.assertIn("Check-in sonrası oda ekranına güvenli dönüş", reply)
            self.assertIn("Gemini proje checklist başlık hizası", reply)
            self.assertIn("Gemini yanıt baloncuğunun kendi kullanılabilir iç genişliğine", reply)
            self.assertIn("soldan hizalı kalır", reply)
            self.assertNotIn("MASTER", reply)
            self.assertNotIn("DEVAM EDEN", reply)

    def response(self, result):
        return BytesIO(json.dumps({
            "candidates": [{"content": {"parts": [{"text": json.dumps(result)}]}}],
        }).encode())

    def test_interpretation_request_does_not_send_database_or_prior_messages(self):
        with patch("hotel.ai_assistant.ask_gemini", return_value=json.dumps(self.result)) as fetch:
            result = interpret_message("100A temiz olsun", date(2030, 1, 1))
        self.assertEqual(result, self.result)
        self.assertIn("Hotel business date: 2030-01-01", fetch.call_args.args[0])
        self.assertEqual(fetch.call_args.kwargs["response_schema"]["type"], "OBJECT")

    def test_ai_change_requires_confirmation(self):
        with patch("hotel.ai_assistant.ask_gemini", return_value=json.dumps(self.result)):
            response = self.client.post(reverse("help_assistant"), {
                "action": "send", "message": "100A temiz olsun",
            })
        self.assertContains(response, "onaylıyor musunuz?")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)
        pending = self.client.session["help_agent_pending"]
        response = self.client.post(reverse("help_assistant"), {
            "action": "confirm", "token": pending["token"],
        })
        self.assertContains(response, "Oda 100A Temiz olarak güncellendi")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.CLEAN)

    def test_invented_identifier_cannot_create_action(self):
        with patch("hotel.ai_assistant.interpret_message", return_value=self.result):
            session = {}
            reply = process_ai_message("Bu odayı temizle", session, date(2030, 1, 1))
        self.assertIn("oda numarasını", reply)
        self.assertNotIn("help_agent_pending", session)

    def test_ai_availability_queries_actual_inventory(self):
        result = {
            **self.result, "intent": "availability", "room_number": None,
            "room_type": "STD", "check_in": "2030-01-01", "check_out": "2030-01-03",
            "status": None,
        }
        with patch("hotel.ai_assistant.interpret_message", return_value=result):
            reply = process_ai_message("Ocak ayında standart müsaitlik", {}, date(2029, 12, 31))
        self.assertIn("01.01.2030", reply)
        self.assertIn("müsait", reply)

    def test_ai_move_only_prepares_an_approval(self):
        reservation = Reservation.objects.create(
            reservation_id="2300", guest_first_name="Ada", guest_last_name="Yilmaz",
            room=self.room, room_type="STD", check_in=date(2030, 1, 1),
            check_out=date(2030, 1, 3), price=100,
        )
        result = {
            **self.result, "intent": "room_move", "reservation_id": "2300",
            "room_number": "100D", "status": None,
        }
        session = {}
        with patch("hotel.ai_assistant.interpret_message", return_value=result):
            reply = process_ai_message("2300 rezervasyonunu 100D odasına taşı", session, date(2029, 12, 31))
        self.assertIn("onaylıyor musunuz", reply)
        self.assertEqual(session["help_agent_pending"]["kind"], "room_assignment")
        reservation.refresh_from_db()
        self.assertEqual(reservation.room_id, self.room.pk)

    def test_provider_failure_is_reported_without_changes(self):
        with patch("hotel.ai_assistant.ask_gemini", side_effect=GeminiUnavailable("Gemini API isteği başarısız oldu.")):
            response = self.client.post(reverse("help_assistant"), {
                "action": "send", "message": "100A temiz olsun",
            })
        self.assertContains(response, "Gemini yanıtı alınamadı")
        self.assertNotIn("help_agent_pending", self.client.session)
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)

    def test_provider_error_does_not_expose_provider_response(self):
        with patch("hotel.ai_assistant.ask_gemini", side_effect=GeminiUnavailable("Gemini API isteği başarısız oldu.")):
            response = self.client.post(reverse("help_assistant"), {
                "action": "send", "message": "100A temiz olsun",
            })
        self.assertContains(response, "Gemini API isteği başarısız")
        self.assertNotContains(response, "secret")
        self.assertNotIn("help_agent_pending", self.client.session)

    def test_malformed_provider_output_is_rejected(self):
        malformed = {**self.result, "status": ["clean"]}
        with patch("hotel.ai_assistant.ask_gemini", return_value=json.dumps(malformed)):
            with self.assertRaises(AssistantAIUnavailable):
                interpret_message("100A temiz olsun", date(2030, 1, 1))


class ReservationWorkflowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="frontdesk", password="secure-pass-123")
        self.room = Room.objects.get(number="100A")
        self.client.force_login(self.user)
        self.today = timezone.localdate()
        self.business_date = current_business_day().date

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
            "nationality": "DEU",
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

    def create_saved_guest(self, reservation, **overrides):
        data = {
            "citizenship": Guest.Citizenship.FOREIGN,
            "nationality": "DEU",
            "document_number": "TEST-DOCUMENT",
            "document_type": "Pasaport",
            "title": "Bay",
            "last_name": "Yilmaz",
            "first_name": "Ada",
            "birth_date": date(1990, 1, 1),
            "marital_status": "Bekar",
            "gender": "Erkek",
        }
        data.update(overrides)
        return Guest.objects.create(reservation=reservation, **data)

    def create_payment(self, reservation, amount="300.00"):
        return RoomPayment.objects.create(
            reservation=reservation,
            business_date=current_business_day().date,
            created_by=self.user,
            method=RoomPayment.Method.CASH,
            currency="TRY",
            amount=amount,
            exchange_rate="1",
            total_currency=amount,
            total_try=amount,
        )

    def test_rooms_dashboard_handles_checked_in_reservation_without_guest_card(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=self.business_date,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=1),
        )

        response = self.client.get(reverse("rooms"))

        self.assertEqual(response.status_code, 200)
        room_card = next(
            item for item in response.context["room_cards"]
            if item["room"].pk == reservation.room_id
        )
        self.assertEqual(
            room_card["guest_stay_counts"],
            [{"name": reservation.guest_name, "count": 0}],
        )

    def test_room_balances_exclude_other_rooms_and_unassigned_movements(self):
        reservation = self.create_reservation(room_count=2, guest_count=2)
        first, second = reservation.room_plans.order_by("position")
        audit = NightAudit.objects.create(date=self.business_date, completed_by=self.user)
        for plan, amount in ((first, "600.00"), (second, "400.00"), (None, "200.00")):
            NightAuditPosting.objects.create(
                audit=audit, reservation=reservation, room_plan=plan,
                room_number="100A", guest_name=reservation.guest_name,
                currency="TRY", amount=amount, exchange_rate="1", total_try=amount,
            )
        payment = self.create_payment(reservation, "100.00")
        payment.room_plan = first
        payment.save(update_fields=["room_plan"])
        self.create_payment(reservation, "50.00")
        ManualPosting.objects.create(
            reservation=reservation, room_plan=second, business_date=self.business_date,
            created_by=self.user, account=ManualPosting.Account.MINIBAR, currency="TRY",
            amount="20.00", exchange_rate="1", total_currency="20.00", total_try="20.00",
        )

        self.assertEqual(room_plan_balance(first), Decimal("500.00"))
        self.assertEqual(room_plan_balance(second), Decimal("420.00"))
        self.assertEqual(unassigned_reservation_balance(reservation), Decimal("150.00"))
        self.assertEqual(reservation_balance(reservation), Decimal("1070.00"))

        reservation.status = Reservation.Status.CHECKED_OUT
        reservation.save(update_fields=["status"])
        self.assertEqual(room_plan_balance(first), Decimal("500.00"))
        self.assertEqual(room_plan_balance(second), Decimal("420.00"))

    def test_multi_room_payment_and_posting_require_and_save_the_selected_room(self):
        reservation = self.create_reservation(
            room_count=2, guest_count=2, status=Reservation.Status.CHECKED_IN,
        )
        second_room = Room.objects.get(number="100B")
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        first, second = reservation.room_plans.order_by("position")
        other = self.create_reservation(reservation_id="1001").room_plans.get()
        payment_url = reverse("room_payment", args=[reservation.pk])
        posting_url = reverse("room_posting", args=[reservation.pk])
        payment = {"method": "cash", "amount": "25", "currency": "TRY", "discount_percent": "0"}
        posting = {"account": "081", "amount": "50", "currency": "TRY", "discount_percent": "0"}

        page = self.client.get(payment_url, {"room": second_room.pk})
        self.assertEqual(page.context["form"]["room_plan"].value(), second.pk)
        payment["room_plan_snapshot"] = page.context["form"]["room_plan_snapshot"].value()
        posting["room_plan_snapshot"] = self.client.get(posting_url).context["form"]["room_plan_snapshot"].value()
        for invalid in ("", str(other.pk)):
            self.assertEqual(self.client.post(payment_url, {**payment, "room_plan": invalid}).status_code, 200)
            self.assertEqual(self.client.post(posting_url, {**posting, "room_plan": invalid}).status_code, 200)
        self.assertFalse(reservation.payments.exists())
        self.assertFalse(reservation.manual_postings.exists())

        self.assertEqual(self.client.post(payment_url, {**payment, "room_plan": second.pk}).status_code, 302)
        self.assertEqual(self.client.post(posting_url, {**posting, "room_plan": second.pk}).status_code, 302)
        self.assertEqual(reservation.payments.get().room_plan_id, second.pk)
        self.assertEqual(reservation.manual_postings.get().room_plan_id, second.pk)
        self.assertEqual(room_plan_balance(first), Decimal("0"))
        self.assertEqual(room_plan_balance(second), Decimal("25.00"))
        folio = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertContains(folio, "Oda bakiyeleri")
        self.assertContains(folio, "Ortak / eski hareketler")
        self.assertContains(folio, f'href="{reverse("room_folio", args=[reservation.pk])}?room_plan={first.pk}"')
        self.assertContains(folio, f'href="{reverse("room_folio", args=[reservation.pk])}?room_plan={second.pk}"')
        self.assertContains(folio, "100A")
        self.assertContains(folio, "100B")
        self.assertEqual(
            [(row["plan"].pk, row["balance"]) for row in folio.context["room_balances"]],
            [(first.pk, Decimal("0")), (second.pk, Decimal("25.00"))],
        )
        self.create_payment(reservation, "9.00")
        scoped = self.client.get(reverse("room_folio", args=[reservation.pk]), {"room_plan": second.pk})
        self.assertContains(scoped, "Oda folyosu: 100B")
        self.assertEqual(scoped.context["balance"], Decimal("25.00"))
        self.assertEqual(scoped.context["movement_page"].paginator.count, 2)
        shared = self.client.get(reverse("room_folio", args=[reservation.pk]), {"folio": "shared"})
        self.assertEqual(shared.context["balance"], Decimal("-9.00"))
        self.assertEqual(shared.context["movement_page"].paginator.count, 1)
        self.assertEqual(
            self.client.get(reverse("room_folio", args=[reservation.pk]), {"room_plan": other.pk}).status_code,
            404,
        )
        self.assertContains(self.client.get(reverse("rooms")), f"?room_plan={second.pk}")

    def test_room_balances_respect_a_legacy_opening_balance_cutoff(self):
        reservation = self.create_reservation(room_count=2, guest_count=2)
        first = reservation.room_plans.first()
        payment = self.create_payment(reservation, "50.00")
        payment.room_plan = first
        payment.save(update_fields=["room_plan"])
        reservation.opening_balance = Decimal("-50.00")
        reservation.opening_balance_at = timezone.now()
        reservation.save(update_fields=["opening_balance", "opening_balance_at"])
        self.assertEqual(room_plan_balance(first), Decimal("0"))
        self.assertEqual(unassigned_reservation_balance(reservation), Decimal("-50.00"))
        self.assertEqual(reservation_balance(reservation), Decimal("-50.00"))

    def test_payment_rejects_a_room_assignment_changed_since_the_form_opened(self):
        reservation = self.create_reservation(room_count=2, guest_count=1)
        assignment = ReservationAdditionalRoom.objects.create(
            reservation=reservation, room=Room.objects.get(number="100B"),
        )
        second = reservation.room_plans.get(position=2)
        url = reverse("room_payment", args=[reservation.pk])
        page = self.client.get(url)
        snapshot = page.context["form"]["room_plan_snapshot"].value()
        assignment.room = Room.objects.exclude(pk__in=[self.room.pk, assignment.room_id]).first()
        assignment.save(update_fields=["room"])

        response = self.client.post(url, {
            "method": "cash", "amount": "25", "currency": "TRY", "discount_percent": "0",
            "room_plan": second.pk, "room_plan_snapshot": snapshot,
        })
        self.assertContains(response, "Oda atamaları değişti")
        self.assertFalse(reservation.payments.exists())

    def test_single_room_plan_starts_with_known_guest_count(self):
        reservation = self.create_reservation(room_count=1, guest_count=2)

        plan = reservation.room_plans.get()

        self.assertEqual(plan.room, self.room)
        self.assertEqual(plan.position, 1)
        self.assertEqual(plan.planned_guest_count, 2)
        self.assertTrue(reservation.has_complete_room_guest_distribution)

    def test_multiroom_plans_keep_distribution_unknown_until_room_counts_are_known(self):
        reservation = self.create_reservation(room_count=2, guest_count=3)
        second_room = Room.objects.create(number="200A", room_type=self.room.room_type)

        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        plans = list(reservation.room_plans.all())

        self.assertEqual([plan.room for plan in plans], [self.room, second_room])
        self.assertEqual([plan.planned_guest_count for plan in plans], [None, None])
        self.assertFalse(reservation.has_complete_room_guest_distribution)

    def test_room_count_cannot_drop_a_nonempty_or_unknown_room_plan(self):
        reservation = self.create_reservation(room_count=3, guest_count=1)
        form = ReservationForm(
            data={
                "guest_first_name": reservation.guest_first_name,
                "guest_last_name": reservation.guest_last_name,
                "room": self.room.pk,
                "room_type": reservation.room_type,
                "room_count": "2",
                "guest_count": "1",
                "children_count": "0",
                "price": str(reservation.price),
                "currency": reservation.currency,
                "check_in": reservation.check_in.isoformat(),
                "check_out": reservation.check_out.isoformat(),
            },
            instance=reservation,
            business_date=self.business_date,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("fazla oda planı", str(form.errors["room_count"]))

    def test_room_count_cannot_drop_a_plan_with_financial_movements(self):
        reservation = self.create_reservation(room_count=2, guest_count=1)
        ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=reservation.room_type,
            room_count=2, guest_count=1, price=reservation.price, currency=reservation.currency,
        )
        surplus = reservation.room_plans.get(position=2)
        surplus.planned_guest_count = 0
        surplus.save(update_fields=["planned_guest_count"])
        payment = self.create_payment(reservation, "10.00")
        payment.room_plan = surplus
        payment.save(update_fields=["room_plan"])
        form = ReservationForm(data={
            "guest_first_name": reservation.guest_first_name,
            "guest_last_name": reservation.guest_last_name,
            "room": self.room.pk, "room_type": reservation.room_type,
            "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": str(reservation.price), "currency": reservation.currency,
            "check_in": reservation.check_in.isoformat(),
            "check_out": reservation.check_out.isoformat(),
        }, instance=reservation, business_date=self.business_date)

        self.assertFalse(form.is_valid())
        self.assertIn("room_count", form.errors)

    def test_room_count_reduction_removes_only_a_known_empty_room_plan(self):
        reservation = self.create_reservation(room_count=3, guest_count=1)
        plans = list(reservation.room_plans.all())
        plans[0].planned_guest_count = 1
        plans[1].planned_guest_count = 0
        plans[2].planned_guest_count = 0
        ReservationRoomPlan.objects.bulk_update(plans, ["planned_guest_count"])

        reservation.room_count = 2
        reservation.save(update_fields=["room_count"])

        self.assertEqual(list(reservation.room_plans.values_list("position", flat=True)), [1, 2])
        self.assertTrue(reservation.has_complete_room_guest_distribution)

    def test_room_assignment_updates_linked_guest_room_plan_and_actual_room(self):
        reservation = self.create_reservation(room_count=2, guest_count=2)
        second_room = Room.objects.create(number="200A", room_type=self.room.room_type)
        replacement_room = Room.objects.create(number="300A", room_type=self.room.room_type)
        assignment = ReservationAdditionalRoom.objects.create(
            reservation=reservation, room=second_room,
        )
        guest = self.create_saved_guest(reservation, room=second_room)
        plan = reservation.room_plans.get(room=second_room)

        assignment.room = replacement_room
        assignment.save(update_fields=["room"])

        plan.refresh_from_db()
        guest.refresh_from_db()
        self.assertEqual(plan.room, replacement_room)
        self.assertEqual(guest.room_plan, plan)
        self.assertEqual(guest.room, replacement_room)

    def guest_formset(self, *guests, prefix="form", initial_forms=0):
        data = {
            f"{prefix}-TOTAL_FORMS": str(len(guests)),
            f"{prefix}-INITIAL_FORMS": str(initial_forms),
            f"{prefix}-MIN_NUM_FORMS": "1",
            f"{prefix}-MAX_NUM_FORMS": "50",
        }
        for index, guest in enumerate(guests):
            data.update({f"{prefix}-{index}-{key}": value for key, value in guest.items()})
        return data

    def test_operational_pages_require_login(self):
        self.client.logout()
        response = self.client.get(reverse("rooms"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('rooms')}")
        response = self.client.get(reverse("help_assistant"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('help_assistant')}")

    @override_settings(SERPAPI_API_KEY="test-api-key")
    def test_help_page_shows_online_average_for_each_room_type(self):
        tomorrow = self.today + timedelta(days=1)
        with patch("hotel.views.search_online_hotel_rates", return_value={
            "property_name": "Cheya Hotel & Suites Beşiktaş",
            "average_rate": Decimal("175.00"),
            "offer_count": 2,
            "sources": ["Booking.com", "Expedia"],
        }):
            response = self.client.post(reverse("help_assistant"), {
                "action": "online_rates",
                "check_in": tomorrow.isoformat(),
                "check_out": (tomorrow + timedelta(days=1)).isoformat(),
                "adults": "2",
            })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cheya Hotel &amp; Suites Beşiktaş")
        self.assertContains(response, "Booking.com, Expedia")
        self.assertContains(response, "175,00 TL")
        for room_type in Room.objects.values_list("room_type", flat=True).distinct():
            self.assertContains(response, room_type)

    def test_help_agent_room_changes_require_confirmation(self):
        response = self.client.post(reverse("help_assistant"), {
            "action": "send",
            "message": "Oda 100A'yı temiz yap",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "onaylıyor musunuz?")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)

        pending = self.client.session["help_agent_pending"]
        response = self.client.post(reverse("help_assistant"), {
            "action": "confirm",
            "token": pending["token"],
        })
        self.assertContains(response, "Oda 100A Temiz olarak güncellendi.")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.CLEAN)

    @override_settings(GEMINI_API_KEY="")
    def test_english_assistant_confirms_room_change_before_applying(self):
        self.client.post(reverse("set_language"), {
            "language": "en", "next": reverse("help_assistant"),
        })
        response = self.client.post(reverse("help_assistant"), {
            "action": "send", "message": "Oda 100A'yı temiz yap",
        })
        self.assertContains(response, "Confirm changing room 100A to Clean?")
        self.assertContains(response, "Rule-based commands currently require Turkish wording.")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)
        pending = self.client.session["help_agent_pending"]
        response = self.client.post(reverse("help_assistant"), {
            "action": "confirm", "token": pending["token"],
        })
        self.assertContains(response, "Room 100A was updated to Clean.")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.CLEAN)

    @override_settings(GEMINI_API_KEY="")
    def test_english_assistant_availability_form(self):
        self.client.post(reverse("set_language"), {
            "language": "en", "next": reverse("help_assistant"),
        })
        response = self.client.post(reverse("help_assistant"), {
            "action": "availability", "room_type": "ALL",
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
        })
        self.assertContains(response, "hotel availability check:")
        self.assertContains(response, "rooms available")
        self.assertContains(response, "No capacity shortfall for guaranteed unassigned requests.")

    def test_help_agent_cancel_leaves_room_unchanged(self):
        self.client.post(reverse("help_assistant"), {
            "action": "send",
            "message": "Oda 100A'yı temiz yap",
        })
        pending = self.client.session["help_agent_pending"]
        response = self.client.post(reverse("help_assistant"), {
            "action": "confirm",
            "token": "ı",
        })
        self.assertContains(response, "Onay isteği geçersiz")
        self.assertIn("help_agent_pending", self.client.session)
        response = self.client.post(reverse("help_assistant"), {
            "action": "cancel",
            "token": pending["token"],
        })
        self.assertContains(response, "hiçbir değişiklik yapılmadı")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)
        self.assertNotIn("help_agent_pending", self.client.session)

    def test_help_agent_reservation_checkout_requires_confirmation_and_marks_room_dirty(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        self.create_saved_guest(reservation)
        self.room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        self.room.save(update_fields=["housekeeping_status"])

        response = self.client.post(reverse("help_assistant"), {
            "action": "send",
            "message": f"Rezervasyon {reservation.reservation_id} check-out yap",
        })
        self.assertContains(response, "Check-out sonrası oda Kirli işaretlenecek.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        pending = self.client.session["help_agent_pending"]

        response = self.client.post(reverse("help_assistant"), {
            "action": "confirm",
            "token": pending["token"],
        })
        self.assertContains(response, "Oda 100A Kirli olarak işaretlendi.")
        reservation.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        self.assertIsNotNone(reservation.checked_out_at)
        self.assertEqual(reservation.checked_out_on, self.business_date)
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)

    def test_help_agent_checkout_allows_missing_guest_records(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        self.client.post(reverse("help_assistant"), {
            "action": "send",
            "message": f"Rezervasyon {reservation.reservation_id} check-out yap",
        })
        pending = self.client.session["help_agent_pending"]

        response = self.client.post(reverse("help_assistant"), {
            "action": "confirm",
            "token": pending["token"],
        })
        self.assertContains(response, "check-out yapıldı")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)

    def test_room_type_rates_reject_overlapping_seasons(self):
        RoomTypeRate.objects.create(
            room_type="STD",
            valid_from=self.today,
            valid_to=self.today + timedelta(days=30),
            nightly_rate=Decimal("100.00"),
        )
        form = RoomTypeRateForm(data={
            "room_type": "STD",
            "valid_from": (self.today + timedelta(days=20)).isoformat(),
            "valid_to": (self.today + timedelta(days=40)).isoformat(),
            "nightly_rate": "120.00",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("valid_from", form.errors)

    def test_availability_excludes_assigned_and_guaranteed_rooms_but_reports_unpaid_prebookings(self):
        check_in = self.today + timedelta(days=5)
        check_out = check_in + timedelta(days=2)
        self.create_reservation(
            reservation_id="2001",
            room=self.room,
            room_type="STD",
            check_in=check_in,
            check_out=check_out,
        )
        tentative = self.create_reservation(
            reservation_id="2002",
            room=None,
            room_type="STD",
            check_in=check_in,
            check_out=check_out,
        )
        guaranteed = self.create_reservation(
            reservation_id="2003",
            room=None,
            room_type="STD",
            check_in=check_in,
            check_out=check_out,
        )
        self.create_payment(guaranteed, amount="10.00")

        result = availability_options("STD", check_in, check_out)
        standard = next(option for option in result["options"] if option["is_same_rank"])
        self.assertNotIn("100A", standard["room_numbers"])
        self.assertNotIn("100B", standard["room_numbers"])
        self.assertIn(tentative.reservation_id, {
            booking["reservation_id"] for booking in result["tentative_bookings"]
        })
        self.assertNotIn(guaranteed.reservation_id, {
            booking["reservation_id"] for booking in result["tentative_bookings"]
        })

    def test_room_search_availability_batches_database_reads_and_skips_tariffs(self):
        check_in = self.today + timedelta(days=5)
        check_out = check_in + timedelta(days=4)
        with self.assertNumQueries(3):
            result = availability_options(
                "ECO", check_in, check_out, include_tariffs=False,
            )
        self.assertIsNone(result["source_rate_total"])
        self.assertTrue(result["options"])

    def test_help_agent_creates_unassigned_pre_reservation_only_after_confirmation(self):
        check_in = self.today + timedelta(days=5)
        check_out = check_in + timedelta(days=2)
        RoomTypeRate.objects.create(
            room_type="STD", valid_from=check_in, valid_to=check_out - timedelta(days=1),
            nightly_rate=Decimal("100.00"),
        )
        data = {
            "action": "pre_reservation_preview",
            "guest_first_name": "Mina",
            "guest_last_name": "Kaya",
            "phone": "",
            "email": "",
            "room_type": "STD",
            "room_count": "1",
            "guest_count": "2",
            "children_count": "0",
            "board": "",
            "check_in": check_in.isoformat(),
            "check_out": check_out.isoformat(),
        }
        response = self.client.post(reverse("help_assistant"), data)
        self.assertContains(response, "ön ödemesiz oluşturulacağı için garantili olmayacak")
        self.assertFalse(Reservation.objects.exists())
        pending = self.client.session["help_agent_pending"]

        response = self.client.post(reverse("help_assistant"), {
            "action": "confirm",
            "token": pending["token"],
        })
        reservation = Reservation.objects.get()
        self.assertContains(response, f"Ön rezervasyon #{reservation.reservation_id} oluşturuldu")
        self.assertIsNone(reservation.room_id)
        self.assertEqual(reservation.nightly_rates.count(), 2)
        self.assertEqual(reservation.price, Decimal("100.00"))

    def test_room_move_offer_can_be_declined_or_applied_as_complimentary_upgrade(self):
        check_in = self.today + timedelta(days=5)
        check_out = check_in + timedelta(days=2)
        reservation = self.create_reservation(
            check_in=check_in, check_out=check_out,
            status=Reservation.Status.CHECKED_IN, room_type="STD",
            price=Decimal("100.00"),
        )
        for room_type, nightly_rate in (("STD", "100.00"), ("SUIT", "200.00")):
            RoomTypeRate.objects.create(
                room_type=room_type,
                valid_from=check_in,
                valid_to=check_out - timedelta(days=1),
                nightly_rate=Decimal(nightly_rate),
            )
        session = {}
        reply = process_message(
            f"Rezervasyon {reservation.reservation_id} oda 100D yap",
            session,
        )
        self.assertIn("Toplam tarife farkı 200.00 TL", reply)
        self.assertIn("Ücretli yükseltme mi, ücretsiz upgrade mi", reply)
        reservation.refresh_from_db()
        self.assertEqual(reservation.room, self.room)

        result = confirm_pending_action(session["help_agent_pending"], decision="confirm_free")
        reservation.refresh_from_db()
        self.assertIn("Ücretsiz upgrade yapıldı", result)
        self.assertEqual(reservation.room.number, "100D")
        self.assertEqual(reservation.price, Decimal("100.00"))

    def test_room_move_confirmation_is_rejected_if_reservation_dates_changed(self):
        check_in = self.today + timedelta(days=5)
        reservation = self.create_reservation(
            check_in=check_in,
            check_out=check_in + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            room_type="STD",
        )
        session = {}
        process_message(
            f"Rezervasyon {reservation.reservation_id} oda 100D yap",
            session,
        )
        reservation.check_out += timedelta(days=1)
        reservation.save(update_fields=["check_out"])

        result = confirm_pending_action(session["help_agent_pending"])

        reservation.refresh_from_db()
        self.assertIn("Rezervasyon bilgileri bu sırada değişmiş", result)
        self.assertEqual(reservation.room, self.room)

    def test_locked_room_assignment_cannot_be_moved_by_help_agent(self):
        check_in = self.today + timedelta(days=5)
        reservation = self.create_reservation(
            check_in=check_in, check_out=check_in + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN, room_type="STD",
        )
        session = {}
        process_message(
            f"Rezervasyon {reservation.reservation_id} oda 100D yap",
            session,
        )
        RoomDateLock.objects.create(room=self.room, reservation=reservation, date=check_in)
        result = confirm_pending_action(
            session["help_agent_pending"], decision="confirm_free",
        )
        reservation.refresh_from_db()
        self.assertIn("Kilidi açılmadan", result)
        self.assertEqual(reservation.room, self.room)

    def test_workspace_navigation_links_and_inactive_draft(self):
        response = self.client.get(reverse("rooms"))
        self.assertContains(response, 'aria-controls="workspace-drawer" aria-expanded="false"')
        self.assertContains(response, 'id="workspace-drawer" aria-label="Ana menü"')
        self.assertContains(response, 'aria-label="Menüyü kapat"')
        self.assertContains(response, 'class="drawer-shortcuts"')
        drawer_shortcuts = response.content.decode().split('class="drawer-shortcuts"', 1)[1].split("</nav>", 1)[0]
        self.assertIn(f'href="{reverse("reservation_plan")}"', drawer_shortcuts)
        self.assertNotIn(f'href="{reverse("reservation_list")}"', drawer_shortcuts)
        self.assertContains(response, "navigation_drawer.js")
        self.assertContains(response, '<summary>Ön Büro</summary>', html=True)
        front_office_menu = response.content.decode().split('aria-label="Ön Büro"', 1)[1].split("</ul>", 1)[0]
        self.assertIn(f'href="{reverse("rooms")}"', front_office_menu)
        self.assertNotIn(f'href="{reverse("reservation_plan")}"', front_office_menu)
        self.assertContains(response, f'href="{reverse("rooms")}" aria-current="page">Oda Planı <span>(CTRL+O)</span></a>')
        self.assertNotContains(response, '<li aria-disabled="true">Oda Planı')
        self.assertContains(response, f'href="{reverse("reservation_search_popup")}?tab=staying">Mevcut Odalar</a>')
        self.assertContains(response, f'href="{reverse("reservation_search_popup")}?tab=arrivals">Gelecek Odalar</a>')
        self.assertContains(response, f'href="{reverse("reservation_search_popup")}?tab=departed">Checkoutlar</a>')
        self.assertContains(response, f'href="{reverse("reservation_search_popup")}?tab=departing">Gidecek Odalar</a>')
        self.assertContains(response, f'href="{reverse("reservation_search_popup")}?tab=staying">İçerdekiler Listesi</a>')
        self.assertContains(response, f'<a href="{reverse("room_block")}">Otel Durum</a>', html=True)
        self.assertNotContains(response, 'aria-disabled="true">Otel Durum')
        self.assertContains(response, '<li class="menu-separator" aria-disabled="true">Emanetler</li>', html=True)
        self.assertContains(response, '<li class="menu-separator" aria-disabled="true">Müşteri Görüşme</li>', html=True)
        self.assertContains(response, '<summary>Oda Bakım</summary>', html=True)
        self.assertContains(response, f'href="{reverse("housekeeping")}">Oda Temizlik</a>')
        self.assertContains(response, '<li aria-disabled="true">Housekeeper Kontrol</li>', html=True)
        self.assertContains(response, '<li class="menu-separator" aria-disabled="true">Teknik Servis</li>', html=True)
        self.assertContains(response, '<summary>Hareketler</summary>', html=True)
        self.assertContains(response, '<li aria-disabled="true">Folyo Hareketleri</li>', html=True)
        self.assertContains(response, '<li aria-disabled="true">Oda Müşteri Değiştirme Hareketleri</li>', html=True)
        self.assertContains(response, '<summary>Raporlar</summary>', html=True)
        self.assertContains(response, '<li aria-disabled="true">Cost &amp; Pos Raporları</li>', html=True)
        self.assertContains(response, f'href="{reverse("rooms")}" aria-current="page"')
        self.assertContains(response, '<body class="rooms-view">', html=False)
        self.assertContains(response, '<main class="page rooms-page">', html=False)
        self.assertContains(response, 'data-room-theme-toggle')
        self.assertContains(response, 'hotel/room_theme.js')
        self.assertContains(response, 'hotel/room_theme.css')
        self.assertContains(response, f'data-rates-url="{reverse("tcmb_rates")}"', html=False)
        self.assertContains(response, "room_rates.js")
        self.assertContains(response, f'href="{reverse("reservation_list")}"')
        self.assertContains(response, f'target="_blank" rel="noopener" href="{reverse("night_audit")}"')
        self.assertNotContains(response, "class=\"room-business-day")
        self.assertContains(response, 'data-posting-shortcut data-unavailable-title="Seçilen odada check-in yapılmış konaklama yok" disabled')
        self.assertContains(response, "Soluk görünen menüler henüz kullanıma açık değil.")
        self.assertContains(response, f'href="{reverse("reports")}"')
        response = self.client.get(reverse("reservation_list"))
        self.assertNotContains(response, 'data-room-theme-toggle')
        self.assertNotContains(response, 'hotel/room_theme.js')
        self.assertContains(response, f'href="{reverse("reservation_list")}" aria-current="page"')
        response = self.client.get(reverse("reservation_plan"))
        drawer_shortcuts = response.content.decode().split('class="drawer-shortcuts"', 1)[1].split("</nav>", 1)[0]
        self.assertIn(f'href="{reverse("reservation_plan")}" aria-current="page"', drawer_shortcuts)
        modal = self.client.get(reverse("reservation_create"), {"modal": "1"})
        self.assertNotContains(modal, 'id="workspace-drawer"')

    def test_housekeeping_report_catalog_filters_and_export(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=day,
            check_out=day + timedelta(days=1),
            guest_count=2,
        )
        response = self.client.get(reverse("reports"))
        self.assertContains(response, "GRUP: FRONTDESK")
        self.assertContains(response, "Housekeeping Raporu")
        self.assertContains(response, f'href="{reverse("reports")}?report=housekeeping')

        response = self.client.get(reverse("reports"), {
            "report": "housekeeping",
            "run": "1",
            "date": day.isoformat(),
            "room_type": self.room.room_type,
            "block": "A",
            "floor": "1",
            "occupancy": "occupied",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["ran_report"])
        self.assertEqual(response.context["room_count"], 1)
        self.assertEqual(response.context["occupied_count"], 1)
        self.assertContains(response, reservation.reservation_id)
        self.assertContains(response, "Dolu")

        response = self.client.get(reverse("reports"), {
            "report": "housekeeping",
            "run": "1",
            "date": day.isoformat(),
            "room_type": self.room.room_type,
            "block": "A",
            "floor": "1",
            "occupancy": "occupied",
            "export": "csv",
        })
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn(reservation.reservation_id, response.content.decode("utf-8-sig"))

    def test_reports_catalog_uses_responsive_modular_layout_and_preserves_groups(self):
        response = self.client.get(reverse("reports"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "reports-responsive-modular-20261226")
        self.assertContains(response, "GRUP: POSTING")
        self.assertContains(response, "GRUP: FRONTDESK")
        self.assertContains(response, "GRUP: FİNANSAL")
        self.assertContains(response, "Aktif Folyolar Raporu")
        self.assertContains(response, "Housekeeping Raporu")
        self.assertContains(response, "Kasa Raporu")
        self.assertContains(response, 'id="report-catalog-search"')

    def test_reports_landing_page_does_not_auto_open_daily_checkin_dialog(self):
        response = self.client.get(reverse("reports"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["report_name"], "")
        self.assertFalse(response.context["ran_report"])
        self.assertNotContains(response, "Günlük Check-in Raporu</h2>")
        self.assertContains(response, "Rapor Klasörü")

    def test_departures_report_runs_without_company_or_group_filters(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=day - timedelta(days=2),
            check_out=day,
            guest_count=2,
            agency="Atlas Travel",
        )
        response = self.client.get(reverse("reports"), {
            "catalog": "gidecekler-listesi-raporu",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Departures")
        self.assertContains(response, 'name="company"')
        self.assertContains(response, 'name="group"')

        response = self.client.get(reverse("reports"), {
            "catalog": "gidecekler-listesi-raporu",
            "run": "1",
            "date": day.isoformat(),
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["ran_report"])
        self.assertEqual(len(response.context["departures_rows"]), 1)
        self.assertEqual(
            response.context["departures_rows"][0]["reservation_no"],
            reservation.reservation_id,
        )
        self.assertContains(response, "Departures")
        self.assertContains(response, reservation.reservation_id)

    def test_housekeeping_report_requires_valid_filters(self):
        response = self.client.get(reverse("reports"), {
            "report": "housekeeping",
            "run": "1",
            "date": "invalid",
            "occupancy": "unexpected",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["ran_report"])
        self.assertContains(response, "Geçerli bir tarih seçin.")
        self.assertContains(response, "Geçerli bir seçenek seçin")

    def test_reservation_plan_uses_business_date_and_preserves_existing_actions(self):
        business_date = self.today - timedelta(days=7)
        BusinessDay.objects.filter(pk=1).update(date=business_date)
        response = self.client.get(reverse("reservation_plan"))
        self.assertEqual(response.context["dates"][0], business_date)
        self.assertEqual(response.context["dates"][-1], business_date + timedelta(days=31))
        self.assertContains(response, f'href="{reverse("reservation_list")}"')
        self.assertContains(response, f'data-reservation-modal href="{reverse("reservation_create")}"')
        self.assertContains(self.client.get(reverse("rooms")), f'href="{reverse("reservation_plan")}"')
        self.assertContains(response, "Kapasite")
        self.assertContains(response, "Doluluk, oda kapasitesi ve rezervasyon hareketleri kayıtlı verilerden hesaplanır.")

    def test_reservation_plan_date_range_and_invalid_input(self):
        url = reverse("reservation_plan")
        response = self.client.get(url, {"start": "2028-02-28", "end": "2028-03-01"})
        self.assertEqual(response.context["dates"], [date(2028, 2, 28), date(2028, 2, 29), date(2028, 3, 1)])
        self.assertContains(response, 'href="?start=2028-02-01&amp;end=2028-02-29"')
        for start, end in [("2028-03-01", "2028-02-01"), ("2028-01-01", "2028-12-31"), ("invalid", "2028-01-02")]:
            with self.subTest(start=start, end=end):
                response = self.client.get(url, {"start": start, "end": end})
                self.assertFormError(response.context["date_form"], None if start != "invalid" else "start", (
                    "Bitiş tarihi başlangıç tarihinden önce olamaz." if end == "2028-02-01" else
                    "En fazla 93 günlük tarih aralığı seçin." if start != "invalid" else
                    "Geçerli bir tarih seçin."
                ))
                self.assertEqual(response.context["dates"], [])

    def test_reservation_plan_is_localized_and_requires_login(self):
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("reservation_plan")})
        response = self.client.get(reverse("reservation_plan"))
        self.assertContains(response, "Occupancy, room capacity and reservation movements are calculated from stored records.")
        self.assertContains(response, "Reservation Search")
        self.client.logout()
        self.assertRedirects(
            self.client.get(reverse("reservation_plan")),
            f'{reverse("login")}?next={reverse("reservation_plan")}',
        )

    def test_reservation_plan_pickers_use_stored_agencies_and_room_types(self):
        self.create_reservation(agency="Atlas & Tur")
        response = self.client.get(reverse("reservation_plan"))
        self.assertContains(response, "Atlas &amp; Tur")
        self.assertContains(response, self.room.room_type)
        self.assertContains(response, "Filtreleme henüz kullanılamıyor.", count=4)
        self.assertContains(response, "City Ledger")
        self.assertContains(response, "Münferit")
        self.assertNotContains(response, "AIRBNB")
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("reservation_plan")})
        self.assertContains(self.client.get(reverse("reservation_plan")), "Filtering is not yet available.")

    def test_language_selection_persists_across_pages_and_modal(self):
        response = self.client.post(reverse("set_language"), {
            "language": "en", "next": reverse("rooms"),
        })
        self.assertRedirects(response, reverse("rooms"))
        for url in (reverse("rooms"), reverse("cash_dashboard")):
            page = self.client.get(url)
            self.assertContains(page, '<html lang="en">')
            self.assertContains(page, "Business day")
            self.assertContains(page, "Housekeeping")
            self.assertContains(page, "In-house Guest List")
            self.assertContains(page, "Housekeeper Inspection")
            self.assertContains(page, "Room Guest Change Transactions")
            self.assertContains(page, "Cost & POS Reports")
            self.assertContains(page, "Sign out")
            self.assertContains(page, '<option value="en" selected>English</option>')
        modal = self.client.get(reverse("reservation_create"), {"modal": "1"})
        self.assertContains(modal, '<html lang="en">')
        self.client.post(reverse("set_language"), {
            "language": "tr", "next": reverse("rooms"),
        })
        self.assertContains(self.client.get(reverse("rooms")), '<html lang="tr">')
        self.client.logout()
        login = self.client.get(reverse("login"))
        self.assertContains(login, "Tekrar hoş geldiniz")
        self.client.post(reverse("set_language"), {
            "language": "en", "next": reverse("login"),
        })
        login = self.client.get(reverse("login"))
        self.assertContains(login, '<html lang="en">')
        self.assertContains(login, "Welcome back")
        self.assertContains(login, "<title>Sign in · OTELSYS</title>")

    def test_language_switch_rejects_external_redirect(self):
        response = self.client.post(reverse("set_language"), {
            "language": "en", "next": "https://example.com/unsafe",
        })
        self.assertNotEqual(response.headers.get("Location"), "https://example.com/unsafe")

    def test_guest_choices_translate_without_changing_values(self):
        with override("en"):
            form = GuestForm()
            self.assertEqual(dict(form.fields["nationality"].choices)["TC"], "TC — Turkey")
            self.assertEqual(dict(form.fields["nationality"].choices)["DEU"], "DEU — Germany")
            self.assertEqual(dict(form.fields["document_type"].choices)["Pasaport"], "Passport")
            self.assertEqual(dict(form.fields["gender"].choices)["Kadın"], "Female")
        with override("tr"):
            form = GuestForm()
            self.assertEqual(dict(form.fields["nationality"].choices)["TC"], "TC — Türkiye")
            self.assertEqual(dict(form.fields["gender"].choices)["Kadın"], "Kadın")

    def test_payment_window_uses_selected_language(self):
        reservation = self.create_reservation(check_in=self.today)
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("rooms")})
        page = self.client.get(reverse("room_payment", args=[reservation.pk]))
        self.assertContains(page, '<html lang="en">')
        self.assertContains(page, "Close payment window")
        self.assertContains(page, "Payment")
        self.assertContains(page, 'data-currency-error="No TCMB rate was found for {currency}."')
        result = self.client.get(reverse("room_payment", args=[reservation.pk]), {"modal": "1", "saved": "1"})
        self.assertContains(result, '<html lang="en">')
        self.assertContains(result, "Payment saved.")

    def test_dynamic_messages_use_selected_language(self):
        reservation = self.create_reservation(check_in=self.business_date)
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("rooms")})
        rooms = self.client.get(reverse("rooms"))
        self.assertContains(rooms, 'data-message="Room {number} selected."')
        self.assertContains(rooms, 'data-error="Could not retrieve TCMB exchange rates."')
        self.assertContains(rooms, "The payment could not be completed or its result could not be verified.")
        check_in = self.client.get(reverse("check_in", args=[reservation.pk]))
        self.assertContains(check_in, "A maximum of 50 guest forms can be added per operation.")
        self.assertContains(check_in, "+ Add guest")
        self.client.post(reverse("set_language"), {"language": "tr", "next": reverse("rooms")})
        self.assertContains(self.client.get(reverse("rooms")), 'data-message="{number} numaralı oda seçildi."')

    def test_tcmb_error_uses_selected_language(self):
        cache.clear()
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("rooms")})
        with patch("hotel.exchange_rates.urlopen", side_effect=OSError("offline")):
            response = self.client.get(reverse("tcmb_rates"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["error"],
            "Could not retrieve current TCMB rates. Check your internet connection and try again.",
        )

    def test_housekeeping_confirmation_uses_selected_language(self):
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("housekeeping")})
        response = self.client.post(reverse("room_housekeeping_status", args=[self.room.pk]), {
            "status": Room.HousekeepingStatus.DIRTY,
        }, follow=True)
        self.assertContains(response, f"Room {self.room.number} was updated to Dirty.")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)

    def test_housekeeping_endpoint_get_redirects_to_room_dashboard(self):
        response = self.client.get(reverse("room_housekeeping_status", args=[self.room.pk]))
        self.assertRedirects(response, reverse("rooms"))

    def test_english_folio_extension_and_payment_keep_business_date(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day - timedelta(days=2), check_out=day,
            status=Reservation.Status.CHECKED_IN, price=Decimal("100.00"),
        )
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("rooms")})
        response = self.client.post(reverse("extend_folio_stay", args=[reservation.pk]), {
            "check_out": (day + timedelta(days=2)).isoformat(),
        }, follow=True)
        self.assertContains(response, "Departure date extended.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.check_out, day + timedelta(days=2))
        response = self.client.post(reverse("room_payment", args=[reservation.pk]), {
            "method": "cash", "amount": "125.50", "currency": "TRY", "discount_percent": "0",
        }, follow=True)
        self.assertContains(response, "Payment recorded:")
        payment = reservation.payments.get()
        self.assertEqual(payment.total_try, Decimal("125.50"))
        self.assertEqual(payment.business_date, day)

    def test_master_stay_extension_is_independent_of_room_checkout_and_folio_balance(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="MASTER-INDEPENDENT",
            room_count=2,
            check_in=day - timedelta(days=2),
            check_out=day,
            status=Reservation.Status.CHECKED_OUT,
        )
        room_plan_states = list(
            reservation.room_plans.order_by("position").values_list("status", "checked_out_on")
        )
        master = reservation.folios.get(kind=ReservationFolio.Kind.MASTER)
        self.assertTrue(master.is_open)

        response = self.client.post(
            reverse("extend_folio_stay", args=[reservation.pk]),
            {"check_out": (day + timedelta(days=2)).isoformat()},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        reservation.refresh_from_db()
        master.refresh_from_db()
        self.assertEqual(reservation.check_out, day + timedelta(days=2))
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        self.assertTrue(master.is_open)
        self.assertEqual(
            list(reservation.room_plans.order_by("position").values_list("status", "checked_out_on")),
            room_plan_states,
        )

    def test_english_missing_price_opens_folio_detail_for_price_update(self):
        reservation = self.create_reservation(
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=0,
        )
        self.client.post(reverse("set_language"), {"language": "en", "next": reverse("night_audit")})
        page = self.client.get(reverse("night_audit"))
        self.assertContains(page, "has been entered as the price.")
        self.assertContains(page, "Folio detail")
        self.assertContains(page, "Approve complimentary")
        self.assertContains(page, "Approve all as complimentary")
        self.assertContains(page, "data-audit-action=\"approve_complimentary\"")
        self.assertContains(page, "disabled>Exchange rate</button>")
        folio = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertContains(folio, 'data-folio-price-open')
        response = self.client.post(reverse("room_folio", args=[reservation.pk]), {
            "action": "set_manual_price",
            "price": "120.50",
            "currency": "TRY",
            "exchange_rate_type": Reservation.ExchangeRateType.ARRIVAL,
        })
        self.assertRedirects(response, reverse("room_folio", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.price, Decimal("120.50"))

    def test_screen_links_open_new_tabs_and_form_cancel_stays_in_current_tab(self):
        reservation = self.create_reservation(check_in=self.today)

        class LinkParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.links = []

            def handle_starttag(self, tag, attrs):
                if tag == "a":
                    self.links.append(dict(attrs))

        def links_for(url):
            parser = LinkParser()
            parser.feed(self.client.get(url).content.decode())
            return parser.links

        def assert_new_tab(links, href):
            matching = [link for link in links if link.get("href") == href]
            self.assertTrue(matching, href)
            for link in matching:
                self.assertEqual(link.get("target"), "_blank", href)
                self.assertIn("noopener", link.get("rel", "").split())

        rooms = links_for(reverse("rooms"))
        for name in ("rooms", "cash_dashboard", "housekeeping", "help_assistant", "reservation_list"):
            assert_new_tab(rooms, reverse(name))
        self.assertTrue(any(link.get("href", "").startswith(reverse("room_folio", args=[reservation.pk])) and "data-folio-modal" in link and not link.get("target") for link in rooms))
        self.assertTrue(any(link.get("href") == reverse("room_payment", args=[reservation.pk]) and "data-payment-modal" in link and not link.get("target") for link in rooms))
        for href in (
            reverse("reservation_create"),
            f'{reverse("reservation_create")}?room={Room.objects.exclude(pk=self.room.pk).first().pk}',
        ):
            matches = [link for link in rooms if link.get("href") == href]
            self.assertTrue(matches)
            self.assertTrue(all("data-reservation-modal" in link and not link.get("target") for link in matches))

        cash = links_for(reverse("cash_dashboard"))
        assert_new_tab([link for link in cash if link.get("class") != "workspace-operation"], reverse("rooms"))
        assert_new_tab(cash, reverse("reservation_list"))

        detail = links_for(reverse("reservation_detail", args=[reservation.pk]))
        self.assertTrue(any(link.get("href") == reverse("room_payment", args=[reservation.pk]) and "data-payment-modal" in link and not link.get("target") for link in detail))
        assert_new_tab(detail, reverse("check_in", args=[reservation.pk]))

        payment = links_for(reverse("room_payment", args=[reservation.pk]))
        cancel = [link for link in payment if link.get("href") == reverse("reservation_detail", args=[reservation.pk])]
        self.assertTrue(cancel)
        self.assertTrue(all(not link.get("target") for link in cancel))

    def test_customer_tab_shows_single_room_guest_snapshots_and_unavailable_slots(self):
        reservation = self.create_reservation(guest_count=2, room=None)
        customer = Customer.objects.create(first_name="Profil", last_name="Ad", vehicle_plate="34 ABC 123")
        guest = self.create_saved_guest(reservation, customer=customer, first_name="Konaklama")
        response = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertEqual(len(response.context["customer_rows"]), 2)
        self.assertContains(response, 'data-reservation-panel="customers" hidden')
        self.assertContains(response, 'value="Konaklama"')
        self.assertContains(response, 'value="34 ABC 123"')
        self.assertContains(response, reverse("folio_guest", args=[reservation.pk, guest.pk]))
        room_plan = reservation.room_plans.get(position=1)
        self.assertContains(response, reverse("reservation_room_plan_guest_slot_entry", args=[reservation.pk, room_plan.pk, 2]))
        self.assertContains(response, f'?reservation={reservation.pk}&amp;plan={room_plan.pk}&amp;slot=2')
        self.assertContains(response, '<button type="button" disabled title="Son oda iptal edilemez.">...</button>')
        self.assertContains(response, "Vücut Isısı ve Oda İptal işlemleri")
        guest.vehicle_plate = ""
        guest.save(update_fields=["vehicle_plate"])
        response = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertNotContains(response, 'value="34 ABC 123"')

    def test_customer_tab_autosave_updates_only_guest_snapshot(self):
        reservation = self.create_reservation()
        customer = Customer.objects.create(first_name="Profil", last_name="Ad", vehicle_plate="34 ABC 123")
        guest = self.create_saved_guest(reservation, customer=customer)
        url = reverse("reservation_guest_field", args=[reservation.pk, guest.pk])
        response = self.client.post(url, {"field": "first_name", "value": " Yeni ", "expected": "Ada"})
        self.assertEqual(response.json(), {"value": "Yeni"})
        self.assertEqual(self.client.post(url, {
            "field": "vehicle_plate", "value": "", "expected": "34 ABC 123",
        }).status_code, 200)
        guest.refresh_from_db()
        customer.refresh_from_db()
        self.assertEqual((guest.first_name, guest.vehicle_plate), ("Yeni", ""))
        self.assertEqual((customer.first_name, customer.vehicle_plate), ("Profil", "34 ABC 123"))
        detail = self.client.get(reverse("folio_guest", args=[reservation.pk, guest.pk]))
        self.assertEqual(detail.context["form"]["vehicle_plate"].value(), "")

    def test_customer_tab_autosave_rejects_conflicts_invalid_values_and_other_reservations(self):
        reservation = self.create_reservation()
        guest = self.create_saved_guest(reservation)
        url = reverse("reservation_guest_field", args=[reservation.pk, guest.pk])
        for field, value, expected_status in (
            ("first_name", "", 400), ("last_name", "x" * 101, 400),
            ("first_name", "A\x00B", 400), ("nationality", "TR", 400),
            ("first_name", "Yeni", 409),
        ):
            with self.subTest(field=field, value=value):
                response = self.client.post(url, {"field": field, "value": value, "expected": "stale"})
                self.assertEqual(response.status_code, expected_status)
        other = self.create_reservation(reservation_id="1001")
        self.assertEqual(self.client.post(reverse("reservation_guest_field", args=[other.pk, guest.pk]), {
            "field": "first_name", "value": "Yeni", "expected": "Ada",
        }).status_code, 404)
        reservation.room_count = 2
        reservation.save(update_fields=["room_count"])
        self.assertEqual(self.client.post(url, {"field": "first_name", "value": "Yeni", "expected": "Ada"}).status_code, 409)
        self.assertContains(
            self.client.get(reverse("reservation_screen", args=[reservation.pk])),
            'data-room-plan-distribution-form',
        )
        reservation.room_count = 1
        reservation.status = Reservation.Status.CHECKED_IN
        reservation.save(update_fields=["room_count", "status"])
        self.assertEqual(self.client.post(url, {"field": "first_name", "value": "Yeni", "expected": "Ada"}).status_code, 200)
        reservation.status = Reservation.Status.CHECKED_OUT
        reservation.save(update_fields=["status"])
        self.assertEqual(self.client.post(url, {"field": "first_name", "value": "Başka", "expected": "Yeni"}).status_code, 409)
        guest.refresh_from_db()
        self.assertEqual(guest.first_name, "Yeni")
        self.client.logout()
        self.assertEqual(self.client.post(url, {"field": "first_name", "value": "Yeni", "expected": "Ada"}).status_code, 302)

    def test_multiroom_customer_tab_saves_only_valid_per_room_guest_counts(self):
        reservation = self.create_reservation(room_count=2, guest_count=3)
        second_room = Room.objects.create(number="200A", room_type=self.room.room_type)
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        self.create_saved_guest(reservation, room=self.room)
        plans = list(reservation.room_plans.all())
        url = reverse("reservation_screen", args=[reservation.pk])

        page = self.client.get(url)
        self.assertContains(page, 'data-reservation-tab="customers"')
        self.assertNotContains(page, 'data-reservation-tab="customers" disabled')
        self.assertContains(page, 'data-room-plan-distribution-form')
        self.assertContains(page, reverse("registration_card_room", args=[reservation.pk, self.room.pk]))
        self.assertContains(page, reverse("registration_card_room", args=[reservation.pk, second_room.pk]))

        invalid_sum = self.client.post(url, {
            "action": "save_room_distribution",
            "plan_id": [str(plan.pk) for plan in plans],
            "planned_guest_count": ["1", "1"],
        })
        self.assertRedirects(invalid_sum, f"{url}?tab=customers")
        self.assertEqual(
            list(reservation.room_plans.values_list("planned_guest_count", flat=True)),
            [None, None],
        )

        over_capacity = self.client.post(url, {
            "action": "save_room_distribution",
            "plan_id": [str(plan.pk) for plan in plans],
            "planned_guest_count": ["0", "3"],
        })
        self.assertRedirects(over_capacity, f"{url}?tab=customers")
        self.assertEqual(
            list(reservation.room_plans.values_list("planned_guest_count", flat=True)),
            [None, None],
        )

        saved = self.client.post(url, {
            "action": "save_room_distribution",
            "plan_id": [str(plan.pk) for plan in plans],
            "planned_guest_count": ["1", "2"],
        })
        self.assertRedirects(saved, f"{url}?tab=customers")
        reservation.refresh_from_db()
        self.assertTrue(reservation.has_complete_room_guest_distribution)
        self.assertEqual(
            list(reservation.room_plans.values_list("planned_guest_count", flat=True)),
            [1, 2],
        )
        second_plan = reservation.room_plans.get(position=2)
        page = self.client.get(f"{url}?tab=customers")
        self.assertContains(
            page,
            reverse(
                "reservation_room_plan_guest_slot_entry",
                args=[reservation.pk, second_plan.pk, 1],
            ),
        )
        self.assertContains(
            page,
            f"?reservation={reservation.pk}&amp;plan={second_plan.pk}&amp;slot=1",
        )
        entry = self.client.get(reverse(
            "reservation_room_plan_guest_slot_entry",
            args=[reservation.pk, second_plan.pk, 1],
        ))
        self.assertEqual(entry.status_code, 200)
        search = self.client.get(
            f'{reverse("customer_search")}?reservation={reservation.pk}'
            f'&plan={second_plan.pk}&slot=1'
        )
        self.assertEqual(search.status_code, 200)
        self.assertContains(
            search,
            reverse(
                "reservation_room_plan_guest_slot_customer",
                args=[reservation.pk, second_plan.pk, 1],
            ),
        )

        customer = Customer.objects.create(**{
            **self.guest_data(first_name="İkinci", last_name="Oda"),
            "birth_date": date(1990, 1, 1),
        })
        selected = self.client.post(
            reverse(
                "reservation_room_plan_guest_slot_customer",
                args=[reservation.pk, second_plan.pk, 1],
            ),
            {"customer": customer.pk},
        )
        self.assertEqual(selected.json(), {
            "redirect_url": f"{url}?tab=customers",
        })
        second_guest = reservation.guests.get(customer=customer)
        self.assertEqual(second_guest.room, second_room)
        self.assertEqual(second_guest.room_plan, second_plan)

        removed_slot = self.client.post(reverse(
            "reservation_room_plan_guest_slot_remove",
            args=[reservation.pk, second_plan.pk, 2],
        ))
        self.assertRedirects(removed_slot, f"{url}?tab=customers")
        second_plan.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(second_plan.planned_guest_count, 1)
        self.assertEqual(reservation.guest_count, 2)

        removed_guest = self.client.post(reverse(
            "reservation_guest_remove", args=[reservation.pk, second_guest.pk],
        ))
        self.assertRedirects(removed_guest, f"{url}?tab=customers")
        second_plan.refresh_from_db()
        reservation.refresh_from_db()
        customer.refresh_from_db()
        self.assertEqual(second_plan.planned_guest_count, 0)
        self.assertEqual(reservation.guest_count, 1)
        self.assertEqual(customer.first_name, "İkinci")

    def test_multiroom_guest_without_room_is_explicitly_assigned_to_a_plan(self):
        reservation = self.create_reservation(room=None, room_count=2, guest_count=2)
        guest = self.create_saved_guest(reservation, room=None)
        plans = list(reservation.room_plans.all())
        url = reverse("reservation_screen", args=[reservation.pk])

        self.client.post(url, {
            "action": "save_room_distribution",
            "plan_id": [str(plan.pk) for plan in plans],
            "planned_guest_count": ["1", "1"],
        })
        page = self.client.get(f"{url}?tab=customers")
        self.assertContains(page, "Bazı kayıtlı misafirlerin oda planı bilinmiyor")

        assigned = self.client.post(url, {
            "action": "assign_guest_room_plans",
            "guest_id": [str(guest.pk)],
            "guest_room_plan_id": [str(plans[0].pk)],
        })
        self.assertRedirects(assigned, f"{url}?tab=customers")
        guest.refresh_from_db()
        self.assertEqual(guest.room_plan, plans[0])
        self.assertIsNone(guest.room)
        page = self.client.get(f"{url}?tab=customers")
        self.assertNotContains(page, "Bazı kayıtlı misafirlerin oda planı bilinmiyor")
        self.assertContains(page, 'data-guest-edit-row')

    def test_customer_search_assigns_existing_profile_to_stay_snapshot(self):
        reservation = self.create_reservation()
        guest = self.create_saved_guest(reservation)
        customer = Customer.objects.create(**{
            **self.guest_data(first_name="Profil", last_name="Seçilen", nationality="TC"),
            "birth_date": date(1990, 1, 1), "vehicle_plate": "34 XYZ 987",
        })
        search_url = f'{reverse("customer_search")}?reservation={reservation.pk}&guest={guest.pk}'
        search = self.client.get(search_url)
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.context["assignment_guest"], guest)
        self.assertContains(search, f'data-assignment-url="{reverse("reservation_guest_customer", args=[reservation.pk, guest.pk])}"')
        self.assertContains(search, 'data-customer-assignment="true"')
        self.assertContains(search, 'data-initial-focus')
        save_url = reverse("reservation_guest_customer", args=[reservation.pk, guest.pk])
        response = self.client.post(save_url, {"customer": customer.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["redirect_url"], f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers')
        guest.refresh_from_db()
        customer.refresh_from_db()
        self.assertEqual(guest.customer, customer)
        self.assertEqual((guest.first_name, guest.last_name, guest.vehicle_plate, guest.citizenship),
                         ("Profil", "Seçilen", "34 XYZ 987", Guest.Citizenship.TURKISH))
        self.assertEqual((customer.first_name, customer.last_name), ("Profil", "Seçilen"))
        self.assertContains(self.client.get(f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers'),
                            'data-initial-tab="customers"')

    def test_customer_search_assignment_guards_reservation_guest_and_status(self):
        reservation = self.create_reservation()
        guest = self.create_saved_guest(reservation)
        customer = Customer.objects.create(first_name="Profil", last_name="Müşteri")
        base = reverse("reservation_guest_customer", args=[reservation.pk, guest.pk])
        self.assertEqual(self.client.post(base, {"customer": "invalid"}).status_code, 400)
        self.assertEqual(self.client.post(base, {"customer": 999999}).status_code, 404)
        incomplete = self.client.post(base, {"customer": customer.pk})
        self.assertEqual(incomplete.status_code, 400)
        self.assertIn("zorunlu bilgiler eksik", incomplete.json()["error"])
        guest.refresh_from_db()
        self.assertIsNone(guest.customer_id)
        other = self.create_reservation(reservation_id="1001")
        self.assertEqual(self.client.post(reverse("reservation_guest_customer", args=[other.pk, guest.pk]), {
            "customer": customer.pk,
        }).status_code, 404)
        self.assertEqual(self.client.get(f'{reverse("customer_search")}?reservation={reservation.pk}&guest=999999').status_code, 404)
        reservation.room_count = 2
        reservation.save(update_fields=["room_count"])
        self.assertEqual(self.client.get(f'{reverse("customer_search")}?reservation={reservation.pk}&guest={guest.pk}').status_code, 404)
        reservation.room_count = 1
        reservation.status = Reservation.Status.CHECKED_OUT
        reservation.save(update_fields=["room_count", "status"])
        self.assertEqual(self.client.post(base, {"customer": customer.pk}).status_code, 409)
        self.assertEqual(self.client.get(f'{reverse("customer_search")}?reservation={reservation.pk}&guest={guest.pk}').status_code, 404)
        guest.refresh_from_db()
        self.assertIsNone(guest.customer_id)
        self.client.logout()
        self.assertEqual(self.client.post(base, {"customer": customer.pk}).status_code, 302)

    def test_customer_tab_removes_only_reserved_guest_and_preserves_profile(self):
        reservation = self.create_reservation(guest_count=2)
        customer = Customer.objects.create(first_name="Profil", last_name="Korunacak")
        guest = self.create_saved_guest(reservation, customer=customer)
        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(page, f'data-url="{reverse("reservation_guest_remove", args=[reservation.pk, guest.pk])}"')
        self.assertContains(page, 'data-guest-remove-form')
        response = self.client.post(reverse("reservation_guest_remove", args=[reservation.pk, guest.pk]))
        self.assertRedirects(response, f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers')
        reservation.refresh_from_db()
        customer.refresh_from_db()
        self.assertEqual(reservation.guest_count, 1)
        self.assertFalse(reservation.guests.filter(pk=guest.pk).exists())
        self.assertEqual((customer.first_name, customer.last_name), ("Profil", "Korunacak"))
        self.assertTrue(Customer.objects.filter(pk=customer.pk).exists())

    def test_customer_tab_guest_removal_rejects_last_guest_checked_in_and_other_reservations(self):
        reservation = self.create_reservation()
        guest = self.create_saved_guest(reservation)
        remove_url = reverse("reservation_guest_remove", args=[reservation.pk, guest.pk])
        self.client.post(remove_url)
        reservation.refresh_from_db()
        guest.refresh_from_db()
        self.assertEqual(reservation.guest_count, 1)
        self.assertTrue(reservation.guests.filter(pk=guest.pk).exists())
        reservation.guest_count = 2
        reservation.status = Reservation.Status.CHECKED_IN
        reservation.save(update_fields=["guest_count", "status"])
        self.client.post(remove_url)
        self.assertTrue(reservation.guests.filter(pk=guest.pk).exists())
        other = self.create_reservation(reservation_id="1001")
        self.assertEqual(self.client.post(reverse("reservation_guest_remove", args=[other.pk, guest.pk])).status_code, 404)
        reservation.status = Reservation.Status.RESERVED
        reservation.save(update_fields=["status"])
        reservation.room_count = 2
        reservation.save(update_fields=["room_count"])
        self.client.post(remove_url)
        self.assertTrue(reservation.guests.filter(pk=guest.pk).exists())
        self.client.logout()
        self.assertEqual(self.client.post(remove_url).status_code, 302)

    def test_customer_tab_removes_blank_slots_without_deleting_registered_guests(self):
        reservation = self.create_reservation(guest_count=3)
        guest = self.create_saved_guest(reservation)
        remove_url = reverse("reservation_guest_slot_remove", args=[reservation.pk, 2])
        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(page, f'data-url="{remove_url}"')
        self.assertRedirects(
            self.client.post(remove_url),
            f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers',
        )
        reservation.refresh_from_db()
        self.assertEqual(reservation.guest_count, 2)
        self.assertEqual(reservation.room_plans.get().planned_guest_count, 2)
        self.assertTrue(reservation.guests.filter(pk=guest.pk).exists())
        reservation.status = Reservation.Status.CHECKED_IN
        reservation.save(update_fields=["status"])
        remove_url = reverse("reservation_guest_slot_remove", args=[reservation.pk, 2])
        self.client.post(remove_url)
        reservation.refresh_from_db()
        self.assertEqual(reservation.guest_count, 1)
        self.assertEqual(reservation.room_plans.get().planned_guest_count, 1)
        self.assertTrue(reservation.guests.filter(pk=guest.pk).exists())
        self.assertEqual(self.client.post(remove_url).status_code, 302)
        self.assertEqual(self.client.post(
            reverse("reservation_guest_slot_remove", args=[reservation.pk, 0]),
        ).status_code, 302)

    def test_legacy_folio_guest_slot_url_resolves_single_room_plan_for_second_guest(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, guest_count=2,
        )
        plan = reservation.room_plans.order_by("position").first()
        plan.planned_guest_count = 2
        plan.save(update_fields=["planned_guest_count"])
        first_guest = self.create_saved_guest(reservation)
        url = reverse("reservation_guest_slot_entry", args=[reservation.pk, 2])

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["reservation"], reservation)
        self.assertIsNone(response.context["guest"])
        self.assertTrue(reservation.guests.filter(pk=first_guest.pk).exists())

    def test_customer_tab_blank_detail_creates_guest_without_changing_planned_count(self):
        reservation = self.create_reservation(guest_count=2)
        first_guest = self.create_saved_guest(reservation)
        url = reverse("reservation_guest_slot_entry", args=[reservation.pk, 2])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertIsNone(page.context["customer"])
        self.assertNotContains(page, 'class="old-button"')
        data = {
            **self.guest_data(first_name="Mina"), "credit_type": "standard",
            "discount_percent": "0",
        }
        self.assertRedirects(
            self.client.post(url, data),
            f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers',
        )
        reservation.refresh_from_db()
        self.assertEqual(reservation.guest_count, 2)
        self.assertEqual(reservation.guests.count(), 2)
        self.assertEqual(reservation.guests.get(first_name="Mina").customer.first_name, "Mina")
        self.assertTrue(reservation.guests.filter(pk=first_guest.pk).exists())
        self.assertContains(self.client.get(reverse("reservation_screen", args=[reservation.pk])),
                            'value="Mina"')

    def test_customer_tab_blank_search_adds_existing_profiles_and_allows_profile_reuse(self):
        reservation = self.create_reservation(guest_count=3)
        customer = Customer.objects.create(**{
            **self.guest_data(first_name="Aynı", last_name="Müşteri"),
            "birth_date": date(1990, 1, 1),
        })
        search_url = f'{reverse("customer_search")}?reservation={reservation.pk}&slot=1'
        search = self.client.get(search_url)
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.context["assignment_slot"], 1)
        self.assertContains(search, f'data-assignment-url="{reverse("reservation_guest_slot_customer", args=[reservation.pk, 1])}"')
        response = self.client.post(
            reverse("reservation_guest_slot_customer", args=[reservation.pk, 1]),
            {"customer": customer.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(reservation.guests.count(), 1)
        self.assertEqual(reservation.guest_count, 3)
        self.assertContains(self.client.get(
            f'{reverse("customer_search")}?reservation={reservation.pk}&slot=2',
        ), f'href="{reverse("reservation_guest_slot_entry", args=[reservation.pk, 2])}"')
        self.assertEqual(self.client.post(
            reverse("reservation_guest_slot_customer", args=[reservation.pk, 2]),
            {"customer": customer.pk},
        ).status_code, 200)
        self.assertEqual(reservation.guests.filter(customer=customer).count(), 2)
        self.assertEqual(reservation.guest_count, 3)

    def test_customer_tab_blank_guest_entry_and_search_reject_occupied_or_unavailable_slots(self):
        reservation = self.create_reservation(guest_count=2)
        guest = self.create_saved_guest(reservation)
        occupied = reverse("reservation_guest_slot_entry", args=[reservation.pk, 1])
        self.assertEqual(self.client.get(occupied).status_code, 404)
        self.assertEqual(self.client.get(
            f'{reverse("customer_search")}?reservation={reservation.pk}&slot=1',
        ).status_code, 404)
        self.assertEqual(self.client.get(reverse("reservation_guest_slot_entry", args=[reservation.pk, 3])).status_code, 404)
        reservation.status = Reservation.Status.CHECKED_OUT
        reservation.save(update_fields=["status"])
        self.assertEqual(self.client.get(reverse("reservation_guest_slot_entry", args=[reservation.pk, 2])).status_code, 404)
        self.assertEqual(self.client.post(
            reverse("reservation_guest_slot_customer", args=[reservation.pk, 2]),
            {"customer": Customer.objects.create(first_name="X", last_name="Y").pk},
        ).status_code, 409)
        self.assertTrue(reservation.guests.filter(pk=guest.pk).exists())

    def test_registration_card_for_single_room_uses_guests_and_empty_slots(self):
        reservation = self.create_reservation(
            guest_count=3, status=Reservation.Status.CHECKED_IN,
            check_in=self.business_date, check_out=self.business_date + timedelta(days=1),
        )
        first = self.create_saved_guest(reservation, first_name="Birinci", last_name="Misafir")
        self.create_saved_guest(reservation, first_name="Ikinci", last_name="Misafir")
        url = reverse("registration_card", args=[reservation.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["lead_guest"], first)
        self.assertEqual(len(response.context["guest_rows"]), 3)
        self.assertContains(response, "Birinci")
        self.assertContains(response, "Ikinci")
        self.assertContains(response, 'data-print-folio')
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertContains(self.client.get(reverse("room_folio", args=[reservation.pk])), f'href="{url}"')
        self.assertContains(self.client.get(reverse("rooms")), f'href="{url}"')
        self.assertContains(self.client.get(reverse("reservation_screen", args=[reservation.pk])), f'href="{url}"')

    def test_registration_card_fallback_and_multiroom_guard(self):
        reservation = self.create_reservation(guest_count=2, room=None)
        url = reverse("registration_card", args=[reservation.pk])
        response = self.client.get(url)
        self.assertEqual(len(response.context["guest_rows"]), 2)
        self.assertContains(response, reservation.guest_first_name)
        self.assertContains(response, reservation.guest_last_name)
        reservation.room_count = 2
        reservation.save(update_fields=["room_count"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_multiroom_registration_card_only_shows_guests_in_chosen_room(self):
        other_room = Room.objects.get(number="100B")
        reservation = self.create_reservation(
            room_count=2, guest_count=2, status=Reservation.Status.CHECKED_IN,
            check_in=self.business_date, check_out=self.business_date + timedelta(days=1),
        )
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=other_room)
        first = self.create_saved_guest(reservation, first_name="Birinci", room=self.room)
        second = self.create_saved_guest(reservation, first_name="Ikinci", room=other_room)
        url = reverse("registration_card_room", args=[reservation.pk, other_room.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["guest_rows"], [second])
        self.assertEqual(response.context["guest_count"], 1)
        self.assertContains(response, "Ikinci")
        self.assertNotContains(response, "Birinci")
        self.assertContains(response, other_room.number)
        self.assertContains(self.client.get(reverse("rooms")), f'href="{url}"')
        self.assertEqual(self.client.get(reverse("registration_card", args=[reservation.pk])).status_code, 404)

        first.room = None
        first.save(update_fields=["room"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get(reverse("rooms")), f'href="{url}"')
        first.room = self.room
        first.save(update_fields=["room"])
        reservation.guest_count = 3
        reservation.save(update_fields=["guest_count"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_registration_card_pdf_download_and_unsupported_characters(self):
        reservation = self.create_reservation(
            guest_first_name="Çağrı", guest_last_name="Şahin", guest_count=2,
        )
        url = reverse("registration_card", args=[reservation.pk])
        response = self.client.get(url, {"format": "pdf"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertIn("no-store", response.headers["Cache-Control"])

        reservation.guest_first_name = "محمد"
        reservation.save(update_fields=["guest_first_name"])
        response = self.client.get(url, {"format": "pdf"})
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "Yazdır menüsünden PDF olarak kaydedin.", status_code=422)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.client.logout()
        self.assertEqual(self.client.get(url, {"format": "pdf"}).status_code, 302)

    def test_single_guest_transfer_moves_guest_into_target_reservation(self):
        source_room = self.room
        target_room = Room.objects.exclude(pk=source_room.pk).first()
        source = self.create_reservation(
            reservation_id="GUEST-MOVE-SOURCE", status=Reservation.Status.CHECKED_IN,
            guest_count=2, checked_in_on=self.business_date,
            check_in=self.business_date - timedelta(days=1),
            check_out=self.business_date + timedelta(days=2),
        )
        target = self.create_reservation(
            reservation_id="GUEST-MOVE-TARGET", room=target_room,
            status=Reservation.Status.CHECKED_IN, guest_count=1,
            checked_in_on=self.business_date, guest_first_name="Hicran",
            check_in=self.business_date - timedelta(days=1),
            check_out=self.business_date + timedelta(days=2),
        )
        doruk = self.create_saved_guest(
            source, first_name="Doruk", document_number="DORUK-PASSPORT",
        )
        doruk.room = source_room
        doruk.save(update_fields=["room"])
        burak = self.create_saved_guest(
            source, first_name="Burak", document_number="BURAK-PASSPORT",
        )
        burak.room = source_room
        burak.save(update_fields=["room"])
        hicran = self.create_saved_guest(
            target, first_name="Hicran", document_number="HICRAN-PASSPORT",
        )
        hicran.room = target_room
        hicran.save(update_fields=["room"])

        response = self.client.post(
            reverse("room_transfer", args=[source.pk]),
            {
                "action": "transfer_guest",
                "guest_id": doruk.pk,
                "source_room": source_room.pk,
                "target_room": target_room.pk,
                "transfer_date": self.business_date.isoformat(),
                "date": self.business_date.isoformat(),
            },
        )

        self.assertRedirects(response, reverse("room_folio", args=[target.pk]))
        doruk.refresh_from_db()
        source.refresh_from_db()
        target.refresh_from_db()
        self.assertEqual(doruk.reservation_id, target.pk)
        self.assertEqual(doruk.room_id, target_room.pk)
        self.assertEqual(doruk.document_number, "DORUK-PASSPORT")
        self.assertEqual(source.guest_count, 1)
        self.assertEqual(target.guest_count, 2)
        self.assertCountEqual(source.guests.all(), [burak])
        self.assertCountEqual(target.guests.all(), [hicran, doruk])
        self.assertContains(self.client.get(reverse("room_folio", args=[source.pk])), "Burak")
        self.assertNotContains(self.client.get(reverse("room_folio", args=[source.pk])), "Doruk")
        self.assertContains(self.client.get(reverse("room_folio", args=[target.pk])), "Doruk")

    def test_room_folio_uses_reserved_guest_count_before_guest_records_exist(self):
        reservation = self.create_reservation(
            status=Reservation.Status.RESERVED, guest_count=2,
        )
        response = self.client.get(
            f"{reverse('room_folio', args=[reservation.pk])}?room={self.room.pk}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["guest_rows"]), 2)
        self.assertEqual(response.context["guest_rows"][0]["first_name"], reservation.guest_first_name)
        self.assertEqual(response.context["guest_rows"][1]["first_name"], "")
        self.assertEqual(response.context["guest_rows"][1]["check_in_date"], reservation.check_in)
        self.assertEqual(response.context["guest_rows"][1]["check_out_date"], reservation.check_out)
        self.assertContains(response, 'data-section-title="Misafirler (2)"')
        second_slot_url = reverse("reservation_guest_slot_entry", args=[reservation.pk, 2])
        self.assertContains(response, f'data-guest-slot-url="{second_slot_url}?popup=1&amp;return_to=folio"')
        self.assertContains(response, "2 kişi")
        self.assertNotContains(response, "0 misafir kaydı")

    def test_room_folio_guest_slot_uses_room_plan_when_opened_by_room(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=2,
        )
        plan = reservation.room_plans.order_by("position").first()
        plan.room = self.room
        plan.save(update_fields=["room"])
        self.create_saved_guest(reservation, room=self.room, room_plan=plan)
        response = self.client.get(
            f"{reverse('room_folio', args=[reservation.pk])}?room={self.room.pk}",
        )
        self.assertEqual(response.status_code, 200)
        second_slot_url = reverse(
            "reservation_room_plan_guest_slot_entry",
            args=[reservation.pk, plan.pk, 2],
        )
        self.assertContains(
            response,
            f'data-guest-slot-url="{second_slot_url}?popup=1&amp;return_to=folio"',
        )
        self.assertContains(
            response,
            f'href="{second_slot_url}?popup=1&amp;return_to=folio"',
        )
        entry = self.client.get(reverse(
            "reservation_room_plan_guest_slot_entry",
            args=[reservation.pk, plan.pk, 2],
        ))
        self.assertEqual(entry.status_code, 200)

    def test_room_folio_displays_actual_data_and_preserves_existing_actions(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        self.create_saved_guest(reservation)
        self.create_payment(reservation, "300.00")
        audit = NightAudit.objects.create(date=self.today - timedelta(days=1), completed_by=self.user)
        NightAuditPosting.objects.create(
            audit=audit, reservation=reservation, room_number=self.room.number,
            guest_name=reservation.guest_name, currency="TRY", amount="120.00",
            exchange_rate="1", total_try="120.00",
        )
        response = self.client.get(reverse("room_folio", args=[reservation.pk]))
        for value in ("Misafir Kartı", "Ada", "Yilmaz", "300,00", "120,00", "100A", "-180,00 TL"):
            self.assertContains(response, value)
        self.assertContains(response, f'href="{reverse("room_payment", args=[reservation.pk])}"')
        self.assertContains(response, f'href="{reverse("check_out", args=[reservation.pk])}">Oda Checkout</a>')
        self.assertContains(response, 'disabled title="Henüz kullanılamıyor">Müşteri Checkout</button>')
        for label in ("Oda Transfer", "Kişi Transfer", "Otomatik Posting", "Provizyon"):
            self.assertContains(response, f'disabled title="Henüz kullanılamıyor">{label}</button>')
        self.assertContains(response, f'href="{reverse("reservation_screen", args=[reservation.pk])}"')
        self.assertContains(response, 'disabled title="Henüz kullanılamıyor"')
        self.assertContains(response, 'name="selected-movement"', count=2)
        self.assertContains(response, "Ödeme seç:")
        self.assertContains(response, "Konaklama hareketi seç:")
        self.assertContains(response, 'type="checkbox" name="selected-movement"', count=2)
        self.assertContains(response, 'value="payment-')
        self.assertContains(response, 'value="posting-')
        self.assertNotContains(response, 'checked')
        self.assertContains(response, 'data-movement-menu role="menu"')
        for label in ("Ters Kayıt", "Böl", "Böl (İşlem İptal)", "Transfer", "Tümünü Transfer",
                      "Fatura Kes", "Adisyon Görüntüle", "Adisyon Ödeme Görüntüle",
                      "Posting Görüntüle", "Tümünü Seç", "Folyo Yazdır", "Diğer"):
            self.assertContains(response, f'disabled title="Henüz kullanılamıyor">{label}</button>')
        self.assertContains(response, '<option value="arrival" selected>Giriş Tarihi Kuru</option>')
        self.assertNotContains(response, '>F</button>')

    def test_folio_invoice_preview_shows_stay_charges_and_keeps_official_issuance_unavailable(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        guest = self.create_saved_guest(reservation)
        payment = self.create_payment(reservation, "300.00")
        audit = NightAudit.objects.create(date=self.today - timedelta(days=1), completed_by=self.user)
        NightAuditPosting.objects.create(
            audit=audit, reservation=reservation, room_number=self.room.number,
            guest_name=reservation.guest_name, currency="TRY", amount="120.00",
            exchange_rate="1", total_try="120.00",
        )
        response = self.client.get(reverse("room_invoice", args=[reservation.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reservation.check_in.strftime("%d.%m.%Y"))
        self.assertContains(response, reservation.check_out.strftime("%d.%m.%Y"))
        self.assertEqual(response.context["selected_guest"], guest)
        self.assertContains(response, "FATURA ÖNİZLEMESİ")
        self.assertContains(response, "TASLAK · RESMİ FATURA DEĞİLDİR")
        self.assertContains(response, "GİB/e-Fatura numarası")
        self.assertContains(response, "120,00")
        self.assertContains(response, "300,00")
        self.assertContains(response, "Ada Yilmaz")
        self.assertContains(response, f'href="{reverse("room_invoice", args=[reservation.pk])}?guest={guest.pk}"')
        self.assertContains(response, f'data-invoice-print')
        self.assertContains(response, 'disabled title="E-posta gönderimi e-Fatura entegrasyonu tamamlandığında açılacak."')
        self.assertEqual(response.context["invoice_total"], Decimal("120.00"))
        self.assertEqual(response.context["payment_total"], Decimal(payment.total_try))
        folio = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertContains(folio, f'href="{reverse("room_invoice", args=[reservation.pk])}"')

    def test_folio_invoice_saves_address_only_to_the_selected_guest_customer_profile(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN, guest_count=2)
        guest = self.create_saved_guest(reservation)
        other_guest = self.create_saved_guest(reservation, first_name="Mina", last_name="Kaya")
        url = reverse("room_invoice", args=[reservation.pk])
        response = self.client.post(url, {
            "action": "save_address",
            "bill_to_guest": str(guest.pk),
            "invoice_date": self.business_date.isoformat(),
            "agency": "",
            "customer_name": "Ada Yilmaz",
            "tax_office": "Kadikoy",
            "tax_number": "1234567890",
            "address": "Fatura Caddesi 1",
            "postal_address": "",
            "description": "",
            "email": "ada@example.com",
            "layout": "income_cumulative",
        })
        self.assertRedirects(response, f"{url}?guest={guest.pk}")
        guest.refresh_from_db()
        other_guest.refresh_from_db()
        self.assertIsNotNone(guest.customer_id)
        self.assertIsNone(other_guest.customer_id)
        self.assertEqual(guest.customer.tax_office, "Kadikoy")
        self.assertEqual(guest.customer.tax_number, "1234567890")
        self.assertEqual(guest.customer.residence_address, "Fatura Caddesi 1")
        self.assertEqual(guest.customer.email, "ada@example.com")

    def test_folio_guest_rows_open_the_corresponding_stay(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN, guest_count=2)
        first = self.create_saved_guest(reservation)
        second = self.create_saved_guest(reservation, first_name="Mina", last_name="Kaya")
        page = self.client.get(reverse("room_folio", args=[reservation.pk]))
        for guest in (first, second):
            self.assertContains(page, f'href="{reverse("folio_guest", args=[reservation.pk, guest.pk])}"')
            self.assertContains(page, guest.first_name)
        self.assertContains(page, 'data-guest-row', count=2)
        self.assertContains(page, 'class="guest-cancel-select"', count=2)
        self.assertContains(page, f'data-guest-detail href="{reverse("folio_guest", args=[reservation.pk, first.pk])}"')
        self.assertContains(page, f'href="{reverse("customer_entry", args=[reservation.pk])}">Kişi Ekle</a>')
        self.assertContains(page, f'href="{reverse("reservation_screen", args=[reservation.pk])}"', count=1)
        details = self.client.get(reverse("folio_guest", args=[reservation.pk, second.pk]))
        self.assertEqual(details.context["form"]["first_name"].value(), "Mina")
        self.assertEqual(details.context["form"]["last_name"].value(), "Kaya")

    def test_folio_preview_includes_all_movements_and_authoritative_balance(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN, reservation_group=Reservation.ReservationGroup.INTERNET)
        self.create_saved_guest(reservation, first_name="Mina", last_name="Kaya")
        for _ in range(14):
            self.create_payment(reservation, "10.00")
        audit = NightAudit.objects.create(date=self.business_date, completed_by=self.user)
        NightAuditPosting.objects.create(
            audit=audit, reservation=reservation, room_number=self.room.number,
            guest_name=reservation.guest_name, currency="TRY", amount="120.00",
            exchange_rate="1", total_try="120.00",
        )
        ManualPosting.objects.create(
            reservation=reservation, business_date=self.business_date, created_by=self.user,
            account=ManualPosting.Account.MINIBAR, currency="TRY", amount="50",
            exchange_rate="1", total_currency="50", total_try="50", description="Test minibar",
        )
        url = reverse("folio_preview", args=[reservation.pk])
        self.assertContains(self.client.get(reverse("room_folio", args=[reservation.pk])), f'href="{url}"')
        response = self.client.get(url)
        self.assertContains(response, "Mina Kaya")
        self.assertContains(response, "INTERNET")
        self.assertContains(response, "Kur: 1,000000")
        self.assertContains(response, "Test minibar")
        self.assertContains(response, "Konaklama Bedeli")
        self.assertContains(response, "140,00")
        self.assertContains(response, "170,00")
        self.assertContains(response, "30,00 TL")
        self.assertContains(response, 'data-print-folio')
        self.assertContains(response, f'data-url="{reverse("reservation_edit", args=[reservation.pk])}?modal=1"')
        self.assertContains(response, 'data-preview-reservation-dialog')
        self.assertContains(response, 'name="folio-mode" disabled', count=6)
        self.assertEqual(response.content.count(b"10,00 TRY"), 14)
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_folio_preview_does_not_invent_missing_opening_balance(self):
        reservation = self.create_reservation(needs_opening_balance=True, opening_balance=None)
        response = self.client.get(reverse("folio_preview", args=[reservation.pk]))
        self.assertIsNone(response.context["balance"])
        self.assertContains(response, "<strong>Bakiye:</strong> Eksik")

    def test_folio_guest_menu_handles_empty_guest_list(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        page = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertContains(page, 'disabled title="Henüz misafir kaydı yok">Kişi Detay</button>')
        self.assertContains(page, f'href="{reverse("customer_entry", args=[reservation.pk])}">Kişi Ekle</a>')

    def test_folio_guest_edit_updates_only_selected_stay_and_profile(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        customer = Customer.objects.create(**{
            **self.guest_data(first_name="Profil"), "birth_date": date(1990, 1, 1),
        })
        guest = self.create_saved_guest(reservation, customer=customer, first_name="Konaklama")
        other = self.create_saved_guest(reservation, first_name="Mina")
        old_reservation = self.create_reservation(reservation_id="old", status=Reservation.Status.CHECKED_OUT)
        old_guest = self.create_saved_guest(old_reservation, customer=customer, first_name="Eski")
        url = reverse("folio_guest", args=[reservation.pk, guest.pk])
        self.assertEqual(self.client.get(url).context["form"]["first_name"].value(), "Konaklama")
        data = {**self.guest_data(first_name="Yeni"), "credit_type": "standard", "discount_percent": "0"}
        self.assertRedirects(self.client.post(url, data), reverse("room_folio", args=[reservation.pk]))
        for obj in (guest, customer, other, old_guest):
            obj.refresh_from_db()
        self.assertEqual(guest.first_name, "Yeni")
        self.assertEqual(customer.first_name, "Yeni")
        self.assertEqual(other.first_name, "Mina")
        self.assertEqual(old_guest.first_name, "Eski")
        self.assertEqual(reservation.guests.count(), 2)
        self.assertEqual(self.client.get(reverse("folio_guest", args=[old_reservation.pk, guest.pk])).status_code, 404)

    def test_folio_guest_save_updates_selected_existing_customer_profile(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        guest = self.create_saved_guest(reservation)
        customer = Customer.objects.create(**{
            **self.guest_data(first_name="Eski"), "birth_date": date(1990, 1, 1),
        })
        url = reverse("folio_guest", args=[reservation.pk, guest.pk])
        data = {
            **self.guest_data(first_name="Güncel"),
            "credit_type": "standard", "discount_percent": "0",
            "customer": str(customer.pk),
        }

        response = self.client.post(url, data)

        self.assertRedirects(response, reverse("room_folio", args=[reservation.pk]))
        customer.refresh_from_db()
        guest.refresh_from_db()
        self.assertEqual(customer.first_name, "Güncel")
        self.assertEqual(guest.customer_id, customer.pk)
        self.assertEqual(guest.first_name, "Güncel")
        self.assertEqual(Customer.objects.count(), 1)

    def test_folio_guest_without_profile_gets_one_on_valid_save(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        guest = self.create_saved_guest(reservation)
        url = reverse("folio_guest", args=[reservation.pk, guest.pk])
        data = {**self.guest_data(), "credit_type": "standard", "discount_percent": "0"}
        response = self.client.post(url, {**data, "first_name": ""})
        self.assertTrue(response.context["form"].has_error("first_name"))
        guest.refresh_from_db()
        self.assertIsNone(guest.customer_id)
        self.assertRedirects(self.client.post(url, data), reverse("room_folio", args=[reservation.pk]))
        guest.refresh_from_db()
        self.assertEqual(guest.customer.first_name, "Ada")
        self.assertEqual(reservation.guests.count(), 1)

    def test_folio_guest_edit_preserves_room_and_requires_login(self):
        second_room = Room.objects.exclude(pk=self.room.pk).first()
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN, room_count=2)
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        guest = self.create_saved_guest(reservation, room=second_room)
        url = reverse("folio_guest", args=[reservation.pk, guest.pk])
        self.assertEqual(self.client.get(url).context["form"]["stay_room"].value(), second_room.pk)
        data = {
            **self.guest_data(first_name="Yeni"), "credit_type": "standard",
            "discount_percent": "0", "stay_room": second_room.pk,
        }
        self.assertRedirects(self.client.post(url, data), reverse("room_folio", args=[reservation.pk]))
        guest.refresh_from_db()
        self.assertEqual(guest.room, second_room)
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_manual_folio_price_fills_only_missing_unposted_nights(self):
        check_in = self.business_date - timedelta(days=2)
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=check_in,
            check_out=self.business_date + timedelta(days=2),
            price=Decimal("120.00"),
            currency="USD",
        )
        existing_rate = ReservationNightlyRate.objects.create(
            reservation=reservation, service_date=check_in, amount=Decimal("90.00"),
        )
        posted_date = check_in + timedelta(days=1)
        audit = NightAudit.objects.create(date=posted_date, completed_by=self.user)
        posting = NightAuditPosting.objects.create(
            audit=audit, reservation=reservation, room_number=self.room.number,
            guest_name=reservation.guest_name, currency="USD", amount="100.00",
            exchange_rate="35", total_try="3500.00",
        )

        response = self.client.post(reverse("room_folio", args=[reservation.pk]), {
            "action": "set_manual_price",
            "price": "200.00",
            "currency": "USD",
            "exchange_rate_type": Reservation.ExchangeRateType.MONTH_START,
            "fixed_rate": "",
        })

        self.assertRedirects(response, reverse("room_folio", args=[reservation.pk]))
        reservation.refresh_from_db()
        posting.refresh_from_db()
        self.assertEqual(reservation.price, Decimal("200.00"))
        self.assertEqual(reservation.exchange_rate_type, Reservation.ExchangeRateType.MONTH_START)
        self.assertIsNone(reservation.exchange_rate)
        self.assertEqual(existing_rate.amount, Decimal("90.00"))
        self.assertEqual(posting.amount, Decimal("100.00"))
        self.assertFalse(ReservationNightlyRate.objects.filter(
            reservation=reservation, service_date=posted_date,
        ).exists())
        self.assertEqual(
            list(reservation.nightly_rates.order_by("service_date").values_list("amount", flat=True)),
            [Decimal("90.00"), Decimal("200.00"), Decimal("200.00")],
        )

    def test_folio_does_not_overwrite_distinct_room_type_prices(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN, room_count=2)
        first = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type="STD", room_count=1,
            guest_count=1, price=Decimal("100.00"), currency="TRY",
        )
        second = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=2, room_type="STD", room_count=1,
            guest_count=1, price=Decimal("200.00"), currency="USD",
        )
        plan = reservation.room_plans.get(position=2)
        plan.room_type_plan = second
        plan.save(update_fields=["room_type_plan"])
        url = reverse("room_folio", args=[reservation.pk])

        page = self.client.get(url, {"room_plan": plan.pk})
        self.assertEqual(page.context["displayed_price"], Decimal("200.00"))
        self.assertEqual(page.context["displayed_currency"], "USD")
        self.assertFalse(page.context["can_edit_folio_price"])
        self.assertFalse(self.client.get(url).context["can_edit_folio_price"])
        data = {
            "action": "set_manual_price", "price": "300.00", "currency": "TRY",
            "exchange_rate_type": Reservation.ExchangeRateType.MONTH_START, "fixed_rate": "",
        }
        self.client.post(url, data)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.price, Decimal("100.00"))
        self.assertEqual((second.price, second.currency), (Decimal("200.00"), "USD"))
        self.assertFalse(reservation.nightly_rates.exists())

        plan.room_type_plan = None
        plan.save(update_fields=["room_type_plan"])
        self.assertIsNone(self.client.get(url, {"room_plan": plan.pk}).context["displayed_price"])

    def test_room_price_edit_splits_shared_rate_plan_for_selected_room_only(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=2,
            board="RO", price=Decimal("120.00"),
        )
        shared = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type,
            room_count=2, guest_count=2, price=Decimal("120.00"), currency="TRY",
        )
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count = second.planned_guest_count = 1
        first.room_type_plan = second.room_type_plan = shared
        ReservationRoomPlan.objects.bulk_update(
            [first, second], ["planned_guest_count", "room_type_plan"],
        )
        screen_url = reverse("reservation_screen", args=[reservation.pk])
        options_url = reverse("reservation_room_options", args=[reservation.pk])
        page = self.client.get(screen_url)
        response = self.client.post(options_url, {
            "return_screen": "1",
            "signature": page.context["room_options_signature"],
            "room_plan_id": [str(first.pk), str(second.pk)],
            "board": ["RO", "RO"],
            "credit_type": ["standard", "standard"],
            "payment_type": ["self_payment", "self_payment"],
            "check_in": [reservation.check_in.isoformat()] * 2,
            "check_out": [reservation.check_out.isoformat()] * 2,
            "room_price": ["150.00", "120.00"],
            "room_currency": ["TRY", "TRY"],
        })
        self.assertRedirects(response, screen_url + "?tab=rooms")
        first.refresh_from_db()
        second.refresh_from_db()
        first_rate = first.room_type_plan
        second_rate = second.room_type_plan
        self.assertNotEqual(first_rate.pk, second_rate.pk)
        self.assertEqual((first_rate.price, first_rate.currency), (Decimal("150.00"), "TRY"))
        self.assertEqual((second_rate.price, second_rate.currency), (Decimal("120.00"), "TRY"))
        shared.refresh_from_db()
        self.assertEqual(shared.room_count, 1)

    def test_room_type_number_and_guest_count_are_saved_independently(self):
        shared = ReservationRoomTypePlan.objects.create(
            reservation=self.reservation, position=1, room_type="STD",
            room_count=2, guest_count=2, price=Decimal("120.00"), currency="TRY",
        )
        self.plan_204.room_type_plan = shared
        self.plan_205.room_type_plan = shared
        ReservationRoomPlan.objects.bulk_update(
            [self.plan_204, self.plan_205], ["room_type_plan"],
        )
        new_room = Room.objects.get(number="203")
        screen_url = reverse("reservation_screen", args=[self.reservation.pk])
        options_url = reverse("reservation_room_options", args=[self.reservation.pk])
        page = self.client.get(screen_url)
        response = self.client.post(options_url, {
            "return_screen": "1",
            "signature": page.context["room_options_signature"],
            "room_plan_id": [str(self.plan_204.pk), str(self.plan_205.pk)],
            "assigned_room_id": [str(new_room.pk), str(self.room_205.pk)],
            "room_type": ["TWN", "STD"],
            "room_guest_count": ["1", "1"],
            "board": ["RO", "RO"],
            "credit_type": ["standard", "standard"],
            "payment_type": ["self_payment", "self_payment"],
            "check_in": [self.reservation.check_in.isoformat()] * 2,
            "check_out": [self.reservation.check_out.isoformat()] * 2,
        })
        self.assertRedirects(response, screen_url + "?tab=rooms")
        self.plan_204.refresh_from_db()
        self.plan_205.refresh_from_db()
        first_type = self.plan_204.room_type_plan
        second_type = self.plan_205.room_type_plan
        self.assertNotEqual(first_type.pk, second_type.pk)
        self.assertEqual((first_type.room_type, first_type.room_count, first_type.guest_count), ("TWN", 1, 1))
        self.assertEqual((second_type.room_type, second_type.room_count, second_type.guest_count), ("STD", 1, 1))
        self.assertEqual(self.plan_204.room_id, new_room.pk)
        self.assertEqual(self.plan_205.room_id, self.room_205.pk)
        self.assertEqual(self.plan_204.planned_guest_count, 1)
        self.assertEqual(self.plan_205.planned_guest_count, 1)
        self.reservation.refresh_from_db()
        self.assertEqual(self.reservation.room_id, new_room.pk)
        self.assertEqual(
            list(self.reservation.additional_room_assignments.values_list("room_id", flat=True)),
            [self.room_205.pk],
        )
        self.assertEqual(self.reservation.assigned_room_numbers, f"{new_room.number}, {self.room_205.number}")

    def test_room_options_are_independent_and_reject_stale_forms(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, room_count=2, board="RO",
            credit_type="standard", payment_type="self_payment",
        )
        other_room = Room.objects.get(number="100B")
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=other_room)
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count, second.planned_guest_count = 1, 0
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        screen_url = reverse("reservation_screen", args=[reservation.pk])
        options_url = reverse("reservation_room_options", args=[reservation.pk])
        page = self.client.get(screen_url)
        data = {
            "return_screen": "1", "signature": page.context["room_options_signature"],
            "room_plan_id": [str(first.pk), str(second.pk)],
            "board": ["RO", "BB"],
            "credit_type": ["standard", "unlimited"],
            "payment_type": ["self_payment", "city_ledger"],
            "check_in": [reservation.check_in.isoformat()] * 2,
            "check_out": [reservation.check_out.isoformat()] * 2,
        }
        self.assertRedirects(self.client.post(options_url, data), screen_url + "?tab=rooms")
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.board, first.credit_type, first.payment_type), ("RO", "standard", "self_payment"))
        self.assertEqual((second.board, second.credit_type, second.payment_type), ("BB", "unlimited", "city_ledger"))
        self.assertEqual(reservation.board, "RO")
        folio = self.client.get(reverse("room_folio", args=[reservation.pk]), {"room_plan": second.pk})
        self.assertContains(folio, "BB")
        self.assertContains(folio, "City Ledger")
        data["board"] = ["BB", "RO"]
        response = self.client.post(options_url, data, follow=True)
        self.assertContains(response, "Oda bilgileri geçersiz veya değişmiş")
        second.refresh_from_db()
        self.assertEqual(second.board, "BB")

    def test_room_dates_and_individual_check_in_out(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.RESERVED, room_count=2, guest_count=1,
            check_in=day, check_out=day + timedelta(days=3),
        )
        other = Room.objects.get(number="100B")
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=other)
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count, second.planned_guest_count = 1, 0
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        screen_url = reverse("reservation_screen", args=[reservation.pk])
        options_url = reverse("reservation_room_options", args=[reservation.pk])
        page = self.client.get(screen_url)
        response = self.client.post(options_url, {
            "return_screen": "1", "signature": page.context["room_options_signature"],
            "room_plan_id": [str(first.pk), str(second.pk)],
            "board": ["RO", "BB"], "credit_type": ["standard", "unlimited"],
            "payment_type": ["self_payment", "city_ledger"],
            "check_in": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            "check_out": [(day + timedelta(days=2)).isoformat(), (day + timedelta(days=4)).isoformat()],
        })
        self.assertRedirects(response, screen_url + "?tab=rooms")
        reservation.refresh_from_db()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((reservation.check_in, reservation.check_out), (day, day + timedelta(days=4)))
        self.assertEqual((first.check_out, second.check_in), (day + timedelta(days=2), day + timedelta(days=1)))
        self.assertTrue(room_available_for_stay(other, day, day + timedelta(days=1)))
        self.assertFalse(room_available_for_stay(other, day + timedelta(days=1), day + timedelta(days=2)))
        self.client.post(reverse("room_plan_check_in", args=[reservation.pk, second.pk]))
        second.refresh_from_db()
        self.assertEqual(second.effective_status, Reservation.Status.RESERVED)
        self.client.post(reverse("room_plan_check_in", args=[reservation.pk, first.pk]))
        reservation.refresh_from_db()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(second.status, Reservation.Status.RESERVED)
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        # Simulate an older/partially migrated row: the parent is now
        # CHECKED_IN, room 1 has an explicit status, but room 2 is still NULL.
        # Room 2 must remain RESERVED rather than inherit the parent status.
        second.status = None
        second.checked_in_on = None
        second.save(update_fields=["status", "checked_in_on"])
        self.assertEqual(second.effective_status, Reservation.Status.RESERVED)
        self.create_saved_guest(reservation, room=self.room)
        snapshot = audit_snapshot(current_business_day())
        self.assertEqual(sum(row["room_count"] for row in snapshot["postings"]), 1)

        self.client.post(reverse("room_plan_check_out", args=[reservation.pk, first.pk]))
        first.refresh_from_db()
        second.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(first.status, Reservation.Status.CHECKED_OUT)
        self.assertEqual(second.status, Reservation.Status.RESERVED)
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertTrue(room_available_for_stay(self.room, day, day + timedelta(days=1)))
        self.assertEqual(
            sum(row["room_count"] for row in audit_snapshot(current_business_day())["postings"]), 1,
        )
        business_day = current_business_day()
        business_day.date = day + timedelta(days=1)
        business_day.save(update_fields=["date"])
        self.client.post(reverse("room_plan_check_in", args=[reservation.pk, second.pk]))
        second.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(second.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        snapshot = audit_snapshot(current_business_day())
        self.assertEqual(
            [(row["room_count"], row["room_plans"][0].pk) for row in snapshot["postings"]],
            [(1, second.pk)],
        )

    def test_room_guest_empty_rows_save_drafts_without_registering_guests(self):
        reservation = self.create_reservation(room_count=2, guest_count=3)
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count, second.planned_guest_count = 1, 2
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        screen_url = reverse("reservation_screen", args=[reservation.pk])
        draft_url = reverse("reservation_room_guest_draft", args=[reservation.pk, second.pk, 2])
        page = self.client.get(screen_url)
        self.assertEqual([len(section["rows"]) for section in page.context["room_plan_sections"]], [1, 2])
        self.assertContains(page, f'data-update-url="{draft_url}"')
        response = self.client.post(draft_url, {"field": "first_name", "value": "Deniz", "expected": ""})
        self.assertEqual(response.json(), {"value": "Deniz"})
        self.assertFalse(reservation.guests.exists())
        self.assertContains(self.client.get(screen_url), 'value="Deniz"')
        response = self.client.post(draft_url, {"field": "first_name", "value": "Eski", "expected": ""})
        self.assertEqual(response.status_code, 409)

        self.client.post(reverse("reservation_room_plan_guest_slot_remove", args=[reservation.pk, second.pk, 1]))
        self.assertEqual(second.guest_drafts.get().slot_number, 1)
        self.assertContains(self.client.get(screen_url), 'value="Deniz"')
        entry = self.client.get(reverse(
            "reservation_room_plan_guest_slot_entry", args=[reservation.pk, second.pk, 1],
        ))
        self.assertEqual(entry.context["form"]["first_name"].value(), "Deniz")

    def test_room_dates_reject_conflicts_without_partial_changes(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.RESERVED, room_count=2, guest_count=1,
            check_in=day, check_out=day + timedelta(days=2),
        )
        other = Room.objects.get(number="100B")
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=other)
        first, second = list(reservation.room_plans.order_by("position"))
        self.create_reservation(
            reservation_id="other", room=other, check_in=day + timedelta(days=2),
            check_out=day + timedelta(days=4),
        )
        screen_url = reverse("reservation_screen", args=[reservation.pk])
        page = self.client.get(screen_url)
        response = self.client.post(reverse("reservation_room_options", args=[reservation.pk]), {
            "return_screen": "1", "signature": page.context["room_options_signature"],
            "room_plan_id": [str(first.pk), str(second.pk)],
            "board": ["RO", "BB"], "credit_type": ["standard", "unlimited"],
            "payment_type": ["self_payment", "city_ledger"],
            "check_in": [day.isoformat(), day.isoformat()],
            "check_out": [(day + timedelta(days=2)).isoformat(), (day + timedelta(days=3)).isoformat()],
        }, follow=True)
        self.assertContains(response, "Seçilen oda bu tarihlerde müsait değil.")
        second.refresh_from_db()
        reservation.refresh_from_db()
        self.assertIsNone(second.check_out)
        self.assertEqual(reservation.check_out, day + timedelta(days=2))

    def test_room_check_in_requires_all_rooms_assigned(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.RESERVED, room_count=2, guest_count=1,
            check_in=day, check_out=day + timedelta(days=2),
        )
        first = reservation.room_plans.order_by("position").first()
        response = self.client.post(
            reverse("room_plan_check_in", args=[reservation.pk, first.pk]), follow=True,
        )
        self.assertContains(response, "Check-in öncesinde rezervasyonun tüm odalarını atayın.")
        reservation.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertEqual(first.effective_status, Reservation.Status.RESERVED)

    def test_room_checkout_keeps_other_room_active_and_retains_balance(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=2,
            check_in=day, check_out=day + timedelta(days=2), checked_in_on=day,
        )
        other = Room.objects.get(number="100B")
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=other)
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count = second.planned_guest_count = 1
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        payment = self.create_payment(reservation, "75.00")
        payment.room_plan = first
        payment.save(update_fields=["room_plan"])
        self.client.post(reverse("room_plan_check_out", args=[reservation.pk, first.pk]))
        reservation.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(second.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(room_plan_balance(first), Decimal("-75.00"))
        cards = self.client.get(reverse("rooms")).context["room_cards"]
        first_card = next(item for item in cards if item["room"].pk == self.room.pk)
        second_card = next(item for item in cards if item["room"].pk == other.pk)
        self.assertIsNone(first_card["reservation"])
        self.assertTrue(second_card["occupied"])
        page = self.client.get(reverse("room_folio", args=[reservation.pk]), {"room_plan": first.pk})
        self.assertEqual(page.context["balance"], Decimal("-75.00"))
        self.assertContains(self.client.get(reverse("reservation_screen", args=[reservation.pk])), f'?room_plan={first.pk}')

    def test_room_daily_rates_follow_the_selected_room_dates(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=1,
            check_in=day, check_out=day + timedelta(days=4),
        )
        first, second = list(reservation.room_plans.order_by("position"))
        first.check_in, first.check_out = day, day + timedelta(days=2)
        second.check_in, second.check_out = day + timedelta(days=1), day + timedelta(days=4)
        first_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type,
            room_count=1, guest_count=1, price=100, currency="TRY",
        )
        second_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=2, room_type=self.room.room_type,
            room_count=1, guest_count=0, price=200, currency="TRY",
        )
        first.room_type_plan, second.room_type_plan = first_type, second_type
        ReservationRoomPlan.objects.bulk_update(
            [first, second], ["check_in", "check_out", "room_type_plan"],
        )
        url = reverse("reservation_edit", args=[reservation.pk])
        response = self.client.post(url, {
            "action": "save_daily_rates", "room_type_plan": first_type.pk, "room_plan": first.pk,
            "room_signature": self.client.get(reverse("reservation_screen", args=[reservation.pk])).context["room_options_signature"],
            "daily_rate_enabled": "on", "channel_room_type": self.room.room_type,
            "service_date": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            "rate_currency": ["TRY", "TRY"], "rate_amount": ["110", "120"],
            "rate_is_free": ["off", "off"],
        })
        self.assertRedirects(response, url + "?modal=0")
        self.assertEqual(list(first_type.nightly_rates.values_list("amount", flat=True)), [Decimal("110"), Decimal("120")])
        self.assertFalse(second_type.nightly_rates.exists())
        response = self.client.post(url, {
            "action": "save_daily_rates", "room_type_plan": first_type.pk, "room_plan": second.pk,
            "daily_rate_enabled": "on", "channel_room_type": self.room.room_type,
        }, follow=True)
        self.assertContains(response, "Oda fiyat planı değişti")
        self.assertEqual(first_type.nightly_rates.count(), 2)

    def test_daily_price_tab_lists_each_room_night_and_currency_totals(self):
        day = self.business_date
        reservation = self.create_reservation(
            room_count=2, guest_count=2, check_in=day, check_out=day + timedelta(days=3),
        )
        second_room = Room.objects.get(number="100B")
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        first_room, second_room_plan = list(reservation.room_plans.order_by("position"))
        first_room.check_in, first_room.check_out = day, day + timedelta(days=2)
        second_room_plan.check_in, second_room_plan.check_out = day + timedelta(days=2), day + timedelta(days=3)
        first_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type,
            room_count=1, guest_count=1, price=5000, currency="TRY", daily_rate_enabled=True,
        )
        second_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=2, room_type=second_room.room_type,
            room_count=1, guest_count=1, price=3000, currency="USD",
        )
        first_room.room_type_plan, second_room_plan.room_type_plan = first_type, second_type
        ReservationRoomPlan.objects.bulk_update(
            [first_room, second_room_plan],
            ["check_in", "check_out", "room_type_plan"],
        )
        ReservationNightlyRate.objects.bulk_create([
            ReservationNightlyRate(
                reservation=reservation, room_type_plan=first_type,
                service_date=day + timedelta(days=offset), amount=amount, currency="TRY",
            )
            for offset, amount in enumerate((5000, 5100))
        ])

        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        rows = page.context["room_daily_price_rows"]
        self.assertEqual(
            [(row["room_type"], row["room_number"], row["amount"], row["currency"])
             for row in rows],
            [
                (self.room.room_type, self.room.number, Decimal("5000"), "TL"),
                (self.room.room_type, self.room.number, Decimal("5100"), "TL"),
                (second_room.room_type, second_room.number, Decimal("3000"), "USD"),
            ],
        )
        self.assertEqual(page.context["room_daily_price_totals"], [
            {"amount": Decimal("10100"), "currency": "TL"},
            {"amount": Decimal("3000"), "currency": "USD"},
        ])
        self.assertContains(page, 'data-reservation-tab="price-control"')
        self.assertContains(page, 'data-reservation-panel="price-control"')
        self.assertEqual(page.content.decode().count('data-daily-price-row'), 3)

        class FooterTotalsParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.in_footer = False
                self.current_cell = None
                self.cells = []

            def handle_starttag(self, tag, attrs):
                if tag == "tfoot":
                    self.in_footer = True
                elif tag == "td" and self.in_footer:
                    self.current_cell = []

            def handle_data(self, data):
                if self.current_cell is not None:
                    self.current_cell.append(data)

            def handle_endtag(self, tag):
                if tag == "td" and self.current_cell is not None:
                    self.cells.append("".join(self.current_cell).strip())
                    self.current_cell = None
                elif tag == "tfoot":
                    self.in_footer = False

        footer_parser = FooterTotalsParser()
        footer_parser.feed(page.content.decode())
        self.assertEqual(len(footer_parser.cells), 3)
        self.assertEqual(footer_parser.cells[0], footer_parser.cells[2])
        self.assertFalse(footer_parser.cells[1])
        self.assertTrue(footer_parser.cells[0])

    def test_daily_price_tab_marks_missing_enabled_night_and_hides_partial_totals(self):
        day = self.business_date
        reservation = self.create_reservation(
            room_count=2, guest_count=2, check_in=day, check_out=day + timedelta(days=2),
        )
        first, second = list(reservation.room_plans.order_by("position"))
        first_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type,
            room_count=1, guest_count=1, price=100, currency="TRY", daily_rate_enabled=True,
        )
        second_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=2, room_type=self.room.room_type,
            room_count=1, guest_count=1, price=200, currency="TRY",
        )
        first.room_type_plan, second.room_type_plan = first_type, second_type
        ReservationRoomPlan.objects.bulk_update([first, second], ["room_type_plan"])
        ReservationNightlyRate.objects.create(
            reservation=reservation, room_type_plan=first_type,
            service_date=day, amount=110, currency="TRY",
        )

        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertIsNone(page.context["room_daily_price_rows"][1]["amount"])
        self.assertEqual(page.context["room_daily_price_rows"][2]["amount"], Decimal("200"))
        self.assertEqual(page.context["room_daily_price_totals"], [])
        self.assertContains(page, "—")

    def test_room_price_and_board_changes_leave_other_rooms_and_guest_counts_unchanged(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=3,
            check_in=day, check_out=day + timedelta(days=2),
        )
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=Room.objects.get(number="100B"))
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count, second.planned_guest_count = 1, 2
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        source = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type,
            room_count=2, guest_count=3, price=100, currency="TRY", daily_rate_enabled=True,
        )
        ReservationNightlyRate.objects.create(
            reservation=reservation, room_type_plan=source, service_date=day, amount=110, currency="TRY",
        )
        url = reverse("reservation_screen", args=[reservation.pk])
        page = self.client.get(url)
        data = {
            "return_screen": "1", "signature": page.context["room_options_signature"],
            "room_plan_id": [first.pk, second.pk], "board": ["BB", "RO"],
            "credit_type": ["standard", "standard"], "payment_type": ["self_payment", "self_payment"],
            "check_in": [day.isoformat()] * 2,
            "check_out": [(day + timedelta(days=3)).isoformat(), (day + timedelta(days=2)).isoformat()],
            "room_price": ["150", "100"], "room_currency": ["TRY", "TRY"],
            "planned_guest_count": ["99", "99"],
        }
        response = self.client.post(reverse("reservation_room_options", args=[reservation.pk]), data)
        self.assertRedirects(response, url + "?tab=rooms")
        first.refresh_from_db()
        second.refresh_from_db()
        reservation.refresh_from_db()
        source.refresh_from_db()
        self.assertEqual((reservation.guest_count, first.planned_guest_count, second.planned_guest_count), (3, 1, 2))
        self.assertEqual((first.effective_board, second.effective_board), ("BB", "RO"))
        self.assertEqual(first.effective_check_out, day + timedelta(days=3))
        self.assertEqual(second.effective_check_out, day + timedelta(days=2))
        self.assertNotEqual(first.room_type_plan_id, second.room_type_plan_id)
        self.assertEqual((first.room_type_plan.price, first.room_type_plan.daily_rate_enabled), (Decimal("150"), False))
        self.assertEqual((source.price, source.room_count, source.guest_count, source.daily_rate_enabled), (Decimal("100"), 1, 2, True))
        self.assertEqual(source.nightly_rates.get().amount, Decimal("110"))
        self.assertEqual(sum(row["total"] for row in audit_snapshot(current_business_day())["postings"]), Decimal("260"))
        response = self.client.post(reverse("reservation_room_options", args=[reservation.pk]), data, follow=True)
        self.assertContains(response, "Oda bilgileri geçersiz veya değişmiş")

    def test_daily_rate_changes_split_only_the_selected_room_from_a_shared_plan(self):
        day = self.business_date
        reservation = self.create_reservation(
            room_count=2, guest_count=3, check_in=day, check_out=day + timedelta(days=2),
        )
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count, second.planned_guest_count = 1, 2
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        source = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type,
            room_count=2, guest_count=3, price=100, currency="TRY", daily_rate_enabled=True,
        )
        ReservationNightlyRate.objects.create(
            reservation=reservation, room_type_plan=source, service_date=day, amount=105, currency="TRY",
        )
        url = reverse("reservation_edit", args=[reservation.pk])
        data = {
            "action": "save_daily_rates", "room_type_plan": source.pk, "room_plan": first.pk,
            "room_signature": self.client.get(reverse("reservation_screen", args=[reservation.pk])).context["room_options_signature"],
            "daily_rate_enabled": "on", "channel_room_type": self.room.room_type,
            "service_date": [day.isoformat()], "rate_currency": ["TRY"],
            "rate_amount": ["120"], "rate_is_free": ["off"],
        }
        response = self.client.post(url, data, follow=True)
        self.assertContains(response, "Günlük fiyat satırları konaklama tarihleriyle eşleşmiyor.")
        self.assertEqual(reservation.room_type_plans.count(), 1)
        self.assertFalse(reservation.room_plans.filter(room_type_plan__isnull=False).exists())
        data.update({
            "service_date": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            "rate_currency": ["TRY", "TRY"], "rate_amount": ["120", "140"], "rate_is_free": ["off", "off"],
        })
        self.assertRedirects(self.client.post(url, data), url + "?modal=0")
        first.refresh_from_db()
        second.refresh_from_db()
        source.refresh_from_db()
        reservation.refresh_from_db()
        self.assertNotEqual(first.room_type_plan_id, second.room_type_plan_id)
        self.assertEqual(list(first.room_type_plan.nightly_rates.values_list("amount", flat=True)), [Decimal("120"), Decimal("140")])
        self.assertEqual(source.nightly_rates.get().amount, Decimal("105"))
        self.assertEqual((source.room_count, source.guest_count), (1, 2))
        self.assertEqual((reservation.room_count, reservation.guest_count), (2, 3))
        data["room_type_plan"] = first.room_type_plan_id
        data["room_signature"] = self.client.get(reverse("reservation_screen", args=[reservation.pk])).context["room_options_signature"]
        data["daily_rate_enabled"] = "off"
        self.client.post(url, data)
        source.refresh_from_db()
        self.assertTrue(source.daily_rate_enabled)
        self.assertEqual(source.nightly_rates.get().amount, Decimal("105"))
        self.assertFalse(first.room_type_plan.nightly_rates.exists())

    def test_room_assignment_uses_the_selected_row_and_its_own_dates(self):
        day = self.business_date
        target = Room.objects.get(number="100B")
        self.create_reservation(
            reservation_id="EARLIER-STAY", room=target,
            check_in=day, check_out=day + timedelta(days=1),
        )
        reservation = self.create_reservation(
            room=None, room_count=2, guest_count=3,
            check_in=day, check_out=day + timedelta(days=3),
        )
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count, second.planned_guest_count = 1, 2
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=target.room_type,
            room_count=2, guest_count=3, price=100, currency="TRY",
        )
        url = reverse("reservation_screen", args=[reservation.pk])
        options_url = reverse("reservation_room_options", args=[reservation.pk])
        data = {
            "return_screen": "1", "signature": self.client.get(url).context["room_options_signature"],
            "room_plan_id": [first.pk, second.pk], "assigned_room_id": ["", target.pk],
            "board": ["RO", "BB"], "credit_type": ["standard"] * 2,
            "payment_type": ["self_payment"] * 2,
            "check_in": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            "check_out": [(day + timedelta(days=1)).isoformat(), (day + timedelta(days=3)).isoformat()],
            "room_price": ["100", "100"], "room_currency": ["TRY"] * 2,
        }
        self.assertRedirects(self.client.post(options_url, data), url + "?tab=rooms")
        first.refresh_from_db()
        second.refresh_from_db()
        reservation.refresh_from_db()
        self.assertIsNone(first.room_id)
        self.assertEqual(second.room_id, target.pk)
        self.assertEqual(reservation.room_id, target.pk)
        self.assertEqual((first.planned_guest_count, second.planned_guest_count), (1, 2))
        data["signature"] = self.client.get(url).context["room_options_signature"]
        data["assigned_room_id"] = [target.pk, target.pk]
        response = self.client.post(options_url, data, follow=True)
        self.assertContains(response, "Her oda satırı için farklı ve geçerli bir oda seçin.")
        first.refresh_from_db()
        self.assertIsNone(first.room_id)

    def test_single_room_row_options_can_be_edited_and_saved(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day, check_out=day + timedelta(days=2),
        )
        plan = reservation.room_plans.get(position=1)
        ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=reservation.room_type,
            room_count=1, guest_count=reservation.guest_count, price=100, currency="TRY",
        )
        screen = reverse("reservation_screen", args=[reservation.pk])
        response = self.client.get(screen)
        self.assertContains(response, 'name="check_in" form="room-options-form"')
        data = {
            "return_screen": "1", "signature": response.context["room_options_signature"],
            "room_plan_id": [plan.pk], "assigned_room_id": [reservation.room_id],
            "board": ["BB"], "credit_type": ["standard"], "payment_type": ["self_payment"],
            "check_in": [day.isoformat()], "check_out": [(day + timedelta(days=3)).isoformat()],
            "room_price": ["175"], "room_currency": ["TRY"],
        }
        self.assertRedirects(self.client.post(reverse("reservation_room_options", args=[reservation.pk]), data), screen + "?tab=rooms")
        plan.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(plan.effective_check_out, day + timedelta(days=3))
        self.assertEqual(plan.effective_board, "BB")
        self.assertEqual(reservation.room_type_plans.get().price, Decimal("175"))

    def test_room_nightly_draft_saves_with_date_and_board_changes_without_a_prior_save(self):
        day = self.business_date
        reservation = self.create_reservation(
            room=None, room_count=2, guest_count=3,
            check_in=day, check_out=day + timedelta(days=2),
        )
        first, second = list(reservation.room_plans.order_by("position"))
        first.planned_guest_count, second.planned_guest_count = 1, 2
        ReservationRoomPlan.objects.bulk_update([first, second], ["planned_guest_count"])
        source = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type,
            room_count=2, guest_count=3, price=100, currency="TRY", daily_rate_enabled=True,
        )
        ReservationNightlyRate.objects.create(
            reservation=reservation, room_type_plan=source, service_date=day, amount=110, currency="TRY",
        )
        url = reverse("reservation_screen", args=[reservation.pk])
        options_url = reverse("reservation_room_options", args=[reservation.pk])
        payload = {
            "enabled": True, "channel_room_type": self.room.room_type, "rates": [
                {"service_date": (day + timedelta(days=index)).isoformat(),
                 "currency": "TRY", "amount": str(125 + index * 10), "is_free": False}
                for index in range(3)
            ],
        }
        data = {
            "return_screen": "1", "signature": self.client.get(url).context["room_options_signature"],
            "room_plan_id": [first.pk, second.pk], "board": ["BB", "RO"],
            "credit_type": ["standard"] * 2, "payment_type": ["self_payment"] * 2,
            "check_in": [day.isoformat()] * 2,
            "check_out": [(day + timedelta(days=3)).isoformat(), (day + timedelta(days=2)).isoformat()],
        }
        for invalid, message in [
            ("{", "Odanın günlük fiyat bilgileri geçersiz."),
            (json.dumps({**payload, "rates": payload["rates"][:2]}), "Günlük fiyat satırları konaklama tarihleriyle eşleşmiyor."),
        ]:
            data["room_daily_rates"] = [invalid, ""]
            response = self.client.post(options_url, data, follow=True)
            self.assertContains(response, message)
            first.refresh_from_db()
            self.assertIsNone(first.check_out)
            self.assertIsNone(first.board)
            self.assertEqual(reservation.room_type_plans.count(), 1)
        data["room_daily_rates"] = [json.dumps(payload), ""]
        self.assertRedirects(self.client.post(options_url, data), url + "?tab=rooms")
        first.refresh_from_db()
        second.refresh_from_db()
        source.refresh_from_db()
        self.assertNotEqual(first.room_type_plan_id, second.room_type_plan_id)
        self.assertEqual(list(first.room_type_plan.nightly_rates.values_list("amount", flat=True)), [Decimal("125"), Decimal("135"), Decimal("145")])
        self.assertEqual(source.nightly_rates.get().amount, Decimal("110"))
        self.assertEqual((first.effective_board, second.effective_board), ("BB", "RO"))
        self.assertEqual((first.planned_guest_count, second.planned_guest_count), (1, 2))
        self.assertEqual(first.effective_check_out, day + timedelta(days=3))
        self.assertEqual(second.effective_check_out, day + timedelta(days=2))

    def test_scoped_folio_price_post_does_not_change_common_plan(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN, room_count=2)
        type_plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type="STD", room_count=2,
            guest_count=1, price=Decimal("100.00"), currency="TRY",
        )
        plan = reservation.room_plans.get(position=1)
        url = f'{reverse("room_folio", args=[reservation.pk])}?room_plan={plan.pk}'
        self.client.post(url, {
            "action": "set_manual_price", "price": "300.00", "currency": "TRY",
            "exchange_rate_type": Reservation.ExchangeRateType.MONTH_START, "fixed_rate": "",
        })
        type_plan.refresh_from_db()
        self.assertEqual(type_plan.price, Decimal("100.00"))
        self.assertFalse(reservation.nightly_rates.exists())

    def test_daily_rate_is_used_for_audit_date_and_records_bulletin_date(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
            currency="USD",
            exchange_rate_type=Reservation.ExchangeRateType.DAILY,
            exchange_rate=None,
        )
        bulletin_date = self.business_date - timedelta(days=1)
        with patch(
            "hotel.night_audit.get_tcmb_rate_for_date",
            return_value=(Decimal("35.1234"), bulletin_date),
        ) as get_rate:
            snapshot = audit_snapshot(current_business_day())

        row = next(item for item in snapshot["postings"] if item["reservation"].pk == reservation.pk)
        get_rate.assert_called_once_with("USD", self.business_date)
        self.assertEqual(row["rate"], Decimal("35.1234"))
        self.assertEqual(row["rate_date"], bulletin_date)

    def test_audit_prices_each_room_type_plan_in_its_own_currency(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
            room_count=2,
            guest_count=1,
            currency="TRY",
        )
        additional_room = Room.objects.exclude(pk=self.room.pk).first()
        ReservationAdditionalRoom.objects.create(
            reservation=reservation, room=additional_room,
        )
        self.create_saved_guest(reservation)
        first = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type="ECO",
            room_count=1, guest_count=1, price=Decimal("100.00"), currency="USD",
        )
        second = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=2, room_type="QUAD",
            room_count=1, guest_count=0, price=Decimal("200.00"), currency="EUR",
        )

        with patch(
            "hotel.night_audit.get_tcmb_rate_for_date",
            side_effect=[
                (Decimal("35.00"), self.business_date),
                (Decimal("40.00"), self.business_date),
            ],
        ):
            snapshot = audit_snapshot(current_business_day())

        rows = [row for row in snapshot["postings"] if row["reservation"].pk == reservation.pk]
        self.assertEqual(
            [(row["plan"].pk, row["currency"], row["amount"], row["total"]) for row in rows],
            [
                (first.pk, "USD", Decimal("100.00"), Decimal("3500.00")),
                (second.pk, "EUR", Decimal("200.00"), Decimal("8000.00")),
            ],
        )

    def test_room_folio_lists_all_guests_and_movements_without_inner_pagination(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        for index in range(4):
            self.create_saved_guest(reservation, first_name=f"Guest{index}")
        for index in range(14):
            self.create_payment(reservation, "10.00")
        url = reverse("room_folio", args=[reservation.pk])
        response = self.client.get(url)
        for index in range(4):
            self.assertContains(response, f"Guest{index}")
        self.assertEqual(len(response.context["guest_page"]), 4)
        self.assertEqual(len(response.context["movement_page"]), 14)
        self.assertEqual(response.context["payment_total"], Decimal("140.00"))
        self.assertEqual(response.context["guest_page"].paginator.num_pages, 1)
        self.assertEqual(response.context["movement_page"].paginator.num_pages, 1)
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_cash_dashboard_is_an_authenticated_preview(self):
        response = self.client.get(reverse("cash_dashboard"))
        self.assertContains(response, f'href="{reverse("cash_dashboard")}" aria-current="page"', count=2)
        self.assertContains(response, "Seçilen tarihte kayıtlı oda ödemesi yok.")
        self.assertContains(response, "Toplam Tahsilat")
        self.assertContains(response, f'value="{(self.today - timedelta(days=1)).isoformat()}"')
        self.client.logout()
        response = self.client.get(reverse("cash_dashboard"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('cash_dashboard')}")

    def test_cash_foreign_currency_rows_include_clickable_gbp_and_folio_target(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        RoomPayment.objects.create(
            reservation=reservation,
            business_date=current_business_day().date,
            created_by=self.user,
            method=RoomPayment.Method.CASH,
            currency="GBP",
            amount="75.00",
            exchange_rate="50.00",
            total_currency="75.00",
            total_try="3750.00",
        )
        response = self.client.get(reverse("cash_dashboard"))
        self.assertContains(response, 'data-cash-currency-row data-currency="GBP"')
        self.assertContains(response, 'aria-pressed="false"')
        self.assertContains(response, 'data-cash-movement data-method="cash" data-currency="GBP"')
        self.assertContains(
            response,
            f'data-folio-url="{reverse("folio_preview", args=[reservation.pk])}?modal=1"',
        )

    def test_night_audit_still_blocks_missing_prices_with_missing_guest_records(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=current_business_day().date,
            guest_count=2,
            price=0,
        )
        self.create_saved_guest(reservation)
        url = reverse("night_audit")
        response = self.client.get(url)
        self.assertContains(response, "MÜŞTERİ · 1")
        self.assertContains(
            response,
            f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers',
        )
        self.assertContains(response, "fiyat verilmiştir.")
        self.assertContains(response, reverse("room_folio", args=[reservation.pk]))
        self.assertContains(response, "disabled")
        response = self.client.post(url, {"action": "start"})
        self.assertRedirects(response, url)
        self.assertFalse(NightAudit.objects.exists())

    def test_folio_detail_price_update_resolves_missing_price_for_audit(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            guest_count=1,
            price=0,
        )
        self.create_saved_guest(reservation)
        url = reverse("night_audit")
        page = self.client.get(url)
        self.assertEqual(len(page.context["unpriced_rows"]), 1)
        response = self.client.post(reverse("room_folio", args=[reservation.pk]), {
            "action": "set_manual_price",
            "price": "120.50",
            "currency": "TRY",
            "exchange_rate_type": Reservation.ExchangeRateType.ARRIVAL,
        })
        self.assertRedirects(response, reverse("room_folio", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.price, Decimal("120.50"))
        self.assertFalse(self.client.get(url).context["unpriced_rows"])
        response = self.client.post(url, {"action": "start"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "120.50")
        self.assertContains(response, "Gün Sonunu Tamamla")

    def test_complimentary_price_can_be_approved_individually_or_in_bulk(self):
        reservations = [
            self.create_reservation(
                reservation_id=f"COMP-{index}",
                room=Room.objects.get(number="100A" if index == 1 else "100B"),
                check_in=self.today - timedelta(days=1),
                check_out=self.today + timedelta(days=2),
                status=Reservation.Status.CHECKED_IN,
                price=Decimal("0.00"),
            )
            for index in (1, 2)
        ]
        for reservation in reservations:
            self.create_saved_guest(reservation)
        url = reverse("night_audit")

        approved_one = self.client.post(url, {
            "action": "approve_complimentary",
            "reservation": reservations[0].pk,
        })
        self.assertRedirects(approved_one, url)
        reservations[0].refresh_from_db()
        reservations[1].refresh_from_db()
        self.assertTrue(reservations[0].free_apply)
        self.assertFalse(reservations[1].free_apply)
        self.assertEqual(
            [reservation.pk for reservation, problem in audit_snapshot(current_business_day())["problems"]
             if problem == "Gecelik oda fiyatı girilmemiş."],
            [reservations[1].pk],
        )

        approved_all = self.client.post(url, {"action": "approve_all_complimentary"})
        self.assertRedirects(approved_all, url)
        for reservation in reservations:
            reservation.refresh_from_db()
            self.assertTrue(reservation.free_apply)
        self.assertFalse(self.client.get(url).context["unpriced_rows"])
        self.assertEqual(audit_snapshot(current_business_day())["postings"], [])

    def test_night_audit_missing_arrival_warning_excludes_in_house_room_extensions(self):
        day = current_business_day().date
        in_house = self.create_reservation(
            check_in=day - timedelta(days=1),
            check_out=day + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
        )
        in_house_plan = in_house.room_plans.get()
        in_house_plan.status = Reservation.Status.CHECKED_IN
        in_house_plan.check_in = day - timedelta(days=1)
        in_house_plan.check_out = day + timedelta(days=3)
        in_house_plan.save(update_fields=["status", "check_in", "check_out"])

        new_arrival = self.create_reservation(
            reservation_id="NEW-ARRIVAL-AUDIT",
            room=Room.objects.exclude(pk=in_house.room_id).first(),
            check_in=day,
            check_out=day + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
        )
        arrival_plan = new_arrival.room_plans.get()
        arrival_plan.status = Reservation.Status.RESERVED
        arrival_plan.check_in = day
        arrival_plan.check_out = day + timedelta(days=2)
        arrival_plan.save(update_fields=["status", "check_in", "check_out"])

        missing_ids = [
            reservation.pk
            for reservation, _reason in audit_snapshot(current_business_day())["missing"]
        ]
        self.assertNotIn(in_house.pk, missing_ids)
        self.assertIn(new_arrival.pk, missing_ids)

    def test_night_audit_flags_partial_guest_registration_on_new_checkin_only(self):
        day = current_business_day().date
        reservation = self.create_reservation(
            reservation_id="PARTIAL-ARRIVAL-GUESTS",
            check_in=day,
            check_out=day + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=day,
            guest_count=2,
            price=Decimal("100.00"),
        )
        room_plan = reservation.room_plans.get()
        room_plan.status = Reservation.Status.CHECKED_IN
        room_plan.checked_in_on = day
        room_plan.planned_guest_count = 2
        room_plan.save(update_fields=["status", "checked_in_on", "planned_guest_count"])
        self.create_saved_guest(reservation, room_plan=room_plan)

        missing = audit_snapshot(current_business_day())["missing"]
        self.assertTrue(any(
            row.pk == reservation.pk and str(reason) == "Müşteri kaydı eksik"
            for row, reason in missing
        ))

        # The same incomplete record count must not turn an existing in-house
        # stay extension into a no-show / missing-arrival warning.
        room_plan.checked_in_on = day - timedelta(days=1)
        room_plan.check_out = day + timedelta(days=3)
        room_plan.save(update_fields=["checked_in_on", "check_out"])
        missing = audit_snapshot(current_business_day())["missing"]
        self.assertFalse(any(
            row.pk == reservation.pk and str(reason) == "Müşteri kaydı eksik"
            for row, reason in missing
        ))

    def test_night_audit_rechecks_later_added_blank_guest_slot(self):
        day = current_business_day().date
        reservation = self.create_reservation(
            reservation_id="LATER-ADDED-GUEST-SLOT",
            check_in=day - timedelta(days=2),
            check_out=day + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=day - timedelta(days=2),
            guest_count=2,
            price=Decimal("100.00"),
        )
        room_plan = reservation.room_plans.get()
        room_plan.status = Reservation.Status.CHECKED_IN
        room_plan.checked_in_on = day - timedelta(days=2)
        room_plan.planned_guest_count = 2
        room_plan.save(update_fields=["status", "checked_in_on", "planned_guest_count"])
        self.create_saved_guest(reservation, room_plan=room_plan)
        from .models import ReservationGuestDraft
        ReservationGuestDraft.objects.create(room_plan=room_plan, slot_number=2)

        missing = audit_snapshot(current_business_day())["missing"]
        self.assertTrue(any(
            row.pk == reservation.pk and str(reason) == "Müşteri kaydı eksik"
            for row, reason in missing
        ))

        draft = room_plan.guest_drafts.get(slot_number=2)
        draft.first_name = "TEST"
        draft.last_name = "GUEST"
        draft.save(update_fields=["first_name", "last_name"])
        self.create_saved_guest(reservation, room_plan=room_plan, document_number="TEST-DOCUMENT-2")
        missing = audit_snapshot(current_business_day())["missing"]
        self.assertFalse(any(
            row.pk == reservation.pk and str(reason) == "Müşteri kaydı eksik"
            for row, reason in missing
        ))

    def test_night_audit_requires_removing_unrecorded_guest_slot_before_completion(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=current_business_day().date,
            guest_count=2,
            price=Decimal("100.00"),
        )
        self.create_payment(reservation, "300.00")
        guest = self.create_saved_guest(reservation)
        url = reverse("night_audit")
        audit_page = self.client.get(url)
        self.assertContains(audit_page, "MÜŞTERİ · 1")
        blocked = self.client.post(url, {"action": "start"})
        self.assertRedirects(blocked, url)
        self.assertEqual(
            audit_snapshot(current_business_day())["missing"][0][0].pk,
            reservation.pk,
        )
        removed = self.client.post(reverse(
            "reservation_guest_slot_remove", args=[reservation.pk, 2],
        ))
        self.assertRedirects(
            removed,
            f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers',
        )
        reservation.refresh_from_db()
        self.assertEqual(reservation.guest_count, 1)
        self.assertTrue(reservation.guests.filter(pk=guest.pk).exists())
        audit_page = self.client.get(url)
        self.assertNotContains(audit_page, "MÜŞTERİ · 1")
        self.assertEqual(audit_page.context["snapshot"]["missing"], [])
        review = self.client.post(url, {"action": "start"})
        self.assertEqual(review.status_code, 200)
        response = self.client.post(url, {
            "action": "complete", "signature": review.context["signature"],
            f"price_{reservation.pk}_0": "100.00",
        })
        self.assertRedirects(response, url)
        self.assertEqual(NightAuditPosting.objects.get(reservation=reservation).total_try, Decimal("100.00"))
        self.assertEqual(reservation_balance(reservation), Decimal("-200.00"))
        reservation.refresh_from_db()
        self.assertEqual(reservation.guest_count, 1)
        self.client.post(reverse("check_out", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)

    def test_multi_room_night_audit_charges_and_marks_every_assigned_room(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            room_count=2,
            guest_count=1,
            price=Decimal("100.00"),
        )
        self.create_saved_guest(reservation)
        second_room = Room.objects.get(number="100B")
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        Room.objects.filter(pk__in=[self.room.pk, second_room.pk]).update(
            housekeeping_status=Room.HousekeepingStatus.CLEAN,
        )

        url = reverse("night_audit")
        review = self.client.post(url, {"action": "start"})
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context["review_rows"][0]["total"], Decimal("200.00"))
        completed = self.client.post(url, {
            "action": "complete",
            "signature": review.context["signature"],
            f"price_{reservation.pk}_0": "100.00",
        })

        self.assertRedirects(completed, url)
        postings = list(NightAuditPosting.objects.filter(reservation=reservation).order_by("room_number"))
        self.assertEqual(
            [(posting.room_number, posting.amount, posting.total_try) for posting in postings],
            [("100A", Decimal("100.00"), Decimal("100.00")),
             ("100B", Decimal("100.00"), Decimal("100.00"))],
        )
        self.assertEqual(
            [(posting.room_plan.room_id, posting.room_count) for posting in postings],
            [(self.room.pk, 1), (second_room.pk, 1)],
        )
        self.assertEqual(reservation_balance(reservation), Decimal("200.00"))
        self.room.refresh_from_db()
        second_room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)
        self.assertEqual(second_room.housekeeping_status, Room.HousekeepingStatus.DIRTY)

    def test_night_audit_posts_each_room_type_price_to_its_room_plan(self):
        reservation = self.create_reservation(
            check_in=self.business_date, check_out=self.business_date + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=1,
        )
        self.create_saved_guest(reservation)
        second_room = Room.objects.get(number="100B")
        second_room.room_type = "QUAD"
        second_room.save(update_fields=["room_type"])
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        first_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=self.room.room_type, room_count=1,
            guest_count=1, price=Decimal("100.00"), currency="TRY",
        )
        second_type = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=2, room_type="QUAD", room_count=1,
            guest_count=0, price=Decimal("250.00"), currency="TRY",
        )
        url = reverse("night_audit")
        review = self.client.post(url, {"action": "start"})
        response = self.client.post(url, {
            "action": "complete", "signature": review.context["signature"],
            f"price_{reservation.pk}_{first_type.pk}": "100.00",
            f"price_{reservation.pk}_{second_type.pk}": "250.00",
        })

        self.assertRedirects(response, url)
        first, second = reservation.room_plans.order_by("position")
        self.assertEqual(room_plan_balance(first), Decimal("100.00"))
        self.assertEqual(room_plan_balance(second), Decimal("250.00"))
        self.assertEqual(unassigned_reservation_balance(reservation), Decimal("0"))

    def test_night_audit_rejects_amount_too_small_to_allocate_to_each_room(self):
        reservation = self.create_reservation(
            check_in=self.business_date, check_out=self.business_date + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=1,
            price=Decimal("0.01"), currency="USD",
            exchange_rate=Decimal("0.505"), exchange_rate_type=Reservation.ExchangeRateType.FIXED,
        )
        self.create_saved_guest(reservation)
        ReservationAdditionalRoom.objects.create(
            reservation=reservation, room=Room.objects.get(number="100B"),
        )
        url = reverse("night_audit")
        review = self.client.post(url, {"action": "start"})
        response = self.client.post(url, {
            "action": "complete", "signature": review.context["signature"],
            f"price_{reservation.pk}_0": "0.01",
        }, follow=True)

        self.assertContains(response, "Her oda için hesaplanan TL tutarı en az 0,01 TL olmalıdır.")
        self.assertFalse(NightAudit.objects.exists())

    def test_night_audit_does_not_guess_between_same_type_plans(self):
        reservation = self.create_reservation(
            check_in=self.business_date, check_out=self.business_date + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=1,
        )
        self.create_saved_guest(reservation)
        ReservationAdditionalRoom.objects.create(
            reservation=reservation, room=Room.objects.get(number="100B"),
        )
        plans = [
            ReservationRoomTypePlan.objects.create(
                reservation=reservation, position=position, room_type=self.room.room_type,
                room_count=1, guest_count=1 if position == 1 else 0,
                price=Decimal(price), currency="TRY",
            )
            for position, price in ((1, "100.00"), (2, "250.00"))
        ]
        url = reverse("night_audit")
        review = self.client.post(url, {"action": "start"})
        self.assertContains(review, "kesin eşleştirilemedi")
        response = self.client.post(url, {
            "action": "complete", "signature": review.context["signature"],
            f"price_{reservation.pk}_{plans[0].pk}": "100.00",
            f"price_{reservation.pk}_{plans[1].pk}": "250.00",
        })

        self.assertRedirects(response, url)
        self.assertEqual(unassigned_reservation_balance(reservation), Decimal("350.00"))
        self.assertEqual(
            list(reservation.audit_postings.values_list("room_plan_id", flat=True)),
            [None, None],
        )

    def test_explicit_room_type_mapping_posts_same_type_prices_to_selected_rooms(self):
        reservation = self.create_reservation(
            check_in=self.business_date, check_out=self.business_date + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN, room_count=2, guest_count=1,
        )
        self.create_saved_guest(reservation)
        ReservationAdditionalRoom.objects.create(
            reservation=reservation, room=Room.objects.get(number="100B"),
        )
        plans = [
            ReservationRoomTypePlan.objects.create(
                reservation=reservation, position=position, room_type=self.room.room_type,
                room_count=1, guest_count=1 if position == 1 else 0,
                price=Decimal(price), currency="TRY",
            )
            for position, price in ((1, "100.00"), (2, "250.00"))
        ]
        first, second = reservation.room_plans.order_by("position")
        page = self.client.get(reverse("reservation_edit", args=[reservation.pk]))
        mapping_url = reverse("reservation_room_type_mapping", args=[reservation.pk])
        payload = {
            "signature": page.context["room_mapping_signature"],
            "room_plan_id": [str(first.pk), str(second.pk)],
            "type_plan_id": [str(plans[1].pk), str(plans[0].pk)],
        }
        self.assertEqual(self.client.post(mapping_url, payload).status_code, 302)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.room_type_plan_id, second.room_type_plan_id), (plans[1].pk, plans[0].pk))

        url = reverse("night_audit")
        review = self.client.post(url, {"action": "start"})
        response = self.client.post(url, {
            "action": "complete", "signature": review.context["signature"],
            f"price_{reservation.pk}_{plans[0].pk}": "100.00",
            f"price_{reservation.pk}_{plans[1].pk}": "250.00",
        })
        self.assertRedirects(response, url)
        self.assertEqual(room_plan_balance(first), Decimal("250.00"))
        self.assertEqual(room_plan_balance(second), Decimal("100.00"))
        self.assertEqual(unassigned_reservation_balance(reservation), Decimal("0"))

    def test_room_type_mapping_rejects_stale_or_invalid_plan_choices(self):
        reservation = self.create_reservation(room_count=2, guest_count=1)
        plans = [
            ReservationRoomTypePlan.objects.create(
                reservation=reservation, position=position, room_type=self.room.room_type,
                room_count=1, guest_count=1 if position == 1 else 0,
                price=Decimal(price), currency="TRY",
            )
            for position, price in ((1, "100.00"), (2, "250.00"))
        ]
        room_plans = list(reservation.room_plans.order_by("position"))
        page = self.client.get(reverse("reservation_edit", args=[reservation.pk]))
        payload = {
            "signature": page.context["room_mapping_signature"],
            "room_plan_id": [str(plan.pk) for plan in room_plans],
            "type_plan_id": [str(plans[0].pk), str(plans[0].pk)],
        }
        url = reverse("reservation_room_type_mapping", args=[reservation.pk])
        self.client.post(url, payload)
        self.assertFalse(reservation.room_plans.exclude(room_type_plan=None).exists())
        plans[0].price = Decimal("101.00")
        plans[0].save(update_fields=["price"])
        payload["type_plan_id"] = [str(plan.pk) for plan in plans]
        self.client.post(url, payload)
        self.assertFalse(reservation.room_plans.exclude(room_type_plan=None).exists())

    def test_night_audit_includes_checked_out_reservation_without_guests(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=1),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
        )
        self.client.post(reverse("check_out", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        url = reverse("night_audit")
        review = self.client.post(url, {"action": "start"})
        response = self.client.post(url, {
            "action": "complete", "signature": review.context["signature"],
            f"price_{reservation.pk}_0": "100.00",
        })
        self.assertRedirects(response, url)
        self.assertEqual(NightAuditPosting.objects.get(reservation=reservation).total_try, Decimal("100.00"))

    def test_existing_stay_requires_opening_balance_before_audit(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
            needs_opening_balance=True,
        )
        self.create_saved_guest(reservation)
        url = reverse("night_audit")
        response = self.client.get(url)
        self.assertContains(response, "Başlangıç bakiyesi girilmemiş.")
        response = self.client.post(url, {
            "action": "set_opening_balance",
            "reservation": reservation.pk,
            f"balance-{reservation.pk}-balance": "-3000.00",
        })
        self.assertRedirects(response, url)
        reservation.refresh_from_db()
        self.assertEqual(reservation.opening_balance, Decimal("-3000.00"))
        self.assertFalse(reservation.needs_opening_balance)
        self.assertEqual(self.client.get(url).context["snapshot"]["problems"], [])

    def test_due_checkout_blocks_audit_until_extended_or_checked_out(self):
        closing_day = self.today - timedelta(days=1)
        reservation = self.create_reservation(
            check_in=closing_day - timedelta(days=2),
            check_out=closing_day,
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
        )
        self.create_saved_guest(reservation)
        url = reverse("night_audit")
        response = self.client.get(url)
        self.assertContains(response, "Çıkış tarihi gelen odalar")
        response = self.client.post(url, {"action": "start"})
        self.assertRedirects(response, url)
        self.assertFalse(NightAudit.objects.exists())

        form = AuditReservationForm(
            {f"stay-{reservation.pk}-check_out": self.today.isoformat()},
            reservation=reservation,
            prefix=f"stay-{reservation.pk}",
        )
        self.assertTrue(form.is_valid(), form.errors)
        response = self.client.post(url, {
            "action": "extend_stay",
            "reservation": reservation.pk,
            f"stay-{reservation.pk}-check_out": self.today.isoformat(),
        }, follow=True)
        self.assertContains(response, "Çıkış tarihi uzatıldı.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.check_out, self.today)
        self.assertEqual(self.client.get(url).context["snapshot"]["departures"], [])

    def test_reservation_1043_night_audit_extension_copies_room_type_nightly_rate(self):
        old_checkout = self.business_date
        reservation = self.create_reservation(
            reservation_id="1043",
            check_in=old_checkout - timedelta(days=2),
            check_out=old_checkout,
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("0.00"),
        )
        type_plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation,
            position=1,
            room_type=reservation.room_type,
            room_count=1,
            guest_count=1,
            price=Decimal("180.00"),
            currency="EUR",
            daily_rate_enabled=True,
        )
        ReservationNightlyRate.objects.create(
            reservation=reservation,
            room_type_plan=type_plan,
            service_date=old_checkout - timedelta(days=1),
            amount=Decimal("195.00"),
            currency="EUR",
        )
        # A reservation-level rate exists too; the room-type plan rate must win.
        ReservationNightlyRate.objects.create(
            reservation=reservation,
            service_date=old_checkout - timedelta(days=1),
            amount=Decimal("90.00"),
            currency="TRY",
        )

        new_checkout = old_checkout + timedelta(days=2)
        url = reverse("night_audit")
        response = self.client.post(url, {
            "action": "extend_stay",
            "reservation": reservation.pk,
            f"stay-{reservation.pk}-check_out": new_checkout.isoformat(),
        }, follow=True)

        self.assertContains(response, "Çıkış tarihi uzatıldı.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.check_out, new_checkout)
        extension_rates = list(
            ReservationNightlyRate.objects.filter(
                reservation=reservation,
                room_type_plan=type_plan,
                service_date__gte=old_checkout,
                service_date__lt=new_checkout,
            ).order_by("service_date")
        )
        self.assertEqual(len(extension_rates), 2)
        self.assertEqual(
            [(rate.amount, rate.currency, rate.is_free) for rate in extension_rates],
            [
                (Decimal("195.00"), "EUR", False),
                (Decimal("195.00"), "EUR", False),
            ],
        )
        self.assertFalse(
            ReservationNightlyRate.objects.filter(
                reservation=reservation,
                room_type_plan__isnull=True,
                service_date__gte=old_checkout,
            ).exists()
        )

    def test_folio_save_get_fallback_returns_to_rooms_instead_of_405(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        response = self.client.get(reverse("save_folio", args=[reservation.pk]))
        self.assertRedirects(response, reverse("rooms"), fetch_redirect_response=False)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)

    def test_folio_save_checkout_extension_updates_plan_and_nightly_rates(self):
        day = self.business_date
        old_checkout = day + timedelta(days=1)
        reservation = self.create_reservation(
            reservation_id="1043",
            check_in=day - timedelta(days=2),
            check_out=old_checkout,
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("0.00"),
            currency="TRY",
        )
        type_plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=reservation.room_type,
            room_count=1, guest_count=1, price=Decimal("5000.00"),
            currency="TRY", daily_rate_enabled=True,
        )
        room_plan = reservation.room_plans.get()
        room_plan.room_type_plan = type_plan
        room_plan.save(update_fields=["room_type_plan"])
        ReservationNightlyRate.objects.create(
            reservation=reservation, room_type_plan=type_plan,
            service_date=old_checkout - timedelta(days=1),
            amount=Decimal("5000.00"), currency="TRY",
        )
        new_checkout = old_checkout + timedelta(days=2)
        response = self.client.post(reverse("save_folio", args=[reservation.pk]), {
            "check_out": new_checkout.isoformat(),
            "room": str(reservation.room_id),
            "reservation_description": reservation.reservation_description,
        }, follow=True)
        self.assertContains(response, "Folyo değişiklikleri kaydedildi.")
        reservation.refresh_from_db()
        room_plan.refresh_from_db()
        self.assertEqual(reservation.check_out, new_checkout)
        self.assertEqual(room_plan.check_out, new_checkout)
        rates = list(
            ReservationNightlyRate.objects.filter(
                reservation=reservation, room_type_plan=type_plan,
                service_date__gte=old_checkout, service_date__lt=new_checkout,
            ).order_by("service_date")
        )
        self.assertEqual(
            [(rate.amount, rate.currency, rate.is_free) for rate in rates],
            [
                (Decimal("5000.00"), "TRY", False),
                (Decimal("5000.00"), "TRY", False),
            ],
        )
        daily_page = self.client.get(reverse("reservation_edit", args=[reservation.pk]))
        self.assertContains(daily_page, new_checkout.strftime("%d.%m.%Y"))

    def test_folio_save_checkout_shortening_trims_only_future_nightly_rates(self):
        day = self.business_date
        old_checkout = day + timedelta(days=5)
        reservation = self.create_reservation(
            reservation_id="1043",
            check_in=day - timedelta(days=2),
            check_out=old_checkout,
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("0.00"),
            currency="TRY",
        )
        type_plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=reservation.room_type,
            room_count=1, guest_count=1, price=Decimal("5000.00"),
            currency="TRY", daily_rate_enabled=True,
        )
        room_plan = reservation.room_plans.get()
        room_plan.room_type_plan = type_plan
        room_plan.save(update_fields=["room_type_plan"])
        preserved_dates = [day - timedelta(days=1), day, day + timedelta(days=1)]
        removed_dates = [day + timedelta(days=2), day + timedelta(days=3), day + timedelta(days=4)]
        for index, service_date in enumerate(preserved_dates + removed_dates):
            ReservationNightlyRate.objects.create(
                reservation=reservation, room_type_plan=type_plan,
                service_date=service_date,
                amount=Decimal("5000.00") + Decimal(index * 100),
                currency="TRY",
            )
        new_checkout = day + timedelta(days=2)
        response = self.client.post(reverse("save_folio", args=[reservation.pk]), {
            "check_out": new_checkout.isoformat(),
            "room": str(reservation.room_id),
            "reservation_description": reservation.reservation_description,
        }, follow=True)
        self.assertContains(response, "Folyo değişiklikleri kaydedildi.")
        reservation.refresh_from_db()
        room_plan.refresh_from_db()
        self.assertEqual(reservation.check_out, new_checkout)
        self.assertEqual(room_plan.check_out, new_checkout)
        remaining_rates = list(
            ReservationNightlyRate.objects.filter(
                reservation=reservation, room_type_plan=type_plan,
            ).order_by("service_date")
        )
        self.assertEqual(
            [(rate.service_date, rate.amount) for rate in remaining_rates],
            [
                (service_date, Decimal("5000.00") + Decimal(index * 100))
                for index, service_date in enumerate(preserved_dates)
            ],
        )
        self.assertFalse(
            ReservationNightlyRate.objects.filter(
                reservation=reservation, service_date__gte=new_checkout,
            ).exists()
        )

    def test_due_stay_can_be_extended_from_folio_using_business_day(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day - timedelta(days=2), check_out=day,
            status=Reservation.Status.CHECKED_IN, price=Decimal("100.00"),
        )
        folio_url = reverse("room_folio", args=[reservation.pk])
        extend_url = reverse("extend_folio_stay", args=[reservation.pk])
        page = self.client.get(folio_url)
        self.assertContains(page, f'action="{extend_url}"')
        self.assertContains(page, f'min="{(day + timedelta(days=1)).isoformat()}"')
        self.assertContains(self.client.get(reverse("rooms")), "occupied dirty departing")

        response = self.client.post(
            extend_url, {"check_out": (day + timedelta(days=2)).isoformat()}, follow=True,
        )
        self.assertContains(response, "Çıkış tarihi uzatıldı.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.check_out, day + timedelta(days=2))
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertNotContains(self.client.get(reverse("rooms")), "occupied dirty departing")
        audit = self.client.get(reverse("night_audit"))
        self.assertEqual(audit.context["snapshot"]["departures"], [])
        self.assertEqual(audit.context["snapshot"]["postings"][0]["amount"], Decimal("100.00"))

    def test_folio_extension_rejects_conflict_invalid_date_and_stale_status(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day - timedelta(days=2), check_out=day,
            status=Reservation.Status.CHECKED_IN,
        )
        self.create_reservation(
            reservation_id="next", check_in=day + timedelta(days=1),
            check_out=day + timedelta(days=3),
        )
        url = reverse("extend_folio_stay", args=[reservation.pk])
        for value, error in (
            (day.isoformat(), "Yeni çıkış tarihi"),
            ("invalid", "Geçerli bir tarih"),
            ((day + timedelta(days=2)).isoformat(), "başka bir aktif rezervasyon var"),
        ):
            with self.subTest(value=value):
                response = self.client.post(url, {"check_out": value}, follow=True)
                self.assertContains(response, error)
                reservation.refresh_from_db()
                self.assertEqual(reservation.check_out, day)
        reservation.status = Reservation.Status.CHECKED_OUT
        reservation.save(update_fields=["status"])
        response = self.client.post(url, {"check_out": (day + timedelta(days=1)).isoformat()}, follow=True)
        self.assertContains(response, "Yalnızca çıkış tarihi gelmiş konaklamalar uzatılabilir.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.check_out, day)
        self.assertNotContains(self.client.get(reverse("room_folio", args=[reservation.pk])), 'id="extend-stay-form"')
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_folio_extension_rejects_future_stays_and_overdue_dates(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day - timedelta(days=3), check_out=day + timedelta(days=1),
            status=Reservation.Status.CHECKED_IN,
        )
        url = reverse("extend_folio_stay", args=[reservation.pk])
        response = self.client.post(url, {"check_out": (day + timedelta(days=2)).isoformat()}, follow=True)
        self.assertContains(response, "Yalnızca çıkış tarihi gelmiş konaklamalar uzatılabilir.")
        reservation.check_out = day - timedelta(days=1)
        reservation.save(update_fields=["check_out"])
        response = self.client.post(url, {"check_out": day.isoformat()}, follow=True)
        self.assertContains(response, "Yeni çıkış tarihi")
        reservation.refresh_from_db()
        self.assertEqual(reservation.check_out, day - timedelta(days=1))

    def test_blank_guest_draft_does_not_block_night_audit_start(self):
        reservation = self.create_reservation(
            check_in=self.business_date - timedelta(days=1),
            check_out=self.business_date + timedelta(days=1),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
            guest_count=1,
        )
        self.create_saved_guest(reservation)
        room_plan = reservation.room_plans.get()
        ReservationGuestDraft.objects.create(room_plan=room_plan, slot_number=2)

        response = self.client.post(reverse("night_audit"), {"action": "start"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stage"], "review")
        self.assertFalse(response.context["snapshot"]["missing"])

    def test_fully_checked_in_room_plan_remains_in_full_arrival_register(self):
        reservation = self.create_reservation(
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
            status=Reservation.Status.RESERVED,
            price=Decimal("100.00"),
        )
        room_plan = reservation.room_plans.get()
        room_plan.status = Reservation.Status.CHECKED_IN
        room_plan.checked_in_on = self.business_date
        room_plan.save(update_fields=["status", "checked_in_on"])

        dashboard = self.client.get(reverse("rooms"))
        arrivals = self.client.get(reverse("reservation_search_popup"), {"tab": "arrivals"})

        self.assertEqual(dashboard.context["room_counts"]["arrivals"], 0)
        self.assertContains(arrivals, reservation.reservation_id)

    def test_checked_in_parent_still_shows_waiting_room_plan_in_arrivals(self):
        reservation = self.create_reservation(
            reservation_id="mixed-room-status",
            room_count=2,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
        )
        first_plan = reservation.room_plans.get()
        first_plan.status = Reservation.Status.CHECKED_IN
        first_plan.checked_in_on = self.business_date
        first_plan.save(update_fields=["status", "checked_in_on"])
        second_room = Room.objects.create(number="T-MIXED", room_type="STD")
        ReservationRoomPlan.objects.create(
            reservation=reservation, room=second_room, position=2,
            status=Reservation.Status.RESERVED,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
        )

        response = self.client.get(reverse("reservation_search_popup"), {"tab": "arrivals"})

        self.assertIn(reservation, response.context["reservations"])

    def test_night_audit_posts_fixed_price_once_and_updates_balance(self):
        Room.objects.update(housekeeping_status=Room.HousekeepingStatus.CLEAN)
        Room.objects.exclude(pk=self.room.pk).update(housekeeping_status=Room.HousekeepingStatus.DND)
        clean_empty = Room.objects.get(number="100B")
        clean_empty.housekeeping_status = Room.HousekeepingStatus.CLEAN
        clean_empty.save(update_fields=["housekeeping_status"])
        dirty_empty = Room.objects.get(number="100C")
        dirty_empty.housekeeping_status = Room.HousekeepingStatus.DIRTY
        dirty_empty.save(update_fields=["housekeeping_status"])
        dnd_empty = Room.objects.get(number="100D")
        free_clean = Room.objects.get(number="101")
        free_clean.housekeeping_status = Room.HousekeepingStatus.CLEAN
        free_clean.save(update_fields=["housekeeping_status"])
        future = self.create_reservation(
            reservation_id="future",
            room=clean_empty,
            check_in=self.today + timedelta(days=1),
            check_out=self.today + timedelta(days=2),
        )
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("1000.00"),
        )
        self.create_saved_guest(reservation)
        self.create_payment(reservation, "3000.00")
        url = reverse("night_audit")
        response = self.client.post(url, {"action": "start"})
        self.assertEqual(response.status_code, 200)
        response = self.client.post(url, {
            "action": "complete",
            "signature": response.context["signature"],
            f"price_{reservation.pk}_0": "1000.00",
        })
        self.assertRedirects(response, url)
        audit = NightAudit.objects.get()
        posting = NightAuditPosting.objects.get()
        self.assertEqual(audit.date, self.today - timedelta(days=1))
        self.assertEqual(posting.total_try, Decimal("1000.00"))
        reservation.refresh_from_db()
        self.assertEqual(reservation_balance(reservation), Decimal("-2000.00"))
        self.assertEqual(BusinessDay.objects.get(pk=1).date, self.today)
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)
        self.assertIsNotNone(self.room.housekeeping_updated_at)
        for room, expected in (
            (clean_empty, Room.HousekeepingStatus.CLEAN),
            (dirty_empty, Room.HousekeepingStatus.DIRTY),
            (dnd_empty, Room.HousekeepingStatus.DND),
            (free_clean, Room.HousekeepingStatus.CLEAN),
        ):
            room.refresh_from_db()
            self.assertEqual(room.housekeeping_status, expected)
            self.assertIsNone(room.housekeeping_updated_at)
        rooms = self.client.get(reverse("rooms"))
        self.assertContains(rooms, f"İş Günü: {self.today:%d.%m.%Y}")
        self.assertContains(rooms, 'class="room-card occupied dirty"')
        self.assertContains(rooms, f'class="room-card reserved"\n       href="{reverse("room_folio", args=[future.pk])}"')
        self.assertContains(rooms, f'class="room-card free"\n       href="{reverse("reservation_create")}?room={free_clean.pk}"')
        housekeeping = self.client.get(reverse("housekeeping"))
        self.assertEqual(
            housekeeping.context["status_counts"][Room.HousekeepingStatus.DIRTY],
            2,
        )
        self.assertContains(housekeeping, '<tr class="housekeeping-dirty">', count=2)
        cash = self.client.get(reverse("cash_dashboard"))
        self.assertContains(cash, f'value="{self.today.isoformat()}"')
        self.assertContains(cash, f"Aktif otel iş günü: {self.today:%d.%m.%Y}")
        self.assertContains(cash, "Gün Sonu Oda Ücretleri")

    def test_long_stay_balance_moves_from_advance_payment_to_zero_each_night(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("1000.00"),
        )
        self.create_saved_guest(reservation)
        self.create_payment(reservation, "3000.00")
        url = reverse("night_audit")
        audit_time = timezone.now()

        for offset, expected_balance in enumerate(
            (Decimal("-2000.00"), Decimal("-1000.00"), Decimal("0.00"))
        ):
            with patch("django.utils.timezone.now", return_value=audit_time + timedelta(days=offset)):
                response = self.client.post(url, {"action": "start"})
                self.assertEqual(response.status_code, 200)
                response = self.client.post(url, {
                    "action": "complete",
                    "signature": response.context["signature"],
                    f"price_{reservation.pk}_0": "1000.00",
                })
                self.assertEqual(response.status_code, 302)
                reservation.refresh_from_db()
                self.assertEqual(reservation_balance(reservation), expected_balance)

        self.assertEqual(NightAudit.objects.count(), 3)
        self.assertEqual(NightAuditPosting.objects.count(), 3)

    def test_foreign_currency_reservation_uses_fixed_rate_and_legacy_rate_requires_approval(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("50.00"),
            currency="USD",
        )
        self.create_saved_guest(reservation)
        url = reverse("night_audit")
        response = self.client.post(url, {"action": "start"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(NightAudit.objects.exists())

        with patch("hotel.views.get_tcmb_rates", return_value={
            "rates": {"USD": Decimal("40.0000")},
            "published_date": self.today - timedelta(days=1),
        }):
            response = self.client.post(url, {"action": "lock_legacy_rates"})
        self.assertEqual(response.status_code, 302)
        reservation.refresh_from_db()
        self.assertEqual(reservation.exchange_rate, Decimal("40.0000"))
        self.assertEqual(reservation.exchange_rate_date, self.today - timedelta(days=1))
        response = self.client.post(url, {"action": "start"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2000,00 TL")
        response = self.client.post(url, {
            "action": "complete",
            "signature": response.context["signature"],
            f"price_{reservation.pk}_0": "50.00",
        })
        self.assertEqual(response.status_code, 302)
        posting = NightAuditPosting.objects.get()
        self.assertEqual(posting.exchange_rate, Decimal("40.0000"))
        self.assertEqual(posting.total_try, Decimal("2000.00"))

    def test_new_reservation_saves_tcmb_rate_and_date(self):
        payload = {
            "guest_first_name": "Mina",
            "guest_last_name": "Kaya",
            "room": self.room.pk,
            "room_type": self.room.room_type,
            "room_count": "1",
            "guest_count": "1",
            "children_count": "0",
            "board": "BB",
            "payment_type": "self_payment",
            "source": "individual",
            "credit_type": "standard",
            "check_in_time": "12:00",
            "check_out_time": "12:00",
            "booking_status": "guaranteed",
            "price": "120.00",
            "currency": "USD",
            "check_in": (self.today + timedelta(days=1)).isoformat(),
            "check_out": (self.today + timedelta(days=3)).isoformat(),
        }
        with patch(
            "hotel.views.get_tcmb_rate",
            return_value=(Decimal("40.123456"), self.today),
        ):
            response = self.client.post(reverse("reservation_create"), payload)
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("rooms"))
        self.assertEqual(reservation.exchange_rate, Decimal("40.123456"))
        self.assertEqual(reservation.exchange_rate_date, self.today)

    def test_paid_no_show_is_billable_but_unpaid_no_show_is_cancelled(self):
        paid = self.create_reservation(
            reservation_id="2001",
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=1),
            price=Decimal("50.00"),
        )
        unpaid = self.create_reservation(
            reservation_id="2002",
            room=Room.objects.get(number="100B"),
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=1),
            price=Decimal("50.00"),
        )
        self.create_payment(paid)
        url = reverse("night_audit")
        self.assertContains(self.client.get(url), "Ödemeli no-show yap")
        response = self.client.post(url, {
            "action": "cancel_no_show", "reservation": paid.pk,
        })
        self.assertRedirects(response, url)
        paid.refresh_from_db()
        self.assertEqual(paid.status, Reservation.Status.RESERVED)

        response = self.client.post(url, {
            "action": "mark_no_show", "reservation": paid.pk,
        })
        self.assertRedirects(response, url)
        paid.refresh_from_db()
        self.assertEqual(paid.status, Reservation.Status.CHECKED_IN)
        self.assertTrue(paid.no_show)

        self.client.post(url, {"action": "cancel_no_show", "reservation": unpaid.pk})
        unpaid.refresh_from_db()
        self.assertEqual(unpaid.status, Reservation.Status.CANCELLED)
        response = self.client.post(url, {"action": "start"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No-show")

    def test_cash_dashboard_filters_selected_date_and_reports_invalid_dates(self):
        active_day = current_business_day().date
        response = self.client.get(reverse("cash_dashboard"))
        self.assertContains(response, f'value="{active_day.isoformat()}"')
        self.assertContains(response, f'Aktif otel iş günü: {active_day:%d.%m.%Y}')
        response = self.client.get(reverse("cash_dashboard"), {"date": "2025-01-02"})
        self.assertContains(response, 'value="2025-01-02"')
        response = self.client.get(reverse("cash_dashboard"), {"date": "not-a-date"})
        self.assertContains(response, "Geçerli bir tarih seçin.")
        response = self.client.get(reverse("cash_dashboard"), {"date": ""})
        self.assertContains(response, "Tarih seçin.")

    def test_cash_totals_restart_after_successful_audit_and_preserve_history(self):
        reservation = self.create_reservation()
        closing_day = current_business_day().date
        cash_url = reverse("cash_dashboard")
        audit_url = reverse("night_audit")
        for method, amount in (
            (RoomPayment.Method.CASH, "100"),
            (RoomPayment.Method.CARD, "200"),
            (RoomPayment.Method.BANK, "300"),
        ):
            response = self.client.post(reverse("room_payment", args=[reservation.pk]), {
                "method": method, "amount": amount, "currency": "TRY", "discount_percent": "0",
            })
            self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))

        before = self.client.get(cash_url)
        self.assertEqual(before.context["total_try"], Decimal("600"))
        self.assertEqual(reservation_balance(reservation), Decimal("-600"))

        self.client.post(audit_url, {"action": "complete", "signature": "invalid"})
        self.assertEqual(current_business_day().date, closing_day)
        self.assertEqual(self.client.get(cash_url).context["total_try"], Decimal("600"))

        review = self.client.post(audit_url, {"action": "start"})
        response = self.client.post(audit_url, {
            "action": "complete", "signature": review.context["signature"],
        })
        self.assertRedirects(response, audit_url)
        current = self.client.get(cash_url)
        self.assertEqual(current.context["selected_date"], closing_day + timedelta(days=1))
        self.assertEqual(current.context["total_try"], Decimal("0"))
        self.assertFalse(current.context["payments"])
        for row in current.context["currency_rows"]:
            for key in ("cash", "card", "bank", "try"):
                self.assertEqual(row[key], Decimal("0"))
        self.assertEqual(reservation_balance(reservation), Decimal("-600"))

        historical = self.client.get(cash_url, {"date": closing_day.isoformat()})
        self.assertEqual(historical.context["total_try"], Decimal("600"))
        self.assertEqual(historical.context["method_totals"][RoomPayment.Method.CASH], Decimal("100"))
        self.assertEqual(historical.context["method_totals"][RoomPayment.Method.CARD], Decimal("200"))
        self.assertEqual(historical.context["method_totals"][RoomPayment.Method.BANK], Decimal("300"))
        self.assertContains(historical, "Aktif iş gününe dön")
        self.assertEqual(historical.context["payments"].count(), 3)

        self.client.post(reverse("room_payment", args=[reservation.pk]), {
            "method": RoomPayment.Method.CASH, "amount": "50", "currency": "TRY", "discount_percent": "0",
        })
        self.assertEqual(self.client.get(cash_url).context["total_try"], Decimal("50"))
        self.assertEqual(self.client.get(cash_url, {"date": closing_day.isoformat()}).context["total_try"], Decimal("600"))

    def test_payment_saves_currency_rate_discount_and_cash_ledger_totals(self):
        reservation = self.create_reservation()
        with patch("hotel.views.get_tcmb_rate", return_value=(Decimal("50.7677"), self.today)):
            response = self.client.post(
                reverse("room_payment", args=[reservation.pk]),
                {
                    "document_number": "PAY-1",
                    "method": RoomPayment.Method.CASH,
                    "amount": "100.00",
                    "currency": "USD",
                    "exchange_rate": "1",
                    "discount_percent": "10",
                    "description": "Kapora",
                },
            )
        payment = RoomPayment.objects.get()
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(payment.reservation, reservation)
        self.assertEqual(payment.business_date, self.today - timedelta(days=1))
        self.assertEqual(payment.created_by, self.user)
        self.assertEqual(payment.total_currency, Decimal("90.00"))
        self.assertEqual(payment.total_try, Decimal("4569.09"))
        self.assertEqual(payment.exchange_rate, Decimal("50.7677"))
        self.assertEqual(payment.exchange_rate_date, self.today)

        detail = self.client.get(reverse("reservation_detail", args=[reservation.pk]))
        self.assertContains(detail, "90,00 USD")
        self.assertContains(detail, "4569,09 TL")
        self.assertContains(detail, f'href="{reverse("room_payment", args=[reservation.pk])}">Ödeme al')
        cash = self.client.get(reverse("cash_dashboard"))
        self.assertContains(cash, "Kapora")
        self.assertContains(cash, "90,00")
        self.assertContains(cash, "4569,09 TL")
        self.assertContains(cash, "Nakit")
        self.assertContains(cash, "CAD")
        self.assertEqual(cash.context["total_try"], Decimal("4569.09"))

        historical = self.client.get(reverse("cash_dashboard"), {"date": "2025-01-02"})
        self.assertContains(historical, "Seçilen tarihte kayıtlı oda ödemesi yok.")
        self.assertEqual(historical.context["total_try"], Decimal("0"))

    def test_posting_shortcuts_choose_only_checked_in_stays(self):
        occupied = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        reserved = self.create_reservation(reservation_id="1001", room=Room.objects.get(number="100B"))
        detail = self.client.get(reverse("reservation_detail", args=[occupied.pk]))
        self.assertContains(detail, f'data-modal-title="Posting penceresi" href="{reverse("room_posting", args=[occupied.pk])}"')
        selector = self.client.get(reverse("room_posting_select"))
        self.assertContains(selector, reverse("room_posting", args=[occupied.pk]))
        self.assertNotContains(selector, reverse("room_posting", args=[reserved.pk]))
        rooms = self.client.get(reverse("rooms"))
        self.assertContains(rooms, 'data-posting-shortcut data-unavailable-title="Seçilen odada check-in yapılmış konaklama yok" disabled')
        self.assertContains(rooms, f'data-room-posting data-payment-modal data-modal-title="Posting penceresi" href="{reverse("room_posting", args=[occupied.pk])}"')
        self.assertNotContains(rooms, f'data-room-posting data-payment-modal data-modal-title="Posting penceresi" href="{reverse("room_posting", args=[reserved.pk])}"')
        self.client.logout()
        url = reverse("room_posting_select")
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_room_folio_manual_posting_can_be_cancelled(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=self.business_date,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
        )
        posting = ManualPosting.objects.create(
            reservation=reservation,
            room_plan=reservation.room_plans.get(),
            business_date=self.business_date,
            created_by=self.user,
            document_number="POST-CANCEL-1",
            account=ManualPosting.Account.BREAKFAST,
            currency="TRY",
            amount=Decimal("250.00"),
            exchange_rate=Decimal("1"),
            discount_percent=Decimal("0"),
            total_currency=Decimal("250.00"),
            total_try=Decimal("250.00"),
            description="Yanlış posting",
        )

        response = self.client.post(
            reverse("cancel_folio_movement", args=[reservation.pk]),
            {
                "movement_type": "manual",
                "movement_id": str(posting.pk),
                "reason": "wrong_amount",
                "room_plan": str(posting.room_plan_id),
            },
        )

        self.assertRedirects(
            response,
            f"{reverse('room_folio', args=[reservation.pk])}?room_plan={posting.room_plan_id}",
        )
        self.assertFalse(ManualPosting.objects.filter(pk=posting.pk).exists())
        self.assertContains(
            self.client.get(
                reverse("room_folio", args=[reservation.pk]),
                {"room_plan": posting.room_plan_id},
            ),
            "Henüz folyo hareketi yok.",
        )

    def test_manual_posting_to_room_account_shows_confirmation_warning(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)

        response = self.client.get(reverse("room_posting", args=[reservation.pk]))

        self.assertContains(response, 'data-room-account-code="001"')
        self.assertContains(
            response,
            'data-room-account-warning="Odalar hesabına manuel posting önerilmez. Devam etmek istediğinize emin misiniz?"',
        )

    def test_manual_posting_saves_discounted_charge_and_updates_folio_and_search(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, checked_in_on=self.business_date,
            check_in=self.business_date, check_out=self.business_date + timedelta(days=2),
        )
        url = reverse("room_posting", args=[reservation.pk]) + "?modal=1"
        page = self.client.get(url)
        self.assertEqual(page.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(page, 'data-gross-total')
        self.assertContains(page, "040 · Breakfast / Kahvaltı")
        self.assertContains(page, 'id="id_discount_percent"')
        response = self.client.post(url, {
            "account": "040", "document_number": "DOC-1", "amount": "5000",
            "currency": "TRY", "exchange_rate": "999", "discount_percent": "1",
            "description": "Kahvaltı",
        })
        self.assertRedirects(response, url + "&saved=1")
        posting = ManualPosting.objects.get()
        self.assertEqual(posting.business_date, self.business_date)
        self.assertEqual(posting.created_by, self.user)
        self.assertEqual(posting.exchange_rate, Decimal("1"))
        self.assertEqual(posting.total_currency, Decimal("4950.00"))
        self.assertEqual(posting.total_try, Decimal("4950.00"))
        cancel = self.client.post(reverse("cancel_room_check_in", args=[reservation.pk]), follow=True)
        self.assertContains(cancel, "Posting hareketi bulunan rezervasyonun check-in işlemi iptal edilemez.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.create_payment(reservation, "300.00")
        self.assertEqual(reservation_balance(reservation), Decimal("4650.00"))
        folio = self.client.get(reverse("room_folio", args=[reservation.pk]))
        for value in ("DOC-1", "Kahvaltı", "4950,00", f'manual-{posting.pk}'):
            self.assertContains(folio, value)
        search = self.client.get(reverse("reservation_search_popup"), {"tab": "staying"})
        self.assertEqual(search.context["reservations"][0].search_balance, Decimal("4650.00"))

    def test_manual_posting_foreign_exchange_rounding_and_opening_balance(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        url = reverse("room_posting", args=[reservation.pk])
        with patch("hotel.views.get_tcmb_rate", return_value=(Decimal("50.7677"), self.today)):
            response = self.client.post(url, {
                "account": "081", "amount": "100", "currency": "USD",
                "exchange_rate": "1", "discount_percent": "10",
            })
        self.assertRedirects(response, reverse("room_folio", args=[reservation.pk]))
        posting = reservation.manual_postings.get()
        self.assertEqual(posting.total_currency, Decimal("90.00"))
        self.assertEqual(posting.total_try, Decimal("4569.09"))
        self.assertEqual(posting.exchange_rate_date, self.today)
        reservation.opening_balance = Decimal("25.00")
        reservation.opening_balance_at = timezone.now()
        reservation.save(update_fields=["opening_balance", "opening_balance_at"])
        self.assertEqual(reservation_balance(reservation), Decimal("25.00"))
        search = self.client.get(reverse("reservation_search_popup"), {"tab": "staying"})
        self.assertEqual(search.context["reservations"][0].search_balance, Decimal("25.00"))

    def test_manual_posting_rejects_invalid_values_and_non_checked_in_stays(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        url = reverse("room_posting", args=[reservation.pk])
        data = {"account": "001", "amount": "10", "currency": "TRY", "discount_percent": "0"}
        for invalid in (
            {"account": "invalid"}, {"amount": "0"}, {"discount_percent": "101"},
            {"currency": "invalid"},
        ):
            response = self.client.post(url, {**data, **invalid})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        with patch("hotel.views.get_tcmb_rate", side_effect=TCMBRateUnavailable("Kur yok")):
            response = self.client.post(url, {**data, "currency": "USD"})
        self.assertContains(response, "Kur yok")
        reservation.status = Reservation.Status.CHECKED_OUT
        reservation.save(update_fields=["status"])
        self.assertEqual(self.client.post(url + "?modal=1", data).status_code, 400)
        self.assertFalse(ManualPosting.objects.exists())
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_manual_posting_allows_full_discount_without_changing_balance(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        url = reverse("room_posting", args=[reservation.pk])
        self.assertRedirects(self.client.post(url, {
            "account": "008", "amount": "100", "currency": "TRY", "discount_percent": "100",
        }), reverse("room_folio", args=[reservation.pk]))
        posting = reservation.manual_postings.get()
        self.assertEqual(posting.total_currency, Decimal("0.00"))
        self.assertEqual(posting.total_try, Decimal("0.00"))
        self.assertEqual(reservation_balance(reservation), Decimal("0"))

    def test_modal_payment_saves_once_and_shows_server_validation(self):
        reservation = self.create_reservation()
        url = reverse("room_payment", args=[reservation.pk]) + "?modal=1"
        page = self.client.get(url)
        self.assertEqual(page.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertContains(page, 'data-payment-form')
        self.assertContains(page, 'action="?modal=1"')
        invalid = self.client.post(url, {
            "method": "cash", "amount": "0", "currency": "TRY", "discount_percent": "0",
        })
        self.assertContains(invalid, "Tutar en az 0,01 olmalıdır.")
        self.assertFalse(RoomPayment.objects.exists())
        response = self.client.post(url, {
            "method": "cash", "amount": "125", "currency": "TRY", "discount_percent": "0",
        })
        self.assertRedirects(response, url + "&saved=1")
        self.assertEqual(RoomPayment.objects.count(), 1)
        self.assertContains(self.client.get(url + "&saved=1"), "data-payment-saved")
        self.assertEqual(RoomPayment.objects.count(), 1)

    def test_modal_payment_rejects_cancelled_reservation_in_window(self):
        reservation = self.create_reservation(status=Reservation.Status.CANCELLED)
        url = reverse("room_payment", args=[reservation.pk]) + "?modal=1"
        response = self.client.post(url, {
            "method": "cash", "amount": "125", "currency": "TRY", "discount_percent": "0",
        })
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "İptal edilmiş rezervasyona ödeme eklenemez.", status_code=400)
        self.assertEqual(response.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertFalse(RoomPayment.objects.exists())

    def test_modal_payment_saves_for_reservation_without_room(self):
        reservation = self.create_reservation(room=None)
        url = reverse("room_payment", args=[reservation.pk]) + "?modal=1"
        response = self.client.post(url, {
            "method": "cash", "amount": "125", "currency": "TRY", "discount_percent": "0",
        })
        self.assertRedirects(response, url + "&saved=1")
        self.assertEqual(reservation.payments.get().total_try, Decimal("125.00"))

    def test_payment_supports_all_configured_currencies_and_user_filter(self):
        reservation = self.create_reservation()
        currencies = ["TRY", "USD", "EUR", "GBP", "CHF", "AUD", "CAD"]

        def fake_rate(currency):
            return (Decimal("1"), None) if currency == "TRY" else (Decimal("2.5"), self.today)

        with patch("hotel.views.get_tcmb_rate", side_effect=fake_rate):
            for index, currency in enumerate(currencies):
                response = self.client.post(
                    reverse("room_payment", args=[reservation.pk]),
                    {
                        "method": RoomPayment.Method.CARD if index % 2 else RoomPayment.Method.BANK,
                        "amount": "10.00",
                        "currency": currency,
                        "exchange_rate": "1" if currency == "TRY" else "2.5",
                        "discount_percent": "0",
                    },
                )
                self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        cash = self.client.get(reverse("cash_dashboard"))
        self.assertEqual(RoomPayment.objects.count(), 7)
        self.assertIsNone(RoomPayment.objects.get(currency="TRY").exchange_rate_date)
        self.assertEqual(RoomPayment.objects.get(currency="USD").exchange_rate_date, self.today)
        self.assertEqual(cash.context["total_try"], Decimal("160.00"))
        card_filter = self.client.get(reverse("cash_dashboard"), {"date": (self.today - timedelta(days=1)).isoformat(), "user": self.user.pk})
        self.assertEqual(card_filter.context["total_try"], Decimal("160.00"))

    def test_payment_rejects_zero_amount_or_invalid_currency(self):
        reservation = self.create_reservation()
        invalid_submissions = [
            {"method": "cash", "amount": "0", "currency": "TRY", "discount_percent": "0"},
            {"method": "cash", "amount": "10", "currency": "TRY", "discount_percent": "100"},
            {"method": "cash", "amount": "10", "currency": "not-a-currency", "discount_percent": "0"},
        ]
        with patch("hotel.views.get_tcmb_rate", return_value=(Decimal("2.5"), self.today)):
            for data in invalid_submissions:
                response = self.client.post(reverse("room_payment", args=[reservation.pk]), data)
                self.assertEqual(response.status_code, 200)
        self.assertEqual(RoomPayment.objects.count(), 0)

    def test_payment_route_requires_login(self):
        reservation = self.create_reservation()
        self.client.logout()
        response = self.client.get(reverse("room_payment", args=[reservation.pk]))
        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('room_payment', args=[reservation.pk])}",
        )

    def test_tcmb_rates_endpoint_returns_rates_and_published_date(self):
        rates = {"TRY": Decimal("1"), "USD": Decimal("35.1234")}
        with patch(
            "hotel.views.get_tcmb_rates",
            return_value={"rates": rates, "published_date": self.today},
        ):
            response = self.client.get(reverse("tcmb_rates"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "rates": {"TRY": "1", "USD": "35.1234"},
            "published_date": self.today.isoformat(),
            "is_fallback": False,
        })

    def test_tcmb_failure_prevents_foreign_payment_from_being_saved(self):
        reservation = self.create_reservation()
        with patch(
            "hotel.views.get_tcmb_rate",
            side_effect=TCMBRateUnavailable("Güncel TCMB kurları alınamadı."),
        ):
            response = self.client.post(
                reverse("room_payment", args=[reservation.pk]),
                {
                    "method": RoomPayment.Method.CASH,
                    "amount": "10",
                    "currency": "USD",
                    "exchange_rate": "50",
                    "discount_percent": "0",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(RoomPayment.objects.count(), 0)
        self.assertContains(response, "Güncel TCMB kurları alınamadı.")

    def test_housekeeping_starts_dirty_and_shows_only_current_hotel_rooms(self):
        response = self.client.get(reverse("housekeeping"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Oda temizliği")
        self.assertContains(response, "100A")
        self.assertContains(response, "Temiz")
        self.assertEqual(response.context["status_counts"][Room.HousekeepingStatus.DIRTY], Room.objects.count())
        self.assertContains(response, f'href="{reverse("housekeeping")}" aria-current="page"')

    def test_room_menu_status_changes_are_shared_with_housekeeping(self):
        response = self.client.get(reverse("rooms"))
        self.assertContains(response, "Oda Durum Değiştir")
        self.assertContains(response, f'action="{reverse("room_housekeeping_status", args=[self.room.pk])}"')
        for action, label in (("clean", "Temiz"), ("dnd", "DND"), ("dirty", "Kirli")):
            response = self.client.post(
                reverse("room_housekeeping_status", args=[self.room.pk]), {"status": action},
            )
            self.assertRedirects(response, reverse("rooms"), fetch_redirect_response=False)
            self.room.refresh_from_db()
            self.assertEqual(self.room.housekeeping_status, action)
            self.assertIsNotNone(self.room.housekeeping_updated_at)
            statuses = self.client.get(reverse("housekeeping_statuses")).json()["rooms"]
            self.assertIn({"id": self.room.pk, "status": action, "label": label}, statuses)
            housekeeping = self.client.get(reverse("housekeeping"))
            self.assertContains(housekeeping, f'<span class="housekeeping-status {action}">{label}</span>')
            dashboard = self.client.get(reverse("rooms"))
            self.assertEqual(
                next(item["room"] for item in dashboard.context["room_cards"] if item["room"].pk == self.room.pk).housekeeping_status,
                action,
            )

    def test_room_filters_count_actual_occupancy_and_business_day(self):
        day = self.business_date
        self.room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        self.room.save(update_fields=["housekeeping_status"])
        self.create_reservation(
            check_in=day - timedelta(days=2), check_out=day,
            checked_in_on=day, status=Reservation.Status.CHECKED_IN,
            guest_count=3, children_count=1,
        )
        reserved_room = Room.objects.get(number="100B")
        self.create_reservation(
            reservation_id="future", room=reserved_room,
            check_in=day, check_out=day + timedelta(days=1),
        )
        dnd_room = Room.objects.get(number="100C")
        dnd_room.housekeeping_status = Room.HousekeepingStatus.DND
        dnd_room.save(update_fields=["housekeeping_status"])
        response = self.client.get(reverse("rooms"))
        counts = response.context["room_counts"]
        self.assertEqual(counts["all"], Room.objects.count())
        self.assertEqual(counts["occupied"], 1)
        self.assertEqual(counts["vacant"], Room.objects.count() - 2)
        self.assertEqual(counts["blocked"], 1)
        self.assertEqual(counts["clean_occupied"], 1)
        self.assertEqual(counts["dirty_vacant"], Room.objects.count() - 3)
        self.assertEqual(counts["dnd"], 1)
        self.assertEqual((counts["guests"], counts["children"]), (3, 1))
        self.assertEqual((counts["arrivals"], counts["arrived"], counts["departing"]), (1, 1, 1))
        self.assertContains(response, 'data-reservation-search-tab="arrivals"')
        self.assertContains(response, 'data-reservation-search-tab="departed"')

    def test_arrivals_date_range_includes_historical_checked_in_and_checked_out_reservations(self):
        start = self.business_date - timedelta(days=21)
        end = self.business_date - timedelta(days=1)
        reserved = self.create_reservation(
            reservation_id="range-reserved", status=Reservation.Status.RESERVED,
            check_in=start, check_out=start + timedelta(days=2),
        )
        checked_in = self.create_reservation(
            reservation_id="range-checked-in", status=Reservation.Status.CHECKED_IN,
            check_in=start + timedelta(days=5), check_out=start + timedelta(days=7),
        )
        checked_out = self.create_reservation(
            reservation_id="range-checked-out", status=Reservation.Status.CHECKED_OUT,
            check_in=end, check_out=end + timedelta(days=2),
            checked_in_on=end, checked_out_on=end + timedelta(days=2),
        )
        cancelled = self.create_reservation(
            reservation_id="range-cancelled", status=Reservation.Status.CANCELLED,
            check_in=start + timedelta(days=8), check_out=start + timedelta(days=10),
        )

        response = self.client.get(reverse("reservation_search_popup"), {
            "tab": "arrivals",
            "start": start.isoformat(),
            "end": end.isoformat(),
        })

        self.assertEqual(
            {reservation.pk for reservation in response.context["reservations"]},
            {reserved.pk, checked_in.pk, checked_out.pk},
        )
        self.assertNotIn(cancelled, response.context["reservations"])

    def test_reservation_search_popup_uses_business_day_and_selected_tab(self):
        day = self.business_date
        arrived = self.create_reservation(
            reservation_id="arrived", status=Reservation.Status.CHECKED_IN,
            checked_in_on=day, check_in=day, check_out=day + timedelta(days=1),
        )
        departing = self.create_reservation(
            reservation_id="departing", room=Room.objects.get(number="100B"),
            status=Reservation.Status.CHECKED_IN, check_in=day - timedelta(days=2),
            check_out=day, checked_in_on=day - timedelta(days=2),
        )
        arrival = self.create_reservation(
            reservation_id="arrival", room=Room.objects.get(number="100C"),
            status=Reservation.Status.RESERVED, check_in=day, check_out=day + timedelta(days=1),
        )
        departed = self.create_reservation(
            reservation_id="departed", room=Room.objects.create(number="T01", room_type="STD"),
            status=Reservation.Status.CHECKED_OUT, checked_in_on=day - timedelta(days=2),
            checked_out_on=day, check_in=day - timedelta(days=2), check_out=day,
        )
        checked_out_today = self.create_reservation(
            reservation_id="checked-out-today", room=Room.objects.create(number="T03", room_type="STD"),
            status=Reservation.Status.CHECKED_OUT, checked_in_on=day, checked_out_on=day,
            check_in=day, check_out=day + timedelta(days=1),
        )
        old = self.create_reservation(
            reservation_id="old", room=Room.objects.create(number="T02", room_type="STD"),
            status=Reservation.Status.CHECKED_OUT, checked_out_on=None,
            check_in=day - timedelta(days=2), check_out=day,
        )
        expected = {
            # Default Gelecekler is limited to today's planned arrival date,
            # regardless of whether those reservations are still reserved,
            # checked in, or checked out.
            "arrivals": {
                arrived.pk, arrival.pk, checked_out_today.pk,
            },
            "arrived": {arrived.pk},
            "departing": {departing.pk},
            "departed": {departed.pk, checked_out_today.pk},
            "staying": {arrived.pk, departing.pk},
        }
        for tab, ids in expected.items():
            with self.subTest(tab=tab):
                response = self.client.get(reverse("reservation_search_popup"), {"tab": tab})
                self.assertEqual({reservation.pk for reservation in response.context["reservations"]}, ids)
                self.assertContains(response, f'href="?tab={tab}" aria-current="page"')
                if tab == "arrivals":
                    self.assertContains(response, f'<a href="{reverse("room_block")}" target="_blank" rel="noopener">Blokaj</a>', html=True)
                else:
                    self.assertNotContains(response, reverse("room_block"))
        response = self.client.get(reverse("reservation_search_popup"), {"tab": "departed"})
        nights = {item.pk: item.search_nights for item in response.context["reservations"]}
        self.assertEqual(nights[departed.pk], 2)
        self.assertEqual(nights[checked_out_today.pk], 0)
        self.assertNotContains(response, reverse("room_folio", args=[old.pk]))
        self.assertContains(response, reverse("room_folio", args=[departed.pk]))
        self.assertEqual(self.client.get(reverse("reservation_search_popup"), {"tab": "invalid"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("rooms")).context["room_counts"]["departed"], 1)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("reservation_search_popup")).status_code, 302)

    def test_reservation_search_popup_balance_matches_folio(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        self.create_payment(reservation, "300.00")
        audit = NightAudit.objects.create(date=self.business_date, completed_by=self.user)
        NightAuditPosting.objects.create(
            audit=audit, reservation=reservation, room_number=self.room.number,
            guest_name=reservation.guest_name, currency="TRY", amount="120.00",
            exchange_rate="1", total_try="120.00",
        )
        response = self.client.get(reverse("reservation_search_popup"), {"tab": "staying"})
        self.assertEqual(response.context["reservations"][0].search_balance, Decimal("-180.00"))

    def test_room_block_lists_arrivals_and_shows_the_weekly_room_plan(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="block-1", room=None, room_count=2,
            check_in=day, check_out=day + timedelta(days=2),
        )
        self.create_reservation(
            reservation_id="block-2", room=Room.objects.get(number="100B"),
            check_in=day, check_out=day + timedelta(days=1),
        )
        response = self.client.get(reverse("room_block"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_date"], day)
        self.assertEqual(response.context["selected_reservation"], reservation)
        self.assertEqual(len(response.context["visible_dates"]), 7)
        self.assertEqual(response.context["remaining_rooms"], 2)
        self.assertContains(response, f'name="date" value="{day.isoformat()}"')
        self.assertContains(response, "Rez. No")
        self.assertContains(response, "Otel Durum")
        self.assertContains(response, "Aylık Göster")
        self.assertContains(response, "100A")
        self.assertContains(response, "100B")
        self.assertContains(response, 'id="workspace-drawer"')
        self.assertContains(response, f'href="{reverse("room_block")}"')

    def test_room_block_marks_reservations_with_recorded_payment_for_filter(self):
        day = self.business_date
        paid = self.create_reservation(
            reservation_id="paid-arrival", check_in=day, check_out=day + timedelta(days=1),
        )
        unpaid = self.create_reservation(
            reservation_id="unpaid-arrival", check_in=day, check_out=day + timedelta(days=1),
        )
        self.create_payment(paid, "50.00")

        response = self.client.get(reverse("room_block"))

        self.assertContains(response, 'data-early-payment-filter')
        self.assertContains(response, 'data-early-payment-indicator hidden')
        self.assertContains(response, "[E.Ödeme] = 'Checked'")
        self.assertContains(response, f'data-has-payment="true" data-selection-url=')
        self.assertContains(response, f'data-has-payment="false" data-selection-url=')
        self.assertContains(response, f'data-id="{paid.pk}"')
        self.assertContains(response, f'data-id="{unpaid.pk}"')
        self.assertContains(response, 'data-payment-filter-empty hidden')

    def test_room_block_confirms_multiple_rooms_and_preserves_prices(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="block-upgrade", room=None, room_type="STD", room_count=2,
            price=Decimal("120.00"), check_in=day, check_out=day + timedelta(days=2),
        )
        first_room = Room.objects.get(number="100D")
        second_room = Room.objects.get(number="604D")
        for offset, amount in enumerate(("120.00", "125.00")):
            ReservationNightlyRate.objects.create(
                reservation=reservation, service_date=day + timedelta(days=offset), amount=amount,
            )
        for offset, amount in enumerate(("150.00", "200.00")):
            RoomTypeRate.objects.create(
                room_type="SUIT", valid_from=day + timedelta(days=offset),
                valid_to=day + timedelta(days=offset), nightly_rate=amount,
            )
        url = reverse("room_block")
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room_number": first_room.number,
        })
        self.assertEqual(response.status_code, 200)
        reservation.refresh_from_db()
        self.assertIsNone(reservation.room)
        token = response.context["block_confirmation"]["token"]
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room_number": first_room.number, "confirm_type_change": token,
        })
        self.assertRedirects(
            response,
            f'{url}?date={day.isoformat()}&reservation={reservation.pk}',
        )
        reservation.refresh_from_db()
        self.assertEqual((reservation.room, reservation.room_type), (first_room, "STD"))
        self.assertEqual(reservation.price, Decimal("120.00"))
        self.assertEqual(
            list(reservation.nightly_rates.values_list("amount", flat=True)),
            [Decimal("120.00"), Decimal("125.00")],
        )
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room": second_room.pk, "stay_date": (day + timedelta(days=1)).isoformat(),
        })
        self.assertEqual(response.status_code, 200)
        token = response.context["block_confirmation"]["token"]
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room": second_room.pk, "stay_date": (day + timedelta(days=1)).isoformat(),
            "confirm_type_change": token,
        })
        self.assertEqual(response.status_code, 302)
        reservation.refresh_from_db()
        self.assertEqual(len(reservation.assigned_rooms), 2)
        self.assertEqual((reservation.room_type, reservation.price), ("STD", Decimal("120.00")))
        self.assertEqual(list(reservation.nightly_rates.values_list("amount", flat=True)),
                         [Decimal("120.00"), Decimal("125.00")])
        block = self.client.get(url, {"date": day.isoformat(), "reservation": reservation.pk})
        self.assertEqual(list(block.context["assigned_rooms"]), [first_room, second_room])
        self.assertContains(block, 'class="block-assigned-room"', count=2)
        available_numbers = {
            number for option in availability_options(
                "ECO", day, day + timedelta(days=2), include_tariffs=False,
            )["options"] for number in option["room_numbers"]
        }
        self.assertNotIn(first_room.number, available_numbers)
        self.assertNotIn(second_room.number, available_numbers)
        expected_room_numbers = f"{first_room.number}, {second_room.number}"
        for url_name in ("reservation_detail", "room_folio"):
            detail = self.client.get(reverse(url_name, args=[reservation.pk]))
            self.assertContains(detail, expected_room_numbers)
        self.assertContains(self.client.get(reverse("reservation_list")), expected_room_numbers)
        self.assertContains(
            self.client.get(reverse("reservation_search_popup"), {"tab": "arrivals"}),
            expected_room_numbers,
        )
        self.assertContains(
            self.client.get(reverse("group_check_in")),
            expected_room_numbers,
        )

    def test_room_block_keeps_price_without_tariff_and_rejects_conflicts(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="block-no-rate", room=None, room_type="STD",
            price=Decimal("88.00"), check_in=day, check_out=day + timedelta(days=2),
        )
        busy_room = Room.objects.get(number="100D")
        self.create_reservation(
            reservation_id="block-conflict", room=busy_room,
            check_in=day + timedelta(days=1), check_out=day + timedelta(days=2),
        )
        url = reverse("room_block")
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room_number": busy_room.number,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Seçilen oda, rezervasyonun tüm konaklama tarihleri boyunca müsait değil.")
        reservation.refresh_from_db()
        self.assertIsNone(reservation.room)
        free_room = Room.objects.get(number="604D")
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room_number": free_room.number,
        })
        self.assertEqual(response.status_code, 200)
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room_number": free_room.number,
            "confirm_type_change": response.context["block_confirmation"]["token"],
        })
        self.assertEqual(response.status_code, 302)
        reservation.refresh_from_db()
        self.assertEqual((reservation.room, reservation.room_type, reservation.price), (
            free_room, "STD", Decimal("88.00"),
        ))

    def test_room_block_confirmation_is_bound_and_rechecks_availability(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="block-confirm", room=None, room_type="SUIT",
            check_in=day, check_out=day + timedelta(days=2),
        )
        room = self.room
        other = Room.objects.get(number="100B")
        url = reverse("room_block")
        data = {"date": day.isoformat(), "reservation": reservation.pk, "room": room.pk}
        response = self.client.post(url, data)
        self.assertIsNotNone(response.context["block_confirmation"])
        token = response.context["block_confirmation"]["token"]
        response = self.client.post(url, {**data, "room": other.pk, "confirm_type_change": token})
        self.assertIsNotNone(response.context["block_confirmation"])
        reservation.refresh_from_db()
        self.assertIsNone(reservation.room)
        room.room_type = "TWN"
        room.save(update_fields=["room_type"])
        response = self.client.post(url, {**data, "confirm_type_change": token})
        self.assertIsNotNone(response.context["block_confirmation"])
        token = response.context["block_confirmation"]["token"]
        self.create_reservation(reservation_id="block-now-busy", room=room, check_in=day, check_out=day + timedelta(days=1))
        response = self.client.post(url, {**data, "confirm_type_change": token})
        self.assertContains(response, "müsait değil")
        reservation.refresh_from_db()
        self.assertIsNone(reservation.room)

    def test_room_block_allows_confirmed_downgrade(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="block-downgrade", room=None, room_type="SUIT",
            price=Decimal("190.00"), check_in=day, check_out=day + timedelta(days=1),
        )
        data = {"date": day.isoformat(), "reservation": reservation.pk, "room": self.room.pk}
        url = reverse("room_block")
        response = self.client.post(url, data)
        token = response.context["block_confirmation"]["token"]
        response = self.client.post(url, {**data, "confirm_type_change": token + "invalid"})
        self.assertIsNotNone(response.context["block_confirmation"])
        reservation.refresh_from_db()
        self.assertIsNone(reservation.room)
        response = self.client.post(url, {**data, "confirm_type_change": token})
        self.assertEqual(response.status_code, 302)
        reservation.refresh_from_db()
        self.assertEqual((reservation.room, reservation.room_type, reservation.price),
                         (self.room, "SUIT", Decimal("190.00")))

    def test_room_block_locks_single_day_and_unlocks(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="block-lock-one-day", room=self.room,
            check_in=day, check_out=day + timedelta(days=2),
        )
        url = reverse("room_block")
        data = {"date": day.isoformat(), "reservation": reservation.pk, "room": self.room.pk,
                "stay_date": (day + timedelta(days=1)).isoformat()}
        response = self.client.post(url, {**data, "action": "lock_room"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(RoomDateLock.objects.filter(
            room=self.room, reservation=reservation, date=day + timedelta(days=1),
        ).exists())
        response = self.client.get(url, {"date": day.isoformat()})
        row = next(row for row in response.context["room_rows"] if row["room"] == self.room)
        self.assertFalse(row["cells"][0]["is_locked"])
        self.assertTrue(row["cells"][1]["is_locked"])
        def available(start, end):
            return {number for option in availability_options(
                "ECO", start, end, ignore_reservation_id=reservation.pk,
                include_tariffs=False,
            )["options"] for number in option["room_numbers"]}
        self.assertNotIn(self.room.number, available(day, day + timedelta(days=2)))
        form = ReservationForm(data={
            "guest_first_name": "Test", "guest_last_name": "Guest", "room": self.room.pk,
            "room_type": self.room.room_type, "room_count": 1, "guest_count": 1,
            "children_count": 0, "board": "RO", "price": "100", "currency": "TRY",
            "check_in": day.isoformat(), "check_out": (day + timedelta(days=2)).isoformat(),
        }, business_date=day)
        self.assertFalse(form.is_valid())
        self.assertIn("kilitli", str(form.errors["room"]))
        self.client.post(url, {**data, "action": "unlock_room"})
        self.assertFalse(RoomDateLock.objects.filter(room=self.room).exists())
        self.assertIn(self.room.number, available(day, day + timedelta(days=2)))
        empty_room = Room.objects.get(number="100B")
        response = self.client.post(url, {
            "date": day.isoformat(), "reservation": reservation.pk,
            "room": empty_room.pk, "stay_date": day.isoformat(), "action": "lock_room",
        }, follow=True)
        self.assertContains(response, "Yalnızca seçili rezervasyonun dolu oda hücresi kilitlenebilir.")
        self.assertFalse(RoomDateLock.objects.filter(room=empty_room).exists())

    def test_room_block_locks_only_assigned_reservation_cells_and_blocks_room_changes(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day, check_out=day + timedelta(days=2), room_count=1,
        )
        url = reverse("room_block")
        response = self.client.post(url, {
            "date": day.isoformat(), "room": self.room.pk, "reservation": reservation.pk,
            "stay_date": day.isoformat(), "action": "lock_room",
        })
        self.assertEqual(response.status_code, 302)
        lock = RoomDateLock.objects.get(room=self.room, reservation=reservation, date=day)
        other = Room.objects.get(number="100B")
        edit_form = ReservationForm(data={
            "guest_first_name": "Test", "guest_last_name": "Guest", "room": other.pk,
            "room_type": reservation.room_type, "room_count": 1, "guest_count": 1,
            "children_count": 0, "board": "RO", "price": "100", "currency": "TRY",
            "check_in": day.isoformat(), "check_out": (day + timedelta(days=2)).isoformat(),
        }, instance=reservation, business_date=day)
        self.assertFalse(edit_form.is_valid())
        self.assertIn("Kilitli oda ataması", str(edit_form.non_field_errors()))
        self.assertEqual(lock.reservation, reservation)

    def test_room_block_moves_reservation_after_confirmation_and_rejects_locked_source(self):
        day = self.business_date
        source = self.room
        target = Room.objects.get(number="100B")
        reservation = self.create_reservation(
            reservation_id="block-move", room=source, room_type=source.room_type,
            price=Decimal("137.00"), check_in=day, check_out=day + timedelta(days=2),
        )
        url = reverse("room_block")
        data = {
            "action": "move_room", "date": day.isoformat(),
            "reservation": reservation.pk, "source_room": source.pk, "target_room": target.pk,
            "target_date": day.isoformat(),
        }
        response = self.client.post(url, data, follow=True)
        reservation.refresh_from_db()
        self.assertEqual(reservation.room, target)
        self.assertEqual(reservation.price, Decimal("137.00"))
        self.assertContains(response, "Oda değişikliği tamamlandı.")
        RoomDateLock.objects.create(room=target, reservation=reservation, date=day)
        data.update(source_room=target.pk, target_room=source.pk)
        response = self.client.post(url, data, follow=True)
        reservation.refresh_from_db()
        self.assertEqual(reservation.room, target)
        self.assertContains(response, "Kilidi açılmadan")

    def test_room_block_arrival_selection_and_monthly_view(self):
        day = self.business_date
        first = self.create_reservation(
            reservation_id="block-select-1", room=None, check_in=day, check_out=day + timedelta(days=2),
        )
        second = self.create_reservation(
            reservation_id="block-select-2", room=None, check_in=day,
            check_out=day + timedelta(days=3), guest_count=2,
        )
        response = self.client.get(reverse("room_block_selection", args=[second.pk]), {"date": day})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["guest_count"], 2)
        page = self.client.get(reverse("room_block"), {"date": day, "monthly": "1"})
        self.assertEqual(len(page.context["visible_dates"]), 30)
        self.assertContains(page, 'class="block-calendar is-monthly"')
        self.assertContains(page, 'data-selection-url=')
        self.assertContains(page, "data-monthly-toggle")
        self.assertContains(page, 'class="block-caption" hidden')

    def test_room_block_reservation_prefills_room_and_clicked_date(self):
        day = self.business_date + timedelta(days=3)
        response = self.client.get(reverse("reservation_create"), {
            "block_room": self.room.pk, "block_date": day.isoformat(), "modal": "1",
        })
        self.assertTemplateUsed(response, "hotel/reservation_form.html")
        form = response.context["form"]
        self.assertEqual(form["room"].value(), self.room.pk)
        self.assertEqual(form["room_type"].value(), self.room.room_type)
        self.assertEqual(form["check_in"].value(), day)
        self.assertEqual(form["check_out"].value(), day + timedelta(days=1))
        self.assertContains(response, f'data-room-number="{self.room.number}"')

    def test_departure_search_uses_selected_date_for_checked_in_stays(self):
        day = self.business_date
        due = self.create_reservation(
            reservation_id="due", status=Reservation.Status.CHECKED_IN,
            check_in=day - timedelta(days=2), check_out=day,
            agency="Test Agency", reservation_description="Test note",
        )
        overdue = self.create_reservation(
            reservation_id="overdue", room=Room.objects.get(number="100B"),
            status=Reservation.Status.CHECKED_IN,
            check_in=day - timedelta(days=3), check_out=day - timedelta(days=1),
        )
        future = self.create_reservation(
            reservation_id="future", room=Room.objects.get(number="100C"),
            status=Reservation.Status.CHECKED_IN,
            check_in=day - timedelta(days=1), check_out=day + timedelta(days=1),
        )
        self.create_reservation(
            reservation_id="checked-out", room=Room.objects.create(number="T01", room_type="STD"),
            status=Reservation.Status.CHECKED_OUT,
            check_in=day - timedelta(days=2), check_out=day,
        )
        url = reverse("reservation_search_popup")
        response = self.client.get(url, {"tab": "departing"})
        self.assertEqual({r.pk for r in response.context["reservations"]}, {due.pk, overdue.pk})
        self.assertContains(response, f'name="date" value="{day.isoformat()}"')
        self.assertContains(response, reverse("room_folio", args=[due.pk]))
        for text in ("Oda Tipi", "Fiyat Kodu", "HK Açıklama", "Test Agency", "Test note"):
            self.assertContains(response, text)
        response = self.client.get(url, {"tab": "departing", "date": (day + timedelta(days=1)).isoformat()})
        self.assertEqual({r.pk for r in response.context["reservations"]}, {due.pk, overdue.pk, future.pk})
        response = self.client.get(url, {"tab": "departing", "date": "invalid"})
        self.assertEqual(list(response.context["reservations"]), [])
        self.assertContains(response, 'role="alert"')

    def test_arrival_search_filters_dates_and_shows_all_and_guest_rows(self):
        day = self.business_date
        arrival = self.create_reservation(check_in=day, check_out=day + timedelta(days=1), room=None)
        future = self.create_reservation(
            reservation_id="future", room=None,
            check_in=day + timedelta(days=5), check_out=day + timedelta(days=7), room_count=2,
        )
        ReservationNightlyRate.objects.create(
            reservation=future, service_date=day + timedelta(days=5), amount=Decimal("90.00"),
        )
        self.create_saved_guest(future, first_name="Misafir", last_name="Örnek")
        cancelled = self.create_reservation(
            reservation_id="cancelled", room=None, status=Reservation.Status.CANCELLED,
            check_in=day, check_out=day + timedelta(days=1),
        )
        url = reverse("reservation_search_popup")
        response = self.client.get(url, {"tab": "arrivals"})
        self.assertEqual([r.pk for r in response.context["reservations"]], [arrival.pk])
        self.assertContains(response, f'data-edit-url="{reverse("reservation_edit", args=[arrival.pk])}"')
        self.assertContains(response, f'name="start" value="{day.isoformat()}"')
        self.assertContains(response, f'name="end" value="{day.isoformat()}"')
        params = {
            "tab": "arrivals", "start": day.isoformat(),
            "end": (day + timedelta(days=6)).isoformat(), "show_guests": "on",
        }
        response = self.client.get(url, params)
        self.assertEqual({r.pk for r in response.context["reservations"]}, {arrival.pk, future.pk})
        future_result = next(r for r in response.context["reservations"] if r.pk == future.pk)
        self.assertEqual(future_result.search_stay_total, Decimal("420.00"))
        self.assertContains(response, "Misafir Örnek")
        params["all_reservations"] = "on"
        response = self.client.get(url, params)
        self.assertEqual({r.pk for r in response.context["reservations"]}, {arrival.pk, future.pk, cancelled.pk})
        self.assertNotContains(response, f'data-edit-url="{reverse("reservation_edit", args=[cancelled.pk])}"')
        params["end"] = (day - timedelta(days=1)).isoformat()
        response = self.client.get(url, params)
        self.assertContains(response, "Bitiş tarihi başlangıç tarihinden önce olamaz.")

    def test_arrival_show_guests_lists_every_guest_by_assigned_room(self):
        day = self.business_date
        reservation = self.create_reservation(
            reservation_id="arrival-room-guests", room=None, room_count=2,
            guest_count=4, check_in=day, check_out=day + timedelta(days=2),
        )
        room_a = Room.objects.get(number="100A")
        room_b = Room.objects.get(number="100B")
        plan_a = ReservationRoomPlan.objects.create(
            reservation=reservation, room=room_a, position=1, planned_guest_count=3,
        )
        plan_b = ReservationRoomPlan.objects.create(
            reservation=reservation, room=room_b, position=2, planned_guest_count=1,
        )
        self.create_saved_guest(
            reservation, first_name="ADA", last_name="BIR", room=room_a, room_plan=plan_a,
        )
        self.create_saved_guest(
            reservation, first_name="CAN", last_name="IKI", room=room_a, room_plan=plan_a,
        )
        self.create_saved_guest(
            reservation, first_name="ECE", last_name="UC", room=room_b, room_plan=plan_b,
        )
        ReservationGuestDraft.objects.create(
            room_plan=plan_a, slot_number=3, first_name="DENIZ", last_name="DORT",
        )

        response = self.client.get(reverse("reservation_search_popup"), {
            "tab": "arrivals", "start": day.isoformat(), "end": day.isoformat(),
            "show_guests": "on",
        })

        result = response.context["reservations"][0]
        self.assertEqual(
            [(row["first_name"], row["last_name"], row["room_number"])
             for row in result.search_guest_rows],
            [
                ("ADA", "BIR", "100A"),
                ("CAN", "IKI", "100A"),
                ("DENIZ", "DORT", "100A"),
                ("ECE", "UC", "100B"),
            ],
        )
        self.assertContains(response, "DENIZ DORT")
        self.assertContains(response, "100B")

    def test_checked_in_reservation_edit_extension_populates_daily_and_folio_rates(self):
        day = self.business_date
        old_checkout = day + timedelta(days=2)
        reservation = self.create_reservation(
            reservation_id="1043",
            check_in=day,
            check_out=old_checkout,
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("0.00"),
            currency="TRY",
        )
        type_plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation,
            position=1,
            room_type=reservation.room_type,
            room_count=1,
            guest_count=1,
            price=Decimal("5000.00"),
            currency="TRY",
            daily_rate_enabled=True,
        )
        room_plan = reservation.room_plans.get()
        room_plan.room_type_plan = type_plan
        room_plan.save(update_fields=["room_type_plan"])
        ReservationNightlyRate.objects.create(
            reservation=reservation,
            room_type_plan=type_plan,
            service_date=old_checkout - timedelta(days=1),
            amount=Decimal("5000.00"),
            currency="TRY",
        )
        new_checkout = old_checkout + timedelta(days=2)
        data = {
            "guest_first_name": reservation.guest_first_name,
            "guest_last_name": reservation.guest_last_name,
            "room": reservation.room_id,
            "room_type": reservation.room_type,
            "room_count": str(reservation.room_count),
            "guest_count": str(reservation.guest_count),
            "children_count": str(reservation.children_count),
            "price": "0.00",
            "currency": "TRY",
            "check_in": day.isoformat(),
            "check_out": new_checkout.isoformat(),
            "check_in_time": reservation.check_in_time.strftime("%H:%M"),
            "check_out_time": reservation.check_out_time.strftime("%H:%M"),
            "board": reservation.board,
            "payment_type": reservation.payment_type,
            "source": reservation.source,
            "credit_type": reservation.credit_type,
            "booking_status": reservation.booking_status,
        }
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), data)
        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.check_out, new_checkout)
        extension_rates = list(
            ReservationNightlyRate.objects.filter(
                reservation=reservation,
                room_type_plan=type_plan,
                service_date__gte=old_checkout,
                service_date__lt=new_checkout,
            ).order_by("service_date")
        )
        self.assertEqual(
            [(rate.amount, rate.currency) for rate in extension_rates],
            [(Decimal("5000.00"), "TRY"), (Decimal("5000.00"), "TRY")],
        )
        folio_page = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertContains(folio_page, (old_checkout + timedelta(days=1)).strftime("%d.%m.%Y"))
        self.assertContains(folio_page, "5.000,00")

    def test_pending_reservation_edit_preserves_nightly_price_overrides(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day, check_out=day + timedelta(days=2),
            booking_status=Reservation.BookingStatus.GUARANTEED,
            check_in_time=time(12), check_out_time=time(12),
        )
        ReservationNightlyRate.objects.create(reservation=reservation, service_date=day, amount="90.00")
        data = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room": self.room.pk,
            "room_type": self.room.room_type, "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "150.00", "currency": "TRY", "check_in": day.isoformat(),
            "check_out": (day + timedelta(days=2)).isoformat(), "check_in_time": "12:00",
            "check_out_time": "12:00", "board": "RO", "payment_type": "self_payment",
            "source": "individual", "credit_type": "standard", "booking_status": "guaranteed",
        }
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), data)
        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual((reservation.guest_first_name, reservation.price), ("Mina", Decimal("150.00")))
        self.assertEqual(reservation.nightly_rates.count(), 1)
        reservation.status = Reservation.Status.CHECKED_IN
        reservation.save(update_fields=["status"])
        data["price"] = "200.00"
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), data)
        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.price, Decimal("200.00"))

    def test_edit_preserves_nightly_rates_until_currency_changes(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day, check_out=day + timedelta(days=2),
            booking_status=Reservation.BookingStatus.GUARANTEED,
            check_in_time=time(12), check_out_time=time(12), currency="TRY",
        )
        ReservationNightlyRate.objects.create(reservation=reservation, service_date=day, amount="90.00")
        data = {
            "guest_first_name": "Ada", "guest_last_name": "Yilmaz", "room": self.room.pk,
            "room_type": self.room.room_type, "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "120.00", "currency": "TRY", "check_in": day.isoformat(),
            "check_out": (day + timedelta(days=2)).isoformat(), "check_in_time": "12:00",
            "check_out_time": "12:00", "board": "RO", "payment_type": "self_payment",
            "source": "individual", "credit_type": "standard", "booking_status": "guaranteed",
        }
        url = reverse("reservation_edit", args=[reservation.pk])
        self.client.post(url, data)
        self.assertEqual(reservation.nightly_rates.count(), 1)
        data["currency"] = "EUR"
        with patch("hotel.views.get_tcmb_rate", return_value=(Decimal("40.00"), day)):
            self.client.post(url, data)
        reservation.refresh_from_db()
        self.assertEqual((reservation.currency, reservation.exchange_rate), ("EUR", Decimal("40.00")))
        self.assertFalse(reservation.nightly_rates.exists())
        self.create_payment(reservation)
        data["booking_status"] = "cancelled"
        response = self.client.post(url, data)
        self.assertContains(response, "Ödemesi bulunan rezervasyon iptal edilemez.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)

    def test_reserved_edit_saves_each_room_type_plan_and_aggregate_counts(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day, check_out=day + timedelta(days=2),
            booking_status=Reservation.BookingStatus.GUARANTEED,
            check_in_time=time(12), check_out_time=time(12),
        )
        first_plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=reservation.room_type,
            room_count=1, guest_count=1, price=reservation.price, currency=reservation.currency,
        )
        second_type = Room.objects.exclude(room_type=first_plan.room_type).values_list(
            "room_type", flat=True,
        ).first()
        self.assertIsNotNone(second_type)
        data = {
            "guest_first_name": "Ada", "guest_last_name": "Yilmaz",
            "room": str(self.room.pk), "room_type": first_plan.room_type,
            "room_count": "2", "guest_count": "3", "children_count": "0",
            "price": "120.00", "currency": "TRY",
            "check_in": day.isoformat(), "check_out": (day + timedelta(days=2)).isoformat(),
            "check_in_time": "12:00", "check_out_time": "12:00",
            "board": "RO", "payment_type": "self_payment", "source": "individual",
            "credit_type": "standard", "booking_status": "guaranteed",
            "room_type_plan_id": [str(first_plan.pk), ""],
            "room_type_plan_room_type": [first_plan.room_type, second_type],
            "room_type_plan_room_count": ["1", "1"],
            "room_type_plan_guest_count": ["1", "2"],
            "room_type_plan_price": ["120.00", "250.00"],
            "room_type_plan_currency": ["TRY", "USD"],
            "new_room_position": ["2"],
            "new_room_check_in": [(day + timedelta(days=1)).isoformat()],
            "new_room_check_out": [(day + timedelta(days=4)).isoformat()],
            "new_room_board": ["BB"], "new_room_credit_type": ["standard"],
            "new_room_payment_type": ["self_payment"], "new_room_price": ["275.00"],
            "new_room_currency": ["USD"],
        }

        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), data)

        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        reservation.refresh_from_db()
        plans = list(reservation.room_type_plans.order_by("position"))
        self.assertEqual((reservation.room_count, reservation.guest_count), (2, 3))
        self.assertEqual(
            [(plan.room_type, plan.room_count, plan.guest_count, plan.price, plan.currency) for plan in plans],
            [
                (first_plan.room_type, 1, 1, Decimal("120.00"), "TRY"),
                (second_type, 1, 2, Decimal("275.00"), "USD"),
            ],
        )
        first_room, second_room = list(reservation.room_plans.order_by("position"))
        self.assertEqual(first_room.room_id, self.room.pk)
        self.assertIsNone(second_room.room_id)
        self.assertEqual((first_room.planned_guest_count, second_room.planned_guest_count), (1, 2))
        self.assertEqual(first_room.effective_check_out, day + timedelta(days=2))
        self.assertEqual((second_room.effective_check_in, second_room.effective_check_out), (day + timedelta(days=1), day + timedelta(days=4)))
        self.assertEqual(second_room.effective_board, "BB")
        self.assertEqual(reservation.check_out, day + timedelta(days=4))

    def test_adding_a_room_adds_blank_guest_rows_for_each_room(self):
        day = self.business_date
        reservation = self.create_reservation(
            room=None, room_count=1, guest_count=2,
            check_in=day, check_out=day + timedelta(days=2),
        )
        type_plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=reservation.room_type,
            room_count=1, guest_count=2, price=reservation.price, currency=reservation.currency,
        )
        self.client.post(reverse("reservation_room_guest_draft", args=[
            reservation.pk, reservation.room_plans.get(position=1).pk, 1,
        ]), {"field": "first_name", "value": "Deniz", "expected": ""})
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), {
            "guest_first_name": "Ada", "guest_last_name": "Yilmaz", "room": "",
            "room_type": reservation.room_type, "room_count": "2", "guest_count": "2",
            "children_count": "0", "price": str(reservation.price), "currency": "TRY",
            "check_in": day.isoformat(), "check_out": (day + timedelta(days=2)).isoformat(),
            "check_in_time": "12:00", "check_out_time": "12:00", "board": "RO",
            "payment_type": "self_payment", "source": "individual", "credit_type": "standard",
            "booking_status": "guaranteed",
            "room_type_plan_id": [str(type_plan.pk)],
            "room_type_plan_room_type": [reservation.room_type],
            "room_type_plan_room_count": ["2"], "room_type_plan_guest_count": ["2"],
            "room_type_plan_price": [str(reservation.price)], "room_type_plan_currency": ["TRY"],
            "new_room_position": ["2"],
            "new_room_check_in": [day.isoformat()],
            "new_room_check_out": [(day + timedelta(days=2)).isoformat()],
            "new_room_board": ["RO"], "new_room_credit_type": ["standard"],
            "new_room_payment_type": ["self_payment"], "new_room_price": [str(reservation.price)],
            "new_room_currency": ["TRY"], "new_room_assigned_room_id": [""],
            "new_guest_drafts": json.dumps([
                {"position": 2, "slot": 1, "first_name": "Mert", "last_name": "", "vehicle_plate": ""},
            ]),
        })
        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        plans = list(reservation.room_plans.order_by("position"))
        self.assertEqual([plan.planned_guest_count for plan in plans], [1, 1])
        self.assertEqual(plans[0].guest_drafts.get().first_name, "Deniz")
        self.assertEqual(plans[1].guest_drafts.get().first_name, "Mert")
        page = self.client.get(f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers')
        self.assertEqual([len(section["rows"]) for section in page.context["room_plan_sections"]], [1, 1])
        self.assertContains(page, 'data-reservation-tab="customers"')
        self.assertNotContains(page, 'data-reservation-tab="customers" disabled')
        self.assertEqual(page.content.decode().count("data-guest-edit-row"), 2)

    def test_new_reservation_room_type_daily_rate_action_is_enabled(self):
        page = self.client.get(reverse("reservation_create"))
        self.assertContains(page, 'data-new-reservation="true"')
        self.assertContains(page, 'class="reservation-room-daily-rate-shortcut" data-daily-rate-open')
        self.assertContains(page, 'data-daily-rate-open data-plan-id=""')
        self.assertNotContains(page, 'data-daily-rate-open data-plan-id="" disabled')

    def test_new_reservation_customer_drafts_are_saved_per_room(self):
        day = self.business_date
        data = {
            "guest_first_name": "Ada", "guest_last_name": "Yilmaz", "room": "",
            "room_type": self.room.room_type, "room_count": "2", "guest_count": "3", "children_count": "0",
            "price": "100", "currency": "TRY", "check_in": day.isoformat(),
            "check_out": (day + timedelta(days=2)).isoformat(),
            "check_in_time": "12:00", "check_out_time": "12:00", "board": "RO",
            "payment_type": "self_payment", "source": "individual", "credit_type": "standard",
            "booking_status": "guaranteed",
            "room_type_plan_id": [""], "room_type_plan_room_type": [self.room.room_type],
            "room_type_plan_room_count": ["2"], "room_type_plan_guest_count": ["3"],
            "room_type_plan_price": ["100"], "room_type_plan_currency": ["TRY"],
            "new_room_position": ["1", "2"],
            "new_room_check_in": [day.isoformat()] * 2,
            "new_room_check_out": [(day + timedelta(days=2)).isoformat()] * 2,
            "new_room_board": ["RO"] * 2, "new_room_credit_type": ["standard"] * 2,
            "new_room_payment_type": ["self_payment"] * 2, "new_room_price": ["100"] * 2,
            "new_room_currency": ["TRY"] * 2,
            "new_guest_drafts": json.dumps([
                {"position": 1, "slot": 2, "first_name": "Deniz", "last_name": "Can", "vehicle_plate": ""},
                {"position": 2, "slot": 1, "first_name": "Mert", "last_name": "", "vehicle_plate": "34 ABC"},
            ]),
        }
        page = self.client.get(reverse("reservation_create"))
        self.assertNotContains(page, 'data-reservation-tab="customers" disabled')
        for tab in (
            "customers", "assets", "special-requests", "notes", "transfer",
            "files", "descriptions", "daily-price", "early-payment", "folio",
            "invoice", "price-control",
        ):
            self.assertContains(page, f'data-reservation-tab="{tab}"')
            self.assertNotContains(page, f'data-reservation-tab="{tab}" disabled')
        response = self.client.post(reverse("reservation_create"), data)
        self.assertEqual(response.status_code, 302)
        reservation = Reservation.objects.latest("pk")
        first, second = reservation.room_plans.order_by("position")
        self.assertEqual(first.guest_drafts.get(slot_number=2).first_name, "Deniz")
        self.assertEqual(second.guest_drafts.get(slot_number=1).vehicle_plate, "34 ABC")
        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(page, 'value="Deniz"')
        self.assertContains(page, 'value="Mert"')

        data["new_guest_drafts"] = json.dumps([
            {"position": 2, "slot": 3, "first_name": "Yanlış", "last_name": "", "vehicle_plate": ""},
        ])
        count = Reservation.objects.count()
        page = self.client.post(reverse("reservation_create"), data)
        self.assertEqual(Reservation.objects.count(), count)
        self.assertContains(page, "Müşteri satırları oda kişi sayılarıyla eşleşmiyor")

    def test_single_room_blank_customer_fields_save_and_open_detail(self):
        reservation = self.create_reservation(guest_count=2)
        room_plan = reservation.room_plans.get(position=1)
        draft_url = reverse("reservation_room_guest_draft", args=[reservation.pk, room_plan.pk, 1])
        response = self.client.post(draft_url, {"field": "first_name", "value": "Deniz", "expected": ""})
        self.assertEqual(response.status_code, 200)
        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(page, 'value="Deniz"')
        detail = self.client.get(reverse(
            "reservation_room_plan_guest_slot_entry", args=[reservation.pk, room_plan.pk, 1],
        ))
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.context["form"]["first_name"].value(), "Deniz")
        page = self.client.get(reverse("reservation_edit", args=[reservation.pk]))
        self.assertNotContains(page, 'data-reservation-tab="customers" disabled')
        self.assertContains(page, 'value="Deniz"')

    def test_adding_room_preserves_single_room_draft_without_a_price_plan(self):
        day = self.business_date
        reservation = self.create_reservation(
            room=None, guest_count=2, check_in=day, check_out=day + timedelta(days=2),
        )
        first = reservation.room_plans.get(position=1)
        self.client.post(reverse("reservation_room_guest_draft", args=[reservation.pk, first.pk, 2]), {
            "field": "first_name", "value": "Deniz", "expected": "",
        })
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), {
            "guest_first_name": "Ada", "guest_last_name": "Yilmaz", "room": "",
            "room_type": reservation.room_type, "room_count": "2", "guest_count": "2",
            "children_count": "0", "price": str(reservation.price), "currency": "TRY",
            "check_in": day.isoformat(), "check_out": (day + timedelta(days=2)).isoformat(),
            "check_in_time": "12:00", "check_out_time": "12:00", "board": "RO",
            "payment_type": "self_payment", "source": "individual", "credit_type": "standard",
            "booking_status": "guaranteed",
            "room_type_plan_id": [""], "room_type_plan_room_type": [reservation.room_type],
            "room_type_plan_room_count": ["2"], "room_type_plan_guest_count": ["2"],
            "room_type_plan_price": [str(reservation.price)], "room_type_plan_currency": ["TRY"],
            "new_room_position": ["2"], "new_room_check_in": [day.isoformat()],
            "new_room_check_out": [(day + timedelta(days=2)).isoformat()],
            "new_room_board": ["RO"], "new_room_credit_type": ["standard"],
            "new_room_payment_type": ["self_payment"], "new_room_price": [str(reservation.price)],
            "new_room_currency": ["TRY"], "new_room_assigned_room_id": [""],
        })
        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        first.refresh_from_db()
        self.assertEqual(first.planned_guest_count, 2)
        self.assertEqual(first.guest_drafts.get(slot_number=2).first_name, "Deniz")
        self.assertEqual(reservation.room_plans.get(position=2).planned_guest_count, 0)

    def test_new_reservation_room_rows_keep_independent_prices_dates_and_blank_rooms(self):
        day = self.business_date
        data = {
            "guest_first_name": "Ada", "guest_last_name": "Yilmaz", "room": "",
            "room_type": self.room.room_type, "room_count": "2", "guest_count": "3", "children_count": "0",
            "price": "100", "currency": "TRY", "check_in": day.isoformat(),
            "check_out": (day + timedelta(days=2)).isoformat(),
            "check_in_time": "12:00", "check_out_time": "12:00", "board": "RO",
            "payment_type": "self_payment", "source": "individual", "credit_type": "standard",
            "booking_status": "guaranteed",
            "room_type_plan_id": [""], "room_type_plan_room_type": [self.room.room_type],
            "room_type_plan_room_count": ["2"], "room_type_plan_guest_count": ["3"],
            "room_type_plan_price": ["100"], "room_type_plan_currency": ["TRY"],
            "new_room_position": ["1", "2"],
            "new_room_check_in": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            "new_room_check_out": [(day + timedelta(days=2)).isoformat(), (day + timedelta(days=3)).isoformat()],
            "new_room_board": ["RO", "BB"], "new_room_credit_type": ["standard"] * 2,
            "new_room_payment_type": ["self_payment"] * 2, "new_room_price": ["120", "150"],
            "new_room_currency": ["TRY"] * 2,
            "new_room_daily_rates": [
                json.dumps({
                    "enabled": True, "channel_room_type": self.room.room_type, "rates": [
                        {"service_date": (day + timedelta(days=index)).isoformat(),
                         "currency": "TRY", "amount": str(125 + index * 10), "is_free": False}
                        for index in range(2)
                    ],
                }),
                "",
            ],
        }
        count = Reservation.objects.count()
        data["new_room_price"] = ["120", "NaN"]
        response = self.client.post(reverse("reservation_create"), data)
        self.assertContains(response, "Yeni odaların tarih, fiyat ve pansiyon bilgilerini kontrol edin.")
        self.assertEqual(Reservation.objects.count(), count)
        data["new_room_price"] = ["120", "150"]
        data["room"] = str(self.room.pk)
        data["new_room_assigned_room_id"] = ["", str(self.room.pk)]
        response = self.client.post(reverse("reservation_create"), data)
        self.assertContains(response, "Her oda satırı için farklı ve geçerli bir oda seçin.")
        self.assertEqual(Reservation.objects.count(), count)
        data["room"] = ""
        data["new_room_assigned_room_id"] = ["", ""]
        response = self.client.post(reverse("reservation_create"), data)
        self.assertEqual(response.status_code, 302)
        reservation = Reservation.objects.latest("pk")
        first, second = list(reservation.room_plans.order_by("position"))
        self.assertIsNone(first.room_id)
        self.assertIsNone(second.room_id)
        self.assertEqual((reservation.guest_count, first.planned_guest_count, second.planned_guest_count), (3, 2, 1))
        self.assertEqual((first.room_type_plan.price, second.room_type_plan.price), (Decimal("120"), Decimal("150")))
        self.assertEqual(list(first.room_type_plan.nightly_rates.values_list("amount", flat=True)), [Decimal("125"), Decimal("135")])
        self.assertFalse(second.room_type_plan.nightly_rates.exists())
        self.assertEqual((first.effective_board, second.effective_board), ("RO", "BB"))
        self.assertEqual(first.effective_check_out, day + timedelta(days=2))
        self.assertEqual((second.effective_check_in, second.effective_check_out), (day + timedelta(days=1), day + timedelta(days=3)))
        sources = list(reservation.room_type_plans.order_by("position"))
        data.update({
            "check_out": reservation.check_out.isoformat(),
            "room_type_plan_id": [source.pk for source in sources],
            "room_type_plan_room_type": [source.room_type for source in sources],
            "room_type_plan_room_count": ["2", "1"],
            "room_type_plan_guest_count": ["2", "2"],
            "room_type_plan_price": ["150", "120"],
            "room_type_plan_currency": ["TRY", "TRY"],
            "new_room_position": ["3"],
            "new_room_check_in": [(day + timedelta(days=2)).isoformat()],
            "new_room_check_out": [(day + timedelta(days=4)).isoformat()],
            "new_room_board": ["BB"], "new_room_credit_type": ["standard"],
            "new_room_payment_type": ["self_payment"], "new_room_price": ["150"],
            "new_room_currency": ["TRY"],
            "new_room_daily_rates": [""],
            "new_room_assigned_room_id": [str(self.room.pk)],
        })
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), data)
        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        first.refresh_from_db()
        second.refresh_from_db()
        third = reservation.room_plans.get(position=3)
        self.assertEqual((first.planned_guest_count, second.planned_guest_count, third.planned_guest_count), (2, 1, 1))
        self.assertEqual((first.room_type_plan.price, second.room_type_plan.price, third.room_type_plan.price), (Decimal("120"), Decimal("150"), Decimal("150")))
        self.assertEqual(third.room_id, self.room.pk)
        self.assertEqual(reservation.room_plans.filter(room=self.room).count(), 1)

    def test_room_type_plan_daily_rates_save_currency_and_complimentary_nights(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day, check_out=day + timedelta(days=2),
            booking_status=Reservation.BookingStatus.GUARANTEED,
            check_in_time=time(12), check_out_time=time(12),
        )
        plan = ReservationRoomTypePlan.objects.create(
            reservation=reservation, position=1, room_type=reservation.room_type,
            room_count=1, guest_count=1, price=reservation.price, currency=reservation.currency,
        )
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), {
            "action": "save_daily_rates",
            "room_type_plan": str(plan.pk),
            "channel_room_type": plan.room_type,
            "daily_rate_enabled": "on",
            "service_date": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            "rate_currency": ["USD", "EUR"],
            "rate_amount": ["100.00", "0"],
            "rate_is_free": ["off", "on"],
        })

        self.assertEqual(response.status_code, 302)
        plan.refresh_from_db()
        self.assertTrue(plan.daily_rate_enabled)
        self.assertEqual(plan.channel_room_type, plan.room_type)
        self.assertEqual(
            list(plan.nightly_rates.order_by("service_date").values_list(
                "amount", "currency", "is_free",
            )),
            [
                (Decimal("100.00"), "USD", False),
                (Decimal("0.00"), "EUR", True),
            ],
        )

    def test_blocked_rooms_are_excluded_from_vacant_filters(self):
        day = self.business_date
        clean_blocked = Room.objects.get(number="100B")
        clean_blocked.housekeeping_status = Room.HousekeepingStatus.CLEAN
        clean_blocked.save(update_fields=["housekeeping_status"])
        self.create_reservation(room=clean_blocked, check_in=day, check_out=day + timedelta(days=1))
        dirty_blocked = Room.objects.get(number="100C")
        self.create_reservation(
            reservation_id="1001", room=dirty_blocked,
            check_in=day, check_out=day + timedelta(days=1),
        )
        self.create_reservation(
            reservation_id="1002", check_in=day - timedelta(days=1),
            check_out=day, status=Reservation.Status.CHECKED_IN,
        )
        self.create_reservation(
            reservation_id="1003", check_in=day, check_out=day + timedelta(days=1),
        )
        response = self.client.get(reverse("rooms"))
        counts = response.context["room_counts"]
        self.assertEqual(counts["blocked"], 3)
        self.assertEqual(counts["occupied"], 1)
        self.assertEqual(counts["dirty_occupied"], 1)
        self.assertEqual(counts["vacant"], Room.objects.count() - 3)
        self.assertEqual(counts["clean_vacant"], 0)
        self.assertEqual(counts["dirty_vacant"], Room.objects.count() - 3)
        self.assertContains(response, 'data-filter="blocked"')

    def test_reserved_cards_are_excluded_from_vacant_counts_outside_arrival_day(self):
        day = self.business_date
        clean_future = Room.objects.get(number="100A")
        clean_overdue = Room.objects.get(number="100B")
        clean_empty = Room.objects.get(number="100C")
        dirty_future = Room.objects.get(number="100D")
        clean_departed = Room.objects.get(number="101")
        Room.objects.filter(pk__in=[
            clean_future.pk, clean_overdue.pk, clean_empty.pk, clean_departed.pk,
        ]).update(housekeeping_status=Room.HousekeepingStatus.CLEAN)
        self.create_reservation(
            reservation_id="future-clean", room=clean_future,
            check_in=day + timedelta(days=1), check_out=day + timedelta(days=2),
        )
        self.create_reservation(
            reservation_id="overdue-clean", room=clean_overdue,
            check_in=day - timedelta(days=1), check_out=day + timedelta(days=1),
        )
        self.create_reservation(
            reservation_id="future-dirty", room=dirty_future,
            check_in=day + timedelta(days=1), check_out=day + timedelta(days=2),
        )
        self.create_reservation(
            reservation_id="departed", room=clean_departed,
            status=Reservation.Status.CHECKED_OUT, checked_out_on=day,
            check_in=day - timedelta(days=1), check_out=day,
        )

        response = self.client.get(reverse("rooms"))
        counts = response.context["room_counts"]
        self.assertEqual(counts["vacant"], Room.objects.count() - 3)
        self.assertEqual(counts["clean_vacant"], 2)
        self.assertEqual(counts["dirty_vacant"], Room.objects.count() - 5)
        self.assertEqual(counts["blocked"], 0)
        cards = response.content.decode().split('<div class="room-card-wrap"')
        for room in (clean_future, clean_overdue, dirty_future):
            card = next(card for card in cards if f'data-room-id="{room.pk}"' in card)
            self.assertIn('data-reserved="1" data-arrival="0"', card)
        for room in (clean_empty, clean_departed):
            card = next(card for card in cards if f'data-room-id="{room.pk}"' in card)
            self.assertIn('data-reserved="0" data-arrival="0"', card)

    def test_room_filters_use_recorded_check_in_business_day(self):
        self.create_reservation(
            check_in=self.business_date, check_out=self.business_date + timedelta(days=2),
            checked_in_on=self.today, status=Reservation.Status.CHECKED_IN,
        )
        response = self.client.get(reverse("rooms"))
        self.assertEqual(response.context["room_counts"]["arrived"], 0)
        self.assertEqual(response.context["room_counts"]["departing"], 0)

    def test_arrivals_include_rooms_checked_out_after_todays_check_in(self):
        self.create_reservation(
            check_in=self.business_date, check_out=self.business_date + timedelta(days=1),
            checked_in_on=self.business_date, status=Reservation.Status.CHECKED_OUT,
        )
        response = self.client.get(reverse("rooms"))
        self.assertEqual(response.context["room_counts"]["arrived"], 1)
        self.assertEqual(response.context["room_counts"]["occupied"], 0)

    def test_room_menu_status_update_rejects_invalid_and_unauthenticated_requests(self):
        url = reverse("room_housekeeping_status", args=[self.room.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url, {"status": "invalid"}, follow=True)
        self.assertContains(response, "Geçersiz oda durumu")
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)
        self.client.logout()
        self.assertEqual(self.client.post(url, {"status": "clean"}).status_code, 302)
        self.assertEqual(self.client.get(reverse("housekeeping_statuses")).status_code, 302)

    def test_checkout_balance_marker_only_shows_for_positive_balance_on_departing_rooms(self):
        day = self.business_date
        positive_room = self.room
        zero_room = Room.objects.get(number="100B")
        negative_room = Room.objects.get(number="100C")

        positive = self.create_reservation(
            reservation_id="balance-positive", room=positive_room,
            check_in=day - timedelta(days=1), check_out=day,
            checked_in_on=day - timedelta(days=1),
            status=Reservation.Status.CHECKED_IN,
        )
        zero = self.create_reservation(
            reservation_id="balance-zero", room=zero_room,
            check_in=day - timedelta(days=1), check_out=day,
            checked_in_on=day - timedelta(days=1),
            status=Reservation.Status.CHECKED_IN,
        )
        negative = self.create_reservation(
            reservation_id="balance-negative", room=negative_room,
            check_in=day - timedelta(days=1), check_out=day,
            checked_in_on=day - timedelta(days=1),
            status=Reservation.Status.CHECKED_IN,
        )

        ManualPosting.objects.create(
            reservation=positive, room_plan=positive.room_plans.get(),
            business_date=day, created_by=self.user,
            account=ManualPosting.Account.MINIBAR, currency="TRY",
            amount="125.00", exchange_rate="1",
            total_currency="125.00", total_try="125.00",
        )
        self.create_payment(negative, "125.00")

        response = self.client.get(reverse("rooms"))
        cards = {item["room"].pk: item for item in response.context["room_cards"]}

        self.assertTrue(cards[positive_room.pk]["departing"])
        self.assertEqual(cards[positive_room.pk]["checkout_balance"], Decimal("125.00"))
        self.assertTrue(cards[positive_room.pk]["has_positive_checkout_balance"])
        self.assertEqual(cards[zero_room.pk]["checkout_balance"], Decimal("0"))
        self.assertFalse(cards[zero_room.pk]["has_positive_checkout_balance"])
        self.assertEqual(cards[negative_room.pk]["checkout_balance"], Decimal("-125.00"))
        self.assertFalse(cards[negative_room.pk]["has_positive_checkout_balance"])

        self.assertContains(response, 'class="room-balance-marker"')
        html = response.content.decode()
        positive_card = next(card for card in html.split('<div class="room-card-wrap"') if f'data-room-id="{positive_room.pk}"' in card)
        zero_card = next(card for card in html.split('<div class="room-card-wrap"') if f'data-room-id="{zero_room.pk}"' in card)
        negative_card = next(card for card in html.split('<div class="room-card-wrap"') if f'data-room-id="{negative_room.pk}"' in card)
        self.assertIn("room-balance-marker", positive_card)
        self.assertNotIn("room-balance-marker", zero_card)
        self.assertNotIn("room-balance-marker", negative_card)

    def test_room_dashboard_sync_returns_fresh_dashboard_and_requires_login(self):
        response = self.client.get(reverse("room_dashboard_sync"))
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('class="room-grid"', payload["html"])
        self.assertIn('data-room-dashboard-sync=', payload["html"])
        self.assertNotIn('data-refresh-rooms', payload["html"])
        self.client.logout()
        self.assertEqual(self.client.get(reverse("room_dashboard_sync")).status_code, 302)

    def test_housekeeping_can_set_clean_dirty_and_dnd_for_selected_rooms(self):
        second_room = Room.objects.get(number="100B")
        self.create_reservation(status=Reservation.Status.CHECKED_IN)
        self.create_reservation(
            reservation_id="1001", room=second_room, status=Reservation.Status.CHECKED_IN,
        )
        for action, expected in (
            ("clean", Room.HousekeepingStatus.CLEAN),
            ("dnd", Room.HousekeepingStatus.DND),
            ("dirty", Room.HousekeepingStatus.DIRTY),
        ):
            response = self.client.post(
                reverse("housekeeping"), {"action": action, "room": [self.room.pk, second_room.pk]},
            )
            self.assertRedirects(response, reverse("housekeeping"))
            self.room.refresh_from_db()
            second_room.refresh_from_db()
            self.assertEqual(self.room.housekeeping_status, expected)
            self.assertIsNotNone(self.room.housekeeping_updated_at)
            self.assertEqual(second_room.housekeeping_status, expected)

    def test_housekeeping_dnd_changes_dashboard_cards_and_preserves_room_actions(self):
        reserved_room = Room.objects.get(number="100B")
        free_room = Room.objects.get(number="100C")
        occupied = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        reserved = self.create_reservation(
            reservation_id="1001",
            room=reserved_room,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=1),
        )
        self.client.post(
            reverse("housekeeping"),
            {"action": "dnd", "room": [self.room.pk, reserved_room.pk, free_room.pk]},
        )

        response = self.client.get(reverse("rooms"))
        self.assertContains(response, f'class="room-card occupied dnd"\n       href="{reverse("room_folio", args=[occupied.pk])}"')
        self.assertContains(response, f'class="room-card reserved dnd"\n       href="{reverse("room_folio", args=[reserved.pk])}"')
        self.assertContains(response, f'class="room-card free"\n       href="{reverse("reservation_create")}?room={free_room.pk}"')
        self.assertNotContains(response, f'class="room-card free dnd"\n       href="{reverse("reservation_create")}?room={free_room.pk}"')
        self.assertContains(response, "Ada Yilmaz")
        self.assertContains(response, "Misafir ekle")
        self.assertContains(response, "Walk-in (rezervasyon oluştur)")
        self.assertNotContains(response, '<div class="room-dates">DND</div>')

        self.client.post(reverse("housekeeping"), {"action": "clean", "room": [self.room.pk]})
        response = self.client.get(reverse("rooms"))
        self.assertContains(response, f'class="room-card occupied"\n       href="{reverse("room_folio", args=[occupied.pk])}"')

    def test_dirty_rooms_are_marked_on_housekeeping_and_dashboard(self):
        Room.objects.update(housekeeping_status=Room.HousekeepingStatus.CLEAN)
        reserved_room = Room.objects.get(number="100B")
        free_room = Room.objects.get(number="100C")
        occupied = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        reserved = self.create_reservation(reservation_id="1001", room=reserved_room)
        self.client.post(
            reverse("housekeeping"),
            {"action": "dirty", "room": [self.room.pk, reserved_room.pk, free_room.pk]},
        )

        response = self.client.get(reverse("housekeeping"))
        self.assertContains(response, '<tr class="housekeeping-dirty">', count=3)
        self.assertContains(response, '<span class="housekeeping-status dirty">Kirli</span>', count=3)
        response = self.client.get(reverse("rooms"))
        self.assertContains(response, f'class="room-card occupied dirty"\n       href="{reverse("room_folio", args=[occupied.pk])}"')
        self.assertContains(response, f'class="room-card reserved dirty"\n       href="{reverse("room_folio", args=[reserved.pk])}"')
        self.assertContains(response, f'class="room-card free dirty"\n       href="{reverse("reservation_create")}?room={free_room.pk}"')
        self.assertNotContains(response, '<div class="room-dates">Kirli</div>')
        self.assertContains(response, "Misafir ekle")

        self.client.post(reverse("housekeeping"), {"action": "clean", "room": [self.room.pk]})
        self.client.post(reverse("housekeeping"), {"action": "dnd", "room": [reserved_room.pk]})
        response = self.client.get(reverse("rooms"))
        self.assertContains(response, f'class="room-card occupied"\n       href="{reverse("room_folio", args=[occupied.pk])}"')
        self.assertContains(response, f'class="room-card reserved dnd"\n       href="{reverse("room_folio", args=[reserved.pk])}"')
        self.assertNotContains(response, '<div class="room-dates">Kirli</div>')
        self.assertContains(self.client.get(reverse("housekeeping")), '<tr class="housekeeping-dirty">', count=1)

    def test_all_clean_preserves_manually_selected_dnd_rooms(self):
        self.room.housekeeping_status = Room.HousekeepingStatus.DND
        self.room.save(update_fields=["housekeeping_status"])
        second_room = Room.objects.get(number="100B")
        response = self.client.post(reverse("housekeeping"), {"action": "all_clean"}, follow=True)
        self.assertRedirects(response, reverse("housekeeping"))
        self.room.refresh_from_db()
        second_room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DND)
        self.assertEqual(second_room.housekeeping_status, Room.HousekeepingStatus.CLEAN)
        self.assertContains(response, "DND odaları olduğu gibi bırakıldı.")

    def test_housekeeping_rejects_empty_or_invalid_selection(self):
        response = self.client.post(
            reverse("housekeeping"), {"action": "clean"}, follow=True,
        )
        self.assertContains(response, "İşlem yapmak için en az bir oda seçin.")
        response = self.client.post(
            reverse("housekeeping"), {"action": "clean", "room": ["999999"]}, follow=True,
        )
        self.assertContains(response, "Seçilen odalardan biri bulunamadı")

    def test_housekeeping_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("housekeeping"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('housekeeping')}")

    def test_reservation_entry_shows_real_fields_and_preserves_validation(self):
        url = reverse("reservation_create")
        response = self.client.get(url)
        self.assertContains(response, "REZERVASYON EKRANI")
        self.assertContains(response, "Rezervasyon Açıklama")
        self.assertContains(response, "Günlük Fiyat")
        self.assertContains(response, '<button type="button" disabled>⌕ Rapor</button>')
        for field in response.context["form"]:
            self.assertContains(response, f'name="{field.html_name}"', count=1)
        response = self.client.post(url, {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room_type": "STD",
            "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "100", "currency": "TRY",
            "check_in": self.today.isoformat(), "check_out": self.today.isoformat(),
        })
        self.assertContains(response, "Çıkış tarihi giriş tarihinden sonra olmalıdır.")
        self.assertFalse(Reservation.objects.exists())

    def test_reservation_entry_defaults_and_saves_requested_fields(self):
        url = reverse("reservation_create")
        response = self.client.get(url)
        form = response.context["form"]
        self.assertEqual(form["discount_amount"].value(), Decimal("0.000"))
        self.assertContains(response, 'name="discount_amount"')
        self.assertContains(response, 'step="0.001"')
        self.assertContains(response, 'value="0.000"')
        self.assertContains(response, 'name="guest_first_name" maxlength="100" autofocus')
        self.assertEqual(form["board"].value(), "RO")
        self.assertEqual(form["payment_type"].value(), "self_payment")
        self.assertEqual(form["source"].value(), "individual")
        self.assertEqual(form["credit_type"].value(), "standard")
        self.assertEqual(form["check_in_time"].value(), time(12))
        self.assertEqual(form["check_in"].value(), self.business_date)
        self.assertEqual([value for value, _ in form.fields["board"].choices], ["RO", "BB"])
        self.assertEqual(
            [value for value, _ in form.fields["payment_type"].choices],
            ["city_ledger", "comp", "self_payment"],
        )
        self.assertEqual(
            [value for value, _ in form.fields["source"].choices],
            ["agency", "internet", "individual", "business", "walk_in"],
        )
        self.assertEqual(
            [value for value, _ in form.fields["credit_type"].choices],
            ["blacklist", "unlimited", "standard"],
        )
        self.assertContains(response, 'id="price-list" disabled')
        self.create_reservation(reservation_id="25")
        payload = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room_type": "STD",
            "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "120", "currency": "TRY",
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
            "check_in_time": "15:45", "check_out_time": "11:30",
            "agency": "Booking.com", "agency_reference": "OTA-12aB", "board": "BB",
            "payment_type": "city_ledger", "source": "internet", "credit_type": "blacklist",
            "booking_status": "guaranteed",
        }
        response = self.client.post(url, payload)
        reservation = Reservation.objects.get(reservation_id="1000")
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(reservation.agency_reference, "OTA-12aB")
        self.assertEqual(reservation.agency, "Booking.com")
        self.assertEqual(reservation.check_in_time, time(15, 45))
        self.assertEqual(reservation.check_out_time, time(11, 30))
        self.assertEqual(
            (reservation.board, reservation.payment_type, reservation.source, reservation.credit_type),
            ("BB", "city_ledger", "internet", "blacklist"),
        )
        view = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(view, 'value="OTA-12aB"')
        self.assertContains(view, 'value="15:45"')
        payload["credit_type"] = "invalid"
        response = self.client.post(url, payload)
        self.assertIn("credit_type", response.context["form"].errors)
        self.assertEqual(Reservation.objects.count(), 2)

    def test_reservation_entry_agencies_are_alphabetical(self):
        response = self.client.get(reverse("reservation_create"))
        self.assertEqual(
            list(response.context["form"].fields["agency"].choices),
            [("", ""), *[(name, name) for name in (
                "Agoda", "Booking.com", "Expedia", "Hotelbeds",
                "Odamax (ETS)", "Trip.com", "Walkin",
            )]],
        )

    def test_reservation_entry_saves_options_and_origin_country(self):
        response = self.client.get(reverse("reservation_create"))
        self.assertContains(response, '<option value="TR">TR — Türkiye</option>')
        payload = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room_type": "STD",
            "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "120", "currency": "TRY",
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
            "check_in_time": "12:00", "check_out_time": "12:00",
            "board": "RO", "payment_type": "self_payment", "source": "individual",
            "credit_type": "standard", "booking_status": "guaranteed",
            "quota": "on", "free_apply": "on",
            "early_discount_enabled": "on", "early_discount_percent": "10.5",
            "discount_enabled": "on", "discount_percent": "5",
            "discount_amount": "12.345", "discount_description": "Kampanya",
            "origin_country": "TR", "reservation_description": "Özel not",
        }
        response = self.client.post(reverse("reservation_create"), payload)
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertTrue(reservation.quota)
        self.assertTrue(reservation.free_apply)
        self.assertTrue(reservation.early_discount_enabled)
        self.assertEqual(reservation.early_discount_percent, Decimal("10.50"))
        self.assertTrue(reservation.discount_enabled)
        self.assertEqual(reservation.discount_percent, Decimal("5.00"))
        self.assertEqual(reservation.discount_amount, Decimal("12.345"))
        self.assertEqual(reservation.discount_description, "Kampanya")
        self.assertEqual(reservation.origin_country, "TR")
        self.assertEqual(reservation.reservation_description, "Özel not")

    def test_reservation_room_type_selector_uses_current_inventory(self):
        Room.objects.create(number="701", room_type="DELUXE")
        response = self.client.get(reverse("reservation_create"))
        form = response.context["form"]
        self.assertContains(response, 'name="room_type_plan_room_type"')
        self.assertContains(response, '<option value="ECO" selected>ECO</option>')
        self.assertEqual(
            [value for value, _ in form.fields["room_type"].choices],
            list(Room.objects.values_list("room_type", flat=True).distinct().order_by("room_type")),
        )
        room_section = response.content.decode().split('class="reservation-room-fields"', 1)[1]
        room_section = room_section.split('class="reservation-room-actions"', 1)[0]
        names = (
            "room_type_plan_room_type", "room_type_plan_room_count",
            "room_type_plan_guest_count", "room_type_plan_price",
            "room_type_plan_currency",
        )
        positions = [room_section.index(f'name="{name}"') for name in names]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn('name="room"', room_section)
        self.assertNotIn('name="children_count"', room_section)

    def test_reservation_entry_hides_room_and_children_fields(self):
        response = self.client.get(reverse("reservation_create"))
        self.assertContains(response, 'type="hidden" name="room"')
        self.assertContains(response, 'type="hidden" name="children_count" value="0"')
        self.assertNotContains(response, 'class="reservation-room-additional"')
        self.assertNotContains(response, 'for="id_room"')
        self.assertNotContains(response, 'for="id_children_count"')
        payload = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room_type": "STD",
            "room_count": "1", "guest_count": "2", "children_count": "0",
            "price": "100", "currency": "TRY", "board": "RO",
            "payment_type": "self_payment", "source": "individual", "credit_type": "standard",
            "check_in_time": "12:00", "check_out_time": "12:00", "booking_status": "guaranteed",
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
        }
        response = self.client.post(reverse("reservation_create"), payload)
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertIsNone(reservation.room)
        self.assertEqual(reservation.children_count, 0)

    def test_room_search_shows_only_available_rooms_of_selected_type(self):
        eco_room = Room.objects.filter(room_type="ECO").first()
        self.assertIsNotNone(eco_room)
        eco_room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        eco_room.save(update_fields=["housekeeping_status"])
        Reservation.objects.create(
            reservation_id="occupied-eco", guest_first_name="A", guest_last_name="B",
            room=eco_room, room_type="ECO", check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
        )
        response = self.client.get(reverse("reservation_room_search"), {
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
            "room_type": "ECO",
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(eco_room.number, [room["number"] for room in response.json()["rooms"]])
        available = response.json()["rooms"]
        self.assertTrue(available)
        self.assertTrue(all(room["room_type"] == "ECO" for room in available))

    def test_room_search_uses_selected_non_eco_type_for_availability(self):
        room = Room.objects.exclude(room_type="ECO").order_by("number").first()
        self.assertIsNotNone(room)
        room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        room.save(update_fields=["housekeeping_status"])
        check_in = self.business_date + timedelta(days=30)
        response = self.client.get(reverse("reservation_room_search"), {
            "check_in": check_in.isoformat(),
            "check_out": (check_in + timedelta(days=1)).isoformat(),
            "room_type": room.room_type,
        })
        self.assertEqual(response.status_code, 200)
        available = response.json()["rooms"]
        self.assertTrue(available)
        self.assertTrue(all(item["room_type"] == room.room_type for item in available))
        self.assertIn(room.number, [item["number"] for item in available])

    def test_room_search_all_rooms_includes_every_available_room_and_floor_status(self):
        response = self.client.get(reverse("reservation_room_search"), {
            "check_in": (self.business_date + timedelta(days=10)).isoformat(),
            "check_out": (self.business_date + timedelta(days=11)).isoformat(),
            "all": "1",
        })
        self.assertEqual(response.status_code, 200)
        available = response.json()["rooms"]
        self.assertGreater(len({room["room_type"] for room in available}), 1)
        room_100a = next(room for room in available if room["number"] == "100A")
        self.assertEqual(
            (room_100a["floor"], room_100a["dirty_days"], room_100a["person_count"], room_100a["status"]),
            ("A Katı", None, 0, "Kirli"),
        )
        room_601a = next(room for room in available if room["number"] == "601A")
        self.assertEqual(room_601a["floor"], "6. Kat")

    def test_room_search_shows_dirty_days_or_zero_for_clean_rooms(self):
        clean_room = Room.objects.filter(room_type="ECO").first()
        clean_room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        clean_room.save(update_fields=["housekeeping_status"])
        dirty_room = Room.objects.filter(room_type="ECO").exclude(pk=clean_room.pk).first()
        dirty_room.housekeeping_status = Room.HousekeepingStatus.DIRTY
        dirty_room.housekeeping_updated_at = timezone.make_aware(datetime.combine(
            timezone.localdate() - timedelta(days=3), time.min,
        ))
        dirty_room.save(update_fields=["housekeeping_status", "housekeeping_updated_at"])
        response = self.client.get(reverse("reservation_room_search"), {
            "check_in": (self.business_date + timedelta(days=10)).isoformat(),
            "check_out": (self.business_date + timedelta(days=11)).isoformat(),
            "room_type": "ECO",
        })
        rooms = {room["id"]: room for room in response.json()["rooms"]}
        self.assertEqual(rooms[clean_room.pk]["dirty_days"], 0)
        self.assertEqual(rooms[dirty_room.pk]["dirty_days"], 3)

    def test_room_search_validates_dates_and_requires_login(self):
        url = reverse("reservation_room_search")
        response = self.client.get(url, {"check_in": "bad", "check_out": "bad"})
        self.assertEqual(response.status_code, 400)
        self.client.logout()
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

    def test_selected_room_is_saved_with_reservation(self):
        response = self.client.post(reverse("reservation_create"), {
            "guest_first_name": "Mina", "guest_last_name": "Kaya",
            "room": str(self.room.pk), "room_type": self.room.room_type,
            "room_count": "1", "guest_count": "2", "children_count": "0",
            "price": "100", "currency": "TRY", "board": "RO",
            "payment_type": "self_payment", "source": "individual", "credit_type": "standard",
            "check_in_time": "12:00", "check_out_time": "12:00", "booking_status": "guaranteed",
            "check_in": (self.business_date + timedelta(days=1)).isoformat(),
            "check_out": (self.business_date + timedelta(days=2)).isoformat(),
        })
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(reservation.room, self.room)

    def test_reservation_screen_renders_room_picker_controls(self):
        response = self.client.get(reverse("reservation_create"))
        self.assertContains(response, 'data-reservation-tab="rooms"')
        self.assertContains(response, 'data-reservation-tab="price-control"')
        self.assertNotContains(response, 'data-reservation-tab="price-control" disabled')
        self.assertContains(response, 'data-room-total')
        self.assertContains(response, "hotel/reservation_total.js")
        self.assertContains(response, 'type="number" min="1" step="1" value="1" data-stay-days')
        self.assertContains(response, "hotel/stay_duration.js")
        self.assertContains(response, 'data-reservation-panel="room-type"')
        self.assertContains(response, 'data-reservation-panel="rooms" hidden')
        self.assertContains(response, 'data-room-picker-cell')
        self.assertContains(response, 'data-room-picker-open')
        self.assertContains(response, 'data-room-search-all')
        self.assertContains(response, "Odalar yükleniyor…")
        room_type_panel = response.content.decode().split('data-reservation-panel="room-type"', 1)[1]
        room_type_panel = room_type_panel.split('data-reservation-panel="rooms"', 1)[0]
        self.assertNotIn("data-room-picker-cell", room_type_panel)
        self.assertContains(response, "Klimalı")
        self.assertContains(response, "Manzaralı")
        self.assertContains(response, "Sigara İçilir")
        self.assertContains(response, "Sigara İçilemez")
        self.assertContains(response, "Kirli Gün")
        self.assertContains(response, "Kişi Alanı")
        self.assertContains(response, "Blokaj Sil")
        self.assertContains(response, "Otel Durum")
        self.assertContains(response, "Müşteri Ad")
        self.assertContains(response, "Müşteri Soyad")
        self.assertContains(response, "(Tümünü Göster)")

    def test_reserved_screen_preserves_legacy_room_type_and_enables_editing(self):
        reservation = self.create_reservation(room_type="LEGACY")
        response = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(response, '<option value="LEGACY" selected>LEGACY</option>')
        self.assertFalse(response.context["form"].fields["room_type"].disabled)
        self.assertContains(response, 'name="room_type_plan_room_type"')
        self.assertContains(response, "data-daily-rate-dialog")
        self.assertContains(response, "Kanal Yönetimi")
        self.assertContains(response, "data-room-total-footer")
        self.assertContains(
            response,
            f'formaction="{reverse("reservation_edit", args=[reservation.pk])}"',
        )

    def test_reservation_room_type_selector_rejects_unknown_type_and_retains_values(self):
        payload = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room_type": "UNKNOWN",
            "room_count": "2", "guest_count": "4", "children_count": "1",
            "price": "125.50", "currency": "TRY", "board": "RO",
            "payment_type": "self_payment", "source": "individual", "credit_type": "standard",
            "check_in_time": "12:00", "check_out_time": "12:00", "booking_status": "guaranteed",
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
        }
        response = self.client.post(reverse("reservation_create"), payload)
        self.assertIn("room_type", response.context["form"].errors)
        self.assertEqual(response.context["form"]["price"].value(), "125.50")
        self.assertFalse(Reservation.objects.exists())
        payload["room_type"] = "QUAD"
        response = self.client.post(reverse("reservation_create"), payload)
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(
            (reservation.room_type, reservation.room_count, reservation.guest_count,
             reservation.children_count, reservation.price, reservation.currency),
            ("QUAD", 2, 4, 1, Decimal("125.50"), "TRY"),
        )

    def test_existing_reservation_shows_unknown_new_fields_without_inventing_defaults(self):
        reservation = self.create_reservation(board="Oda kahvaltı", agency="Atlas")
        form = self.client.get(reverse("reservation_screen", args=[reservation.pk])).context["form"]
        self.assertEqual(form["board"].value(), "Oda kahvaltı")
        self.assertEqual(form["agency"].value(), "Atlas")
        for field in ("payment_type", "source", "credit_type"):
            self.assertEqual(form[field].value(), "")
            self.assertEqual(form.fields[field].choices[0][0], "")
        self.assertIsNone(form["check_in_time"].value())
        self.assertIsNone(form["check_out_time"].value())

    def test_booking_options_and_cancellation_release_room(self):
        create_url = reverse("reservation_create")
        form = self.client.get(create_url).context["form"]
        self.assertEqual(form["booking_status"].value(), "guaranteed")
        self.assertFalse(form["commission_type"].value())
        self.assertFalse(form["reservation_group"].value())
        self.assertEqual([x[0] for x in form.fields["commission_type"].choices], ["", "10", "15", "20", "25", "30", "5"])
        self.assertEqual([x[0] for x in form.fields["reservation_group"].choices], ["", "group", "internet", "walkin", "non_refundable"])
        self.assertEqual([x[0] for x in form.fields["booking_status"].choices], ["guaranteed", "cancelled", "optional", "temp", "waitlist"])
        payload = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room_type": self.room.room_type,
            "room": self.room.pk, "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "120", "currency": "TRY", "board": "RO", "payment_type": "self_payment",
            "source": "individual", "credit_type": "standard", "check_in_time": "12:00",
            "check_out_time": "12:00", "booking_status": "optional", "commission_type": "15",
            "reservation_group": "internet", "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
        }
        response = self.client.post(create_url, payload)
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual((reservation.booking_status, reservation.commission_type, reservation.reservation_group),
                         ("optional", "15", "internet"))
        url = reverse("reservation_screen", args=[reservation.pk])
        self.assertRedirects(self.client.post(url, {"booking_status": "cancelled"}), url)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CANCELLED)
        self.assertEqual(reservation.booking_status, Reservation.BookingStatus.CANCELLED)
        self.assertIsNone(room_reservation_for_today([reservation], self.business_date))
        payload["booking_status"] = "guaranteed"
        self.client.post(create_url, payload)
        self.assertEqual(Reservation.objects.count(), 2)
        payload["booking_status"] = "cancelled"
        self.client.post(create_url, payload)
        self.assertEqual(Reservation.objects.filter(status=Reservation.Status.CANCELLED).count(), 2)

    def test_cancellation_rejects_paid_or_checked_in_reservations(self):
        for status, paid in ((Reservation.Status.RESERVED, True), (Reservation.Status.CHECKED_IN, False),
                             (Reservation.Status.CHECKED_OUT, False)):
            with self.subTest(status=status):
                reservation = self.create_reservation(reservation_id=str(3000 + Reservation.objects.count()), status=status)
                if paid:
                    self.create_payment(reservation)
                response = self.client.post(reverse("reservation_screen", args=[reservation.pk]), {"booking_status": "cancelled"})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["status_form"].errors)
                reservation.refresh_from_db()
                self.assertEqual(reservation.status, status)

    def test_unassigned_selected_statuses_reduce_capacity_until_cancelled(self):
        start = self.business_date + timedelta(days=5)
        end = start + timedelta(days=1)
        before = availability_options("STD", start, end)["options"][0]["available_count"]
        for index, choice in enumerate(("guaranteed", "optional", "temp", "waitlist"), 1):
            reservation = self.create_reservation(
                reservation_id=str(4000 + index), room=None, room_type="STD",
                check_in=start, check_out=end, booking_status=choice,
            )
            after = availability_options("STD", start, end)
            self.assertEqual(after["options"][0]["available_count"], before - 1)
            self.assertFalse(after["tentative_bookings"])
            self.client.post(reverse("reservation_screen", args=[reservation.pk]), {"booking_status": "cancelled"})
            self.assertEqual(availability_options("STD", start, end)["options"][0]["available_count"], before)

    def test_operational_forms_use_business_date_instead_of_calendar_date(self):
        reservation_form = ReservationForm()
        self.assertEqual(reservation_form.business_date, self.business_date)

        online_rate_form = AssistantOnlineRateForm({
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
            "adults": "2",
        })
        self.assertTrue(online_rate_form.is_valid(), online_rate_form.errors)

        pre_reservation_form = AssistantPreReservationForm()
        self.assertEqual(pre_reservation_form.business_date, self.business_date)
        response = self.client.get(reverse("help_assistant"))
        online_rate = response.context["online_rate_form"]
        self.assertEqual(online_rate["check_in"].value(), self.business_date)
        self.assertEqual(
            online_rate["check_out"].value(), self.business_date + timedelta(days=1),
        )

    def test_legacy_room_walk_in_screen_is_retired(self):
        response = self.client.get(
            reverse("reservation_create"), {"room": self.room.pk, "modal": "1"},
        )
        self.assertRedirects(response, reverse("rooms"))

    def test_room_block_quick_check_in_creates_stay_and_opens_editable_reservation(self):
        day = current_business_day().date
        response = self.client.post(
            reverse("room_block_quick_check_in", args=[self.room.pk]), {"nights": "3"},
        )
        self.assertEqual(response.status_code, 200)
        reservation = Reservation.objects.get()
        self.assertEqual(response.json()["edit_url"], f'{reverse("reservation_edit", args=[reservation.pk])}?modal=1')
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.checked_in_on, day)
        self.assertEqual((reservation.check_in, reservation.check_out), (day, day + timedelta(days=3)))
        self.assertEqual(reservation.room, self.room)
        self.assertEqual(reservation.guest_name, "ODA BLOKAJ")
        self.assertEqual(reservation.price, Decimal("0"))
        self.assertFalse(reservation.guests.exists())

        edit_page = self.client.get(f'{reverse("reservation_edit", args=[reservation.pk])}?modal=1')
        self.assertContains(edit_page, "REZERVASYON EKRANI")
        self.assertContains(edit_page, '<body class="reservation-entry-view reservation-modal-view">')
        self.assertContains(edit_page, '<main class="page reservation-entry-page">')
        self.assertContains(edit_page, "Misafir ekle")
        self.assertFalse(edit_page.context["form"].fields["guest_first_name"].disabled)
        self.assertFalse(edit_page.context["form"].fields["price"].disabled)

        update = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room": self.room.pk,
            "room_type": self.room.room_type, "room_count": "1", "guest_count": "2",
            "children_count": "0", "price": "250.00", "currency": "TRY",
            "check_in": day.isoformat(), "check_out": (day + timedelta(days=4)).isoformat(),
            "check_in_time": "12:00", "check_out_time": "12:00", "board": "RO",
            "payment_type": "self_payment", "source": "walk_in", "credit_type": "standard",
            "booking_status": "guaranteed",
        }
        saved = self.client.post(reverse("reservation_edit", args=[reservation.pk]), update)
        self.assertRedirects(saved, reverse("reservation_screen", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual((reservation.guest_name, reservation.guest_count), ("Mina Kaya", 2))
        self.assertEqual(reservation.price, Decimal("250.00"))
        self.assertEqual(reservation.check_out, day + timedelta(days=4))
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        details = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(details, f'href="{reverse("reservation_edit", args=[reservation.pk])}">Düzenle</a>')

        guest_response = self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset(self.guest_data(), initial_forms=1),
        )
        self.assertRedirects(guest_response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(reservation.guests.count(), 1)

    def test_room_block_quick_check_in_rejects_occupied_room_and_invalid_duration(self):
        day = current_business_day().date
        occupied = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=day, check_out=day + timedelta(days=2),
        )
        response = self.client.post(
            reverse("room_block_quick_check_in", args=[occupied.room_id]), {"nights": "1"},
        )
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Reservation.objects.filter(guest_first_name="ODA").exists())

        response = self.client.post(
            reverse("room_block_quick_check_in", args=[Room.objects.get(number="100B").pk]),
            {"nights": "0"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Reservation.objects.count(), 1)

    def test_walk_in_modal_validates_and_saves_reservation(self):
        url = f'{reverse("reservation_create")}?room={self.room.pk}&modal=1'
        data = {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room": self.room.pk,
            "room_type": self.room.room_type, "room_count": "1", "guest_count": "1",
            "children_count": "0", "price": "120", "currency": "TRY",
            "check_in": self.today.isoformat(), "check_out": self.today.isoformat(),
        }
        invalid = self.client.post(url, data)
        self.assertContains(invalid, "Çıkış tarihi giriş tarihinden sonra olmalıdır.")
        self.assertContains(invalid, "WALK-IN EKRANI")
        self.assertEqual(str(invalid.context["form"]["room"].value()), str(self.room.pk))
        self.assertFalse(Reservation.objects.exists())
        data["check_out"] = (self.today + timedelta(days=1)).isoformat()
        saved = self.client.post(url, data)
        self.assertContains(saved, "data-walk-in-saved")
        reservation = Reservation.objects.get()
        self.assertEqual(reservation.room, self.room)
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.checked_in_on, self.today)
        self.assertEqual(reservation.guests.count(), 0)

    def test_walk_in_lists_searches_and_reuses_registered_customer(self):
        customer = Customer.objects.create(
            first_name="ADA", last_name="YILMAZ", nationality="DEU",
            document_number="WALKIN-PASS-42", document_type="Pasaport",
            title="Bay", birth_date=date(1990, 1, 1),
            marital_status="Bekar", gender="Erkek",
            residence_address="Berlin", birthplace="Berlin",
        )
        walkin_url = f'{reverse("reservation_create")}?room={self.room.pk}&modal=1'
        page = self.client.get(walkin_url)
        self.assertContains(page, 'data-walkin-customer-picker')
        self.assertContains(page, 'data-walkin-customer-search')

        listed = self.client.get(reverse("customer_identity_lookup"), {"list": "1"})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["results"][0]["customer_id"], customer.pk)
        searched = self.client.get(
            reverse("customer_identity_lookup"), {"search": "ada yilmaz"},
        )
        self.assertEqual(
            [row["customer_id"] for row in searched.json()["results"]],
            [customer.pk],
        )

        guest_values = self.guest_data(
            nationality="DEU", document_number="WALKIN-PASS-42",
            first_name="ADA", last_name="YILMAZ",
        )
        payload = {
            "guest_first_name": "ADA", "guest_last_name": "YILMAZ",
            "room": self.room.pk, "room_type": self.room.room_type,
            "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "120", "currency": "TRY",
            "check_in": self.business_date.isoformat(),
            "check_out": (self.business_date + timedelta(days=1)).isoformat(),
            "guest_customer_id": str(customer.pk),
            **{f"guest-{key}": value for key, value in guest_values.items()},
        }
        saved = self.client.post(walkin_url, payload)
        self.assertContains(saved, "data-walk-in-saved")
        reservation = Reservation.objects.get()
        guest = reservation.guests.get()
        self.assertEqual(guest.customer_id, customer.pk)
        self.assertEqual((guest.first_name, guest.last_name), ("ADA", "YILMAZ"))
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.room_plans.get().status, Reservation.Status.CHECKED_IN)

    def test_walk_in_quick_confirm_checks_in_with_walkin_default_without_guest_details(self):
        url = f'{reverse("reservation_create")}?room={self.room.pk}&modal=1'
        opened = self.client.get(url)
        self.assertEqual(opened.context["form"]["guest_first_name"].value(), "WALKIN")
        self.assertEqual(opened.context["form"]["guest_last_name"].value(), "")

        response = self.client.post(url, {
            "action": "quick_hold",
            "room": str(self.room.pk),
            "guest_first_name": "",
            "guest_last_name": "",
        })
        self.assertContains(response, "data-walk-in-saved")
        reservation = Reservation.objects.get()
        self.assertEqual(reservation.guest_first_name, "WALKIN")
        self.assertEqual(reservation.guest_last_name, "")
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.checked_in_on, self.today)
        plan = reservation.room_plans.get()
        self.assertEqual(plan.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(plan.checked_in_on, self.today)
        self.assertEqual(reservation.guests.count(), 0)

    def test_walk_in_blocks_guest_already_checked_in_to_another_room(self):
        day = self.business_date
        active_reservation = self.create_reservation(
            reservation_id="1998", status=Reservation.Status.CHECKED_IN,
            check_in=day, check_out=day + timedelta(days=2),
        )
        self.create_saved_guest(active_reservation)
        target_room = Room.objects.get(number="100B")
        payload = {
            "guest_first_name": "Ada", "guest_last_name": "Yilmaz", "room": target_room.pk,
            "room_type": target_room.room_type, "room_count": "1", "guest_count": "1",
            "children_count": "0", "price": "120", "currency": "TRY",
            "check_in": day.isoformat(), "check_out": (day + timedelta(days=1)).isoformat(),
            **{f"guest-{key}": value for key, value in self.guest_data().items()},
        }
        response = self.client.post(f'{reverse("reservation_create")}?room={target_room.pk}', payload)
        self.assertContains(response, "Oda: 100A")
        self.assertEqual(Reservation.objects.count(), 1)
        self.assertEqual(Guest.objects.filter(reservation=active_reservation).count(), 1)

    def test_general_reservation_uses_modal_without_walk_in(self):
        response = self.client.get(reverse("reservation_create"), {"modal": "1"})
        self.assertContains(response, "REZERVASYON EKRANI")
        self.assertContains(response, "data-reservation-close")
        self.assertNotContains(response, '<header class="topbar">')
        self.assertContains(self.client.get(reverse("reservation_list")), "data-reservation-modal")

        response = self.client.post(f'{reverse("reservation_create")}?modal=1', {
            "guest_first_name": "Mina", "guest_last_name": "Kaya", "room_type": "STD",
            "room_count": "1", "guest_count": "1", "children_count": "0",
            "price": "120", "currency": "TRY",
            "board": "RO", "payment_type": "self_payment", "source": "individual",
            "credit_type": "standard", "check_in_time": "12:00", "check_out_time": "12:00",
            "booking_status": "guaranteed",
            "check_in": self.today.isoformat(),
            "check_out": (self.today + timedelta(days=1)).isoformat(),
        })
        self.assertContains(response, "data-walk-in-saved")
        self.assertIsNone(Reservation.objects.get().room)

    def test_existing_reservation_screen_only_allows_status_changes_on_main_form(self):
        reservation = self.create_reservation()
        url = reverse("reservation_screen", args=[reservation.pk])
        response = self.client.get(url)
        self.assertContains(response, f"Rezervasyon #{reservation.reservation_id}")
        self.assertContains(response, 'name="guest_first_name" value="Ada"')
        self.assertFalse(any(field.disabled for field in response.context["form"].fields.values()))
        self.assertContains(response, f'name="check_in" value="{reservation.check_in.isoformat()}"')
        self.assertContains(response, f'name="check_out" value="{reservation.check_out.isoformat()}"')
        self.assertContains(response, f'href="{reverse("reservation_detail", args=[reservation.pk])}"')
        self.assertContains(response, "Rezervasyon bilgilerini düzenleyip kaydedin.")
        self.assertRedirects(self.client.post(url, {"guest_first_name": "Başka", "booking_status": "optional"}), url)
        reservation.refresh_from_db()
        self.assertEqual(reservation.guest_first_name, "Ada")
        self.client.logout()
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_reservation_screen_save_closes_tab_after_persisting_changes(self):
        day = self.business_date
        reservation = self.create_reservation(
            check_in=day, check_out=day + timedelta(days=2),
            booking_status=Reservation.BookingStatus.GUARANTEED,
            check_in_time=time(12), check_out_time=time(12),
        )
        screen_url = reverse("reservation_screen", args=[reservation.pk])
        screen = self.client.get(screen_url)
        self.assertContains(
            screen,
            f'data-save-action="{reverse("reservation_edit", args=[reservation.pk])}?close_on_save=1&amp;return_to=folio"',
        )

        payload = {
            "guest_first_name": "Kamil",
            "guest_last_name": "Murtazaoglu",
            "room": str(reservation.room_id),
            "room_type": reservation.room_type,
            "room_count": "1",
            "guest_count": "1",
            "children_count": "0",
            "price": "150.00",
            "currency": "TRY",
            "check_in": day.isoformat(),
            "check_out": (day + timedelta(days=3)).isoformat(),
            "check_in_time": "12:00",
            "check_out_time": "14:00",
            "board": "BB",
            "payment_type": "self_payment",
            "source": "walk_in",
            "credit_type": "standard",
            "booking_status": "guaranteed",
        }
        response = self.client.post(
            f'{reverse("reservation_edit", args=[reservation.pk])}?close_on_save=1&return_to=folio',
            payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "hotel/reservation_saved.html")
        self.assertTrue(response.context["close_window"])
        self.assertEqual(response.context["return_url"], reverse("room_folio", args=[reservation.pk]))
        self.assertContains(response, "Rezervasyon kaydedildi.")
        reservation.refresh_from_db()
        self.assertEqual(
            (reservation.guest_first_name, reservation.guest_last_name, reservation.price),
            ("Kamil", "Murtazaoglu", Decimal("150.00")),
        )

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
            f'{reverse("reservation_create")}?room={self.room.pk}',
            {
                "guest_first_name": "Mina",
                "guest_last_name": "Kaya",
                "agency": "Atlas & Tur",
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
        self.assertEqual(reservation.agency, "Atlas & Tur")
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))

        dashboard = self.client.get(reverse("rooms"))
        self.assertContains(dashboard, "100A")
        self.assertContains(dashboard, "Mina Kaya")
        self.assertContains(dashboard, '<span class="room-document-agency">Acente: Atlas &amp; Tur</span>')
        self.assertContains(self.client.get(reverse("reservation_screen", args=[reservation.pk])), '<option value="Atlas &amp; Tur" selected>')
        self.assertContains(self.client.get(reverse("room_folio", args=[reservation.pk])), "<b>Acente</b><span>Atlas &amp; Tur</span>")
        self.assertContains(self.client.get(reverse("reservation_list")), "Mina Kaya")
        self.assertContains(
            self.client.get(reverse("reservation_detail", args=[reservation.pk])),
            "Check-in yap",
        )

    def test_each_guest_row_opens_the_folio_of_its_linked_reservation(self):
        reservation = self.create_reservation()
        first = self.create_saved_guest(reservation, first_name="Mina", last_name="Kaya")
        second = self.create_saved_guest(
            reservation, first_name="Can", last_name="Demir",
            document_number="TEST-DOCUMENT-2",
        )

        response = self.client.get(reverse("reservation_list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["guest_rows"]), 2)
        folio_url = reverse("room_folio", args=[reservation.pk])
        self.assertContains(response, f'data-row-href="{folio_url}"', count=2)
        self.assertContains(response, "Mina Kaya")
        self.assertContains(response, "Can Demir")
        self.assertContains(response, "guest_reservation_rows.js")
        self.assertEqual(first.reservation_id, reservation.pk)
        self.assertEqual(second.reservation_id, reservation.pk)

    def test_check_in_and_check_out_follow_legacy_status_rules(self):
        reservation = self.create_reservation(check_in=self.today)
        response = self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset(self.guest_data()),
        )
        self.assertRedirects(response, reverse("rooms"))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)

        self.room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        self.room.save(update_fields=["housekeeping_status"])
        checkout_url = reverse("check_out", args=[reservation.pk])
        checkout_screen = self.client.get(checkout_url)
        self.assertEqual(checkout_screen.status_code, 200)
        self.assertTemplateUsed(checkout_screen, "hotel/checkout.html")
        self.assertContains(checkout_screen, "Folyo yazdır")
        self.assertContains(checkout_screen, "Fatura yazdır")
        self.assertContains(checkout_screen, "Müşteri")
        self.assertContains(
            self.client.get(reverse("rooms")),
            f'href="{checkout_url}"',
        )

        response = self.client.post(checkout_url)
        self.assertRedirects(response, reverse("rooms"))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        self.assertIsNotNone(reservation.checked_out_at)
        self.assertEqual(reservation.checked_out_on, self.business_date)
        self.room.refresh_from_db()
        self.assertEqual(self.room.housekeeping_status, Room.HousekeepingStatus.DIRTY)
        self.assertIsNotNone(self.room.housekeeping_updated_at)
        detail = self.client.get(reverse("reservation_detail", args=[reservation.pk]))
        self.assertContains(
            detail,
            f'href="{reverse("folio_preview", args=[reservation.pk])}">Folyo Yazdır</a>',
        )
        self.assertNotContains(detail, f'href="{reverse("room_invoice", args=[reservation.pk])}"')
        folio_preview = self.client.get(reverse("folio_preview", args=[reservation.pk]))
        self.assertEqual(folio_preview.status_code, 200)
        self.assertContains(folio_preview, "data-print-folio")
        self.assertContains(
            self.client.get(reverse("rooms")),
            f'class="room-card free dirty"\n       href="{reverse("reservation_create")}?room={self.room.pk}"',
        )
        self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset(self.guest_data()),
        )
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        self.assertEqual(reservation.guests.count(), 1)

    def test_checkout_print_choices_route_to_selected_preview(self):
        folio_reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        folio_response = self.client.post(
            reverse("check_out", args=[folio_reservation.pk]),
            {"print_folio": "1"},
        )
        self.assertRedirects(
            folio_response,
            f'{reverse("folio_preview", args=[folio_reservation.pk])}?print=1',
        )

        invoice_reservation = self.create_reservation(
            reservation_id="1001",
            status=Reservation.Status.CHECKED_IN,
        )
        invoice_response = self.client.post(
            reverse("check_out", args=[invoice_reservation.pk]),
            {"print_invoice": "1"},
        )
        self.assertRedirects(
            invoice_response,
            f'{reverse("room_invoice", args=[invoice_reservation.pk])}?print=1',
        )

        both_reservation = self.create_reservation(
            reservation_id="1002",
            status=Reservation.Status.CHECKED_IN,
        )
        both_response = self.client.post(
            reverse("check_out", args=[both_reservation.pk]),
            {"print_folio": "1", "print_invoice": "1"},
        )
        self.assertEqual(both_response.status_code, 200)
        self.assertTemplateUsed(both_response, "hotel/checkout_print_options.html")
        self.assertContains(both_response, reverse("folio_preview", args=[both_reservation.pk]))
        self.assertContains(both_response, reverse("room_invoice", args=[both_reservation.pk]))

    def test_checkin_cancel_restores_null_status_room_plan_and_plan_only_room_assignment(self):
        reservation = self.create_reservation(
            room=None,
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=self.business_date,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=1),
        )
        plan = reservation.room_plans.order_by("position").first()
        self.assertIsNotNone(plan)
        plan.room = self.room
        plan.check_in = self.business_date
        plan.check_out = self.business_date + timedelta(days=1)
        plan.status = None
        plan.planned_guest_count = 1
        plan.save(update_fields=["room", "check_in", "check_out", "status", "planned_guest_count"])
        self.create_saved_guest(
            reservation, room=self.room, room_plan=plan,
            first_name="Hamad", last_name="Akram",
        )

        response = self.client.post(
            reverse("cancel_room_check_in", args=[reservation.pk]),
            {"return_to": "rooms"},
        )

        self.assertRedirects(response, reverse("rooms"))
        reservation.refresh_from_db()
        plan.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertEqual(plan.status, Reservation.Status.RESERVED)
        self.assertIsNone(plan.checked_in_on)
        self.assertIsNone(reservation.checked_in_on)
        self.assertEqual(reservation.guests.count(), 0)

        dashboard = self.client.get(reverse("rooms"))
        self.assertEqual(dashboard.status_code, 200)
        room_card = next(
            card for card in dashboard.context["room_cards"]
            if card["room"].pk == self.room.pk
        )
        self.assertEqual(room_card["reservation"].pk, reservation.pk)
        self.assertEqual(room_card["room_status"], Reservation.Status.RESERVED)
        self.assertTrue(room_card["reserved"])

    def test_room_check_in_cancel_returns_room_to_reservation(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, guest_count=2,
            checked_in_on=self.business_date,
        )
        self.create_saved_guest(reservation, first_name="Deniz")
        self.create_saved_guest(reservation, first_name="Mina")

        response = self.client.post(
            reverse("cancel_room_check_in", args=[reservation.pk]),
            {"return_to": "rooms"},
        )

        self.assertRedirects(response, reverse("rooms"))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertIsNone(reservation.checked_in_on)
        self.assertEqual(reservation.guests.count(), 0)
        rooms = self.client.get(reverse("rooms"))
        self.assertContains(
            rooms,
            f'class="room-card reserved dirty"\n       href="{reverse("room_folio", args=[reservation.pk])}"',
        )
        self.assertEqual(
            len(self.client.get(reverse("check_in", args=[reservation.pk])).context["formset"].forms),
            2,
        )
        folio = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertContains(folio, "Check-in İptal")
        self.assertNotContains(folio, "Kişi Checkin İptal")

    def test_folio_checkin_cancel_is_a_single_direct_button(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            guest_count=1,
            checked_in_on=self.business_date,
        )
        response = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="folio-checkin-cancel"')
        self.assertNotContains(response, 'summary class="folio-checkin-cancel"')
        self.assertContains(response, 'type="submit">');


    def test_room_check_in_cancellation_rejects_old_unknown_or_paid_single_room_stays(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, guest_count=2,
            checked_in_on=day,
        )
        self.create_saved_guest(reservation, first_name="Deniz")
        self.create_saved_guest(reservation, first_name="Mina")
        cases = [
            (day - timedelta(days=1), False, "yalnızca giriş yapılan gün"),
            (None, False, "Check-in işlem tarihi bilinmediği"),
            (day, True, "Ödemesi bulunan rezervasyonun"),
        ]
        for check_in_date, paid, reason in cases:
            with self.subTest(check_in_date=check_in_date, paid=paid):
                reservation.checked_in_on = check_in_date
                reservation.save(update_fields=["checked_in_on"])
                if paid:
                    self.create_payment(reservation)
                folio = self.client.get(reverse("room_folio", args=[reservation.pk]))
                self.assertContains(folio, reason, count=1)
                self.assertContains(self.client.get(reverse("rooms")), reason)
                response = self.client.post(
                    reverse("cancel_room_check_in", args=[reservation.pk]), follow=True,
                )
                self.assertContains(response, reason)
                reservation.refresh_from_db()
                self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
                self.assertEqual(reservation.guests.count(), 2)

    def test_room_plan_check_in_cancel_preserves_sibling_and_master_financial_movements(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        day = self.business_date
        reservation.status = Reservation.Status.CHECKED_IN
        # Room-plan cancellation must use each room's own check-in date;
        # the aggregate reservation date may be unset for independent stays.
        reservation.checked_in_on = None
        reservation.save(update_fields=["status", "checked_in_on"])
        for plan in plans:
            plan.status = Reservation.Status.CHECKED_IN
            plan.checked_in_on = day
            plan.save(update_fields=["status", "checked_in_on"])

        guest_204 = self.create_saved_guest(reservation, first_name="Guest204")
        guest_204.room = room_204
        guest_204.room_plan = plans[0]
        guest_204.save(update_fields=["room", "room_plan"])
        guest_205 = self.create_saved_guest(reservation, first_name="Guest205")
        guest_205.room = room_205
        guest_205.room_plan = plans[1]
        guest_205.save(update_fields=["room", "room_plan"])

        rooms_before = self.client.get(reverse("rooms"))
        self.assertContains(
            rooms_before,
            reverse("cancel_room_plan_check_in", args=[reservation.pk, plans[0].pk]),
        )
        self.assertContains(
            rooms_before,
            reverse("cancel_room_plan_check_in", args=[reservation.pk, plans[1].pk]),
        )

        master = ReservationFolio.objects.get(
            reservation=reservation, kind=ReservationFolio.Kind.MASTER,
        )
        payment = self.create_payment(reservation, amount="425.00")
        transfer = FolioMovementTransfer.objects.create(
            master_folio=master, source_room_plan=plans[0], payment=payment,
            amount_try="-425.00", created_by=self.user,
        )
        before_transfer = (
            transfer.pk, Decimal(transfer.amount_try), transfer.payment_id,
            transfer.source_room_plan_id, transfer.master_folio_id,
        )

        response = self.client.post(
            reverse("cancel_room_plan_check_in", args=[reservation.pk, plans[0].pk]),
        )
        self.assertRedirects(response, reverse("rooms"))

        plans[0].refresh_from_db()
        plans[1].refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(plans[0].status, Reservation.Status.RESERVED)
        self.assertIsNone(plans[0].checked_in_on)
        self.assertEqual(plans[1].status, Reservation.Status.CHECKED_IN)
        self.assertEqual(plans[1].checked_in_on, day)
        self.assertFalse(reservation.guests.filter(pk=guest_204.pk).exists())
        self.assertTrue(reservation.guests.filter(pk=guest_205.pk).exists())
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)

        payment.refresh_from_db()
        transfer.refresh_from_db()
        self.assertEqual(reservation.payments.count(), 1)
        self.assertEqual(payment.total_try, Decimal("425.00"))
        self.assertEqual(
            (transfer.pk, transfer.amount_try, transfer.payment_id,
             transfer.source_room_plan_id, transfer.master_folio_id),
            before_transfer,
        )
        self.assertTrue(master.is_open)

        rooms_page = self.client.get(reverse("rooms"))
        self.assertContains(
            rooms_page,
            reverse("cancel_room_plan_check_in", args=[reservation.pk, plans[1].pk]),
        )
        self.assertNotContains(
            rooms_page,
            reverse("cancel_room_plan_check_in", args=[reservation.pk, plans[0].pk]),
        )

    def test_check_in_records_business_day_not_planned_arrival(self):
        reservation = self.create_reservation(check_in=self.today + timedelta(days=2))
        self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset(self.guest_data()),
        )
        reservation.refresh_from_db()
        self.assertEqual(reservation.checked_in_on, self.business_date)
        response = self.client.post(reverse("cancel_room_check_in", args=[reservation.pk]))
        self.assertRedirects(response, reverse("room_folio", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)

    def test_guests_dashboard_row_opens_linked_reservation_folio_on_single_click(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        guest = self.create_saved_guest(reservation, first_name="Mina", last_name="Kaya")

        response = self.client.get(reverse("guests_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'data-detail-url="{reverse("room_folio", args=[reservation.pk])}"',
        )
        self.assertNotContains(
            response,
            f'data-detail-url="{reverse("folio_guest", args=[reservation.pk, guest.pk])}"',
        )

    def test_guests_dashboard_uses_one_live_search_and_removes_filter_controls(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        self.create_saved_guest(reservation, first_name="Mina", last_name="Kaya")

        response = self.client.get(reverse("guests_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-guest-live-search')
        self.assertContains(response, 'data-search=')
        self.assertNotContains(response, 'name="group"')
        self.assertNotContains(response, 'name="country"')
        self.assertNotContains(response, 'name="status"')
        self.assertNotContains(response, 'data-column-filter')
        self.assertNotContains(response, 'guest-search-button')
        self.assertNotContains(response, 'guest-clear-button')
        self.assertNotContains(response, 'guest-new-button')
        self.assertNotContains(response, 'guest-page-size')

    def test_guests_dashboard_renders_all_checked_in_guests_without_pagination(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        self.create_saved_guest(reservation, first_name="Mina", last_name="Kaya")
        self.create_saved_guest(reservation, first_name="Deniz", last_name="Yilmaz")

        response = self.client.get(reverse("guests_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mina")
        self.assertContains(response, "Deniz")
        self.assertEqual(response.context["total_guests"], 2)
        self.assertNotContains(response, 'name="page_size"')
        self.assertNotContains(response, 'class="guest-page-size"')

    def test_check_in_validates_entered_guest_details_and_turkish_identity(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        self.assertContains(self.client.get(url), "Misafir bilgileri")

        response = self.client.post(url, self.guest_formset(self.guest_data(
            nationality="TC", turkish_identity_number="123",
        )))
        self.assertContains(response, "11 haneli T.C. kimlik numarası girin.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertFalse(reservation.guests.exists())

        self.client.post(url, {})
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)

    def test_checked_out_guest_dates_remain_readable_in_customer_table(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=self.business_date - timedelta(days=2),
            check_out=self.business_date,
        )
        guest = self.create_saved_guest(
            reservation,
            room=self.room,
            check_in_date=self.business_date - timedelta(days=2),
            check_out_date=self.business_date,
            checked_out_at=timezone.now(),
        )
        response = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        row_start = html.index('class="guest-checked-out"')
        row_end = html.index("</tr>", row_start)
        row_html = html[row_start:row_end]
        self.assertIn("guest-history-date", row_html)
        self.assertIn((self.business_date - timedelta(days=2)).strftime("%d.%m.%Y"), row_html)
        self.assertIn(self.business_date.strftime("%d.%m.%Y"), row_html)
        self.assertNotIn('type="date" data-guest-field="check_out_date"', row_html)
        self.assertEqual(guest.check_out_date, self.business_date)

    def test_customer_birth_date_defaults_to_today_and_preserves_existing_profile_date(self):
        new_form = CustomerForm()
        self.assertEqual(new_form.initial["birth_date"], timezone.localdate())

        old_birth_date = date(1990, 1, 1)
        customer = Customer.objects.create(
            first_name="HAMAD", last_name="AKRAM", birth_date=old_birth_date,
        )
        existing_form = CustomerForm(instance=customer)
        self.assertEqual(existing_form.initial["birth_date"], old_birth_date)

    def test_customer_entry_saves_profile_and_validates_details(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        url = reverse("customer_entry", args=[reservation.pk]) + "?return_to=reservation"
        page = self.client.get(url)
        self.assertContains(page, 'value="standard" selected')
        self.assertContains(page, 'value="Pasaport" selected')
        self.assertIn("autofocus", page.context["form"]["last_name"].field.widget.attrs)
        data = {
            **self.guest_data(residence_address="", birthplace=""),
            "credit_type": "standard", "discount_percent": "0",
        }
        response = self.client.post(url, {**data, "nationality": "TC", "turkish_identity_number": "123"})
        self.assertContains(response, "11 haneli T.C. kimlik numarası girin.")
        self.assertFalse(Customer.objects.exists())
        response = self.client.post(url, {**data, "registry_province": "Adana", "registry_district": "Kadıköy"})
        self.assertTrue(response.context["form"].has_error("registry_district"))
        self.assertFalse(Customer.objects.exists())
        response = self.client.post(url, {
            **data, "birth_date": "01.01.1990", "wedding_date": "12.05.2020",
            "registry_province": "Adana", "registry_district": "Ceyhan",
        })
        self.assertRedirects(
            response,
            f'{reverse("reservation_screen", args=[reservation.pk])}?tab=customers',
        )
        guest = reservation.guests.get()
        self.assertEqual(guest.customer.first_name, "Ada")
        self.assertEqual(guest.registry_district, "Ceyhan")
        self.assertEqual(guest.birth_date, date(1990, 1, 1))
        self.assertEqual(guest.customer.wedding_date, date(2020, 5, 12))
        self.assertEqual(guest.residence_address, "")
        self.assertEqual(guest.birthplace, "")
        self.assertEqual(guest.check_in_date, current_business_day().date)

        reservation_screen = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(reservation_screen, guest.first_name)
        self.assertContains(reservation_screen, guest.check_in_date.strftime("%d.%m.%Y"))
        folio_screen = self.client.get(reverse("room_folio", args=[reservation.pk]))
        self.assertContains(folio_screen, guest.first_name)
        self.assertContains(folio_screen, guest.check_in_date.strftime("%d.%m.%Y"))

    def test_customer_photo_is_saved_replaced_and_requires_login(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        url = reverse("customer_entry", args=[reservation.pk])
        page = self.client.get(url)
        self.assertContains(page, 'enctype="multipart/form-data"')
        self.assertContains(page, 'capture="user"')
        data = {**self.guest_data(), "credit_type": "standard", "discount_percent": "0"}
        image_bytes = BytesIO()
        Image.new("RGB", (4, 4), "red").save(image_bytes, format="JPEG")
        original = image_bytes.getvalue()
        response = self.client.post(url, {
            **data, "photo_upload": SimpleUploadedFile("guest.jpg", original, content_type="image/jpeg"),
        })
        self.assertRedirects(response, reverse("room_folio", args=[reservation.pk]))
        guest = reservation.guests.get()
        photo_url = reverse("customer_photo", args=[guest.customer_id])
        image_response = self.client.get(photo_url)
        self.assertEqual(image_response.content, original)
        self.assertEqual(image_response["Content-Type"], "image/jpeg")
        self.assertIn("no-store", image_response["Cache-Control"])
        self.assertContains(self.client.get(reverse("folio_guest", args=[reservation.pk, guest.pk])), photo_url)

        edit_url = reverse("folio_guest", args=[reservation.pk, guest.pk])
        bad_photo = SimpleUploadedFile("fake.jpg", b"not an image", content_type="image/jpeg")
        self.assertContains(self.client.post(edit_url, {**data, "photo_upload": bad_photo}), "Geçerli bir fotoğraf seçin.")
        self.assertEqual(self.client.get(photo_url).content, original)

        replacement_bytes = BytesIO()
        Image.new("RGB", (4, 4), "blue").save(replacement_bytes, format="PNG")
        self.assertRedirects(self.client.post(edit_url, {
            **data, "photo_upload": SimpleUploadedFile("new.png", replacement_bytes.getvalue()),
        }), reverse("room_folio", args=[reservation.pk]))
        self.assertEqual(CustomerPhoto.objects.filter(customer=guest.customer).count(), 1)
        self.assertEqual(self.client.get(photo_url).content, replacement_bytes.getvalue())
        self.assertRedirects(self.client.post(edit_url, data), reverse("room_folio", args=[reservation.pk]))
        self.assertEqual(self.client.get(photo_url).content, replacement_bytes.getvalue())
        self.client.logout()
        self.assertRedirects(self.client.get(photo_url), f"{reverse('login')}?next={photo_url}")

    def test_customer_photo_rejects_oversized_upload(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        url = reverse("customer_entry", args=[reservation.pk])
        response = self.client.post(url, {
            **self.guest_data(), "credit_type": "standard", "discount_percent": "0",
            "photo_upload": SimpleUploadedFile("large.jpg", b"x" * (10 * 1024 * 1024 + 1)),
        })
        self.assertContains(response, "Fotoğraf en fazla 10 MB olabilir.")
        self.assertFalse(reservation.guests.exists())
        self.assertFalse(CustomerPhoto.objects.exists())

    def test_existing_customer_keeps_old_stay_and_cannot_be_added_twice(self):
        old_reservation = self.create_reservation(reservation_id="old", status=Reservation.Status.CHECKED_OUT)
        reservation = self.create_reservation(reservation_id="new", status=Reservation.Status.CHECKED_IN)
        customer = Customer.objects.create(**{
            **self.guest_data(), "birth_date": date(1990, 1, 1),
        })
        old_guest = self.create_saved_guest(old_reservation, customer=customer)
        url = reverse("customer_entry", args=[reservation.pk])
        data = {
            **self.guest_data(first_name="Yeni"), "customer": str(customer.pk),
            "credit_type": "standard", "discount_percent": "0",
        }
        self.assertRedirects(self.client.post(url, data), reverse("room_folio", args=[reservation.pk]))
        old_guest.refresh_from_db()
        self.assertEqual(old_guest.first_name, "Ada")
        self.assertEqual(reservation.guests.get().customer_id, customer.pk)
        self.assertContains(self.client.post(url, data), "Bu misafir bu konaklamaya zaten eklenmiş.")
        self.assertEqual(reservation.guests.count(), 1)

    def test_customer_search_shows_historical_rooms_and_requires_login(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_OUT)
        customer = Customer.objects.create(first_name="Ada", last_name="Yilmaz")
        self.create_saved_guest(reservation, customer=customer, room=self.room)
        response = self.client.get(reverse("customer_search"))
        self.assertContains(response, 'data-rooms="100A"')
        self.assertContains(response, reservation.reservation_id)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("customer_search")).status_code, 302)
        self.assertEqual(self.client.get(reverse("customer_entry", args=[reservation.pk])).status_code, 302)

    def test_customer_search_new_creates_independent_profile(self):
        search = self.client.get(reverse("customer_search"))
        self.assertContains(search, f'href="{reverse("customer_create")}"')
        url = reverse("customer_create")
        self.assertContains(self.client.get(url), "Müşteri Ekranı")
        data = {**self.guest_data(), "credit_type": "standard", "discount_percent": "0"}
        self.assertRedirects(self.client.post(url, data), reverse("customer_search"))
        customer = Customer.objects.get(first_name="Ada")
        self.assertFalse(customer.stays.exists())
        self.assertContains(self.client.get(reverse("customer_search")), f'{url}?customer={customer.pk}')

    def test_editing_independent_profile_preserves_stay_snapshot(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_OUT)
        customer = Customer.objects.create(**{
            **self.guest_data(), "birth_date": date(1990, 1, 1),
        })
        guest = self.create_saved_guest(reservation, customer=customer, room=self.room)
        data = {
            **self.guest_data(first_name="Yeni"), "customer": str(customer.pk),
            "credit_type": "standard", "discount_percent": "0",
        }
        self.assertRedirects(self.client.post(reverse("customer_create"), data), reverse("customer_search"))
        customer.refresh_from_db()
        guest.refresh_from_db()
        self.assertEqual(customer.first_name, "Yeni")
        self.assertEqual(guest.first_name, "Ada")

    def test_existing_check_in_creates_customer_profile(self):
        reservation = self.create_reservation()
        self.client.post(reverse("check_in", args=[reservation.pk]), self.guest_formset(self.guest_data()))
        guest = reservation.guests.get()
        self.assertEqual(guest.customer.first_name, guest.first_name)
        self.assertEqual(guest.room_id, self.room.pk)

    def test_multi_room_customer_requires_one_assigned_room(self):
        second_room = Room.objects.exclude(pk=self.room.pk).first()
        other_room = Room.objects.exclude(pk__in=[self.room.pk, second_room.pk]).first()
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN, room_count=2)
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        url = reverse("customer_entry", args=[reservation.pk])
        data = {**self.guest_data(), "credit_type": "standard", "discount_percent": "0"}
        self.assertTrue(self.client.post(url, data).context["form"].has_error("stay_room"))
        self.assertTrue(self.client.post(url, {**data, "stay_room": other_room.pk}).context["form"].has_error("stay_room"))
        self.assertRedirects(
            self.client.post(url, {**data, "stay_room": second_room.pk}),
            reverse("room_folio", args=[reservation.pk]),
        )
        guest = reservation.guests.get()
        self.assertEqual(guest.room, second_room)
        response = self.client.get(reverse("customer_search"))
        self.assertContains(response, f'data-rooms="{second_room.number}"')
        self.assertNotContains(response, f'data-rooms="{self.room.number}"')

    def test_multi_room_check_in_requires_guest_room(self):
        second_room = Room.objects.exclude(pk=self.room.pk).first()
        reservation = self.create_reservation(room_count=2)
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=second_room)
        url = reverse("check_in", args=[reservation.pk])
        response = self.client.post(url, self.guest_formset(self.guest_data()))
        self.assertTrue(response.context["formset"].forms[0].has_error("stay_room"))
        self.assertFalse(reservation.guests.exists())
        response = self.client.post(url, self.guest_formset(self.guest_data(stay_room=str(second_room.pk))))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(reservation.guests.get().room, second_room)

    def test_checkin_uses_one_prefilled_holder_and_one_blank_slot_when_single_room_plan_is_reserved(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=self.business_date,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=1),
            guest_first_name="Kamil",
            guest_last_name="Murtazaoglu",
            guest_count=2,
        )
        plan = reservation.room_plans.order_by("position").first()
        self.assertIsNotNone(plan)
        plan.status = Reservation.Status.RESERVED
        plan.checked_in_on = None
        plan.checked_out_on = None
        plan.checked_out_at = None
        plan.save(update_fields=["status", "checked_in_on", "checked_out_on", "checked_out_at"])

        url = reverse("check_in", args=[reservation.pk])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        formset = page.context["formset"]
        self.assertEqual(len(formset.forms), 2)
        self.assertEqual(formset.forms[0].initial["first_name"], "KAMIL")
        self.assertEqual(formset.forms[0].initial["last_name"], "MURTAZAOGLU")
        self.assertFalse(formset.forms[1].initial.get("first_name"))
        self.assertFalse(formset.forms[1].initial.get("last_name"))

        response = self.client.post(
            f"{url}?modal=1",
            self.guest_formset({}, {}, initial_forms=1),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "otelsys-checkin-close")
        self.assertFalse(reservation.guests.exists())
        plan.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(plan.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(plan.checked_in_on, self.business_date)
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)

    def test_check_in_without_guest_information_can_be_completed_later(self):
        reservation = self.create_reservation(
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=1),
            guest_count=1,
        )
        url = reverse("check_in", args=[reservation.pk])
        page = self.client.get(url)
        self.assertNotContains(page, 'value="check_in_without_guests"')
        self.assertContains(page, "Kaydet ve check-in yap")
        response = self.client.post(
            url, self.guest_formset({"first_name": "Ada", "last_name": "Yilmaz"}, initial_forms=1),
            follow=True,
        )
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertContains(response, "Misafir bilgilerini daha sonra ekleyin.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.guest_count, 1)
        self.assertFalse(reservation.guests.exists())
        self.assertContains(self.client.get(reverse("night_audit")), "MÜŞTERİ · 1")

        response = self.client.post(url, self.guest_formset(self.guest_data()))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        self.assertEqual(reservation.guests.count(), 1)
        self.assertNotContains(self.client.get(reverse("night_audit")), "MÜŞTERİ · 1")
        self.client.post(reverse("check_out", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)

    def test_check_in_without_guest_information_rejects_occupied_room(self):
        self.create_reservation(status=Reservation.Status.CHECKED_IN)
        reservation = self.create_reservation(reservation_id="1001")
        response = self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset({"first_name": "Ada", "last_name": "Yilmaz"}, initial_forms=1),
            follow=True,
        )
        self.assertContains(response, "Bu odada halen konaklayan bir rezervasyon var.")
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertFalse(reservation.guests.exists())

    def test_check_in_with_cleared_prefilled_names_and_empty_forms(self):
        reservation = self.create_reservation(guest_count=2)
        response = self.client.post(
            reverse("check_in", args=[reservation.pk]),
            self.guest_formset({}, {}, initial_forms=1),
        )
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertFalse(reservation.guests.exists())

    def test_check_in_allows_optional_address_birthplace_and_registry(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        guest_data = self.guest_data(
            nationality="TC", turkish_identity_number="12345678901",
            residence_address="", birthplace="", registry_province="", registry_district="",
        )
        response = self.client.post(url, self.guest_formset(guest_data))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        guest = reservation.guests.get()
        self.assertEqual(
            (guest.residence_address, guest.birthplace, guest.registry_province, guest.registry_district),
            ("", "", "", ""),
        )

    def test_multiple_guests_at_check_in_and_add_guest_later(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        response = self.client.post(url, self.guest_formset(
            self.guest_data(),
            self.guest_data(first_name="Deniz", nationality="TC",
                            turkish_identity_number="12345678901",
                            registry_province="Ankara", registry_district="Çankaya"),
        ))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.guests.count(), 2)
        self.assertEqual(reservation.guests.get(first_name="Deniz").citizenship, Guest.Citizenship.TURKISH)
        self.assertEqual(reservation.guests.get(first_name="Ada").citizenship, Guest.Citizenship.FOREIGN)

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

    def test_check_in_nationality_is_country_selector_and_rejects_invalid_country(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        response = self.client.get(url)
        self.assertContains(response, "TC — Türkiye")
        self.assertContains(response, "DEU — Almanya")
        self.assertNotContains(response, "Vatandaşlık durumu")
        response = self.client.post(url, self.guest_formset(self.guest_data(nationality="INVALID")))
        self.assertEqual(response.status_code, 200)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertFalse(reservation.guests.exists())

    def test_guest_selection_fields_display_options_and_save_selected_values(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        response = self.client.get(url)
        form = response.context["formset"].forms[0]
        for field, options in {
            "document_type": ["Avrupa Birliği Kimliği", "Diğer", "Ehliyet", "Nüfus Hüviyet Cüzdanı", "Pasaport"],
            "title": ["Bay", "Bayan", "Mr.", "Mrs."],
            "marital_status": ["Bekar", "Evli"],
            "gender": ["Erkek", "Kadın"],
        }.items():
            with self.subTest(field=field):
                self.assertEqual([value for value, label in form.fields[field].choices], [""] + options)
                self.assertContains(response, f'<select name="form-0-{field}"')

        response = self.client.post(url, self.guest_formset(self.guest_data(
            document_type="Avrupa Birliği Kimliği", title="Mrs.", marital_status="Evli", gender="Kadın",
        )))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        guest = reservation.guests.get()
        self.assertEqual(
            (guest.document_type, guest.title, guest.marital_status, guest.gender),
            ("Avrupa Birliği Kimliği", "Mrs.", "Evli", "Kadın"),
        )

    def test_guest_selection_fields_reject_invalid_values(self):
        reservation = self.create_reservation()
        url = reverse("check_in", args=[reservation.pk])
        for field in ("document_type", "title", "marital_status", "gender"):
            with self.subTest(field=field):
                response = self.client.post(
                    url, self.guest_formset(self.guest_data(**{field: "geçersiz"})),
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["formset"].forms[0].errors)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertFalse(reservation.guests.exists())

    def test_check_in_opens_one_form_per_person_but_accepts_one_guest(self):
        reservation = self.create_reservation(guest_count=3)
        url = reverse("check_in", args=[reservation.pk])
        response = self.client.get(url)
        self.assertEqual(len(response.context["formset"].forms), 3)
        self.assertContains(response, "Misafir 3")

        response = self.client.post(url, self.guest_formset(
            self.guest_data(), {}, {}, initial_forms=1,
        ))
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(reservation.guests.count(), 1)
        self.assertEqual(len(self.client.get(url).context["formset"].forms), 2)

    def test_check_in_rejects_an_occupied_room(self):
        self.create_reservation(status=Reservation.Status.CHECKED_IN)
        reservation = self.create_reservation(reservation_id="1001")
        response = self.client.post(
            reverse("check_in", args=[reservation.pk]), self.guest_formset(self.guest_data()),
        )
        self.assertRedirects(response, reverse("reservation_detail", args=[reservation.pk]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertFalse(reservation.guests.exists())

    def create_204_205_group_check_in(self):
        room_204 = Room.objects.get(number="204")
        room_205 = Room.objects.get(number="205")
        for room in (room_204, room_205):
            room.housekeeping_status = Room.HousekeepingStatus.CLEAN
            room.save(update_fields=["housekeeping_status"])

        reservation = self.create_reservation(
            reservation_id="204205",
            room=room_204,
            room_type=room_204.room_type,
            room_count=2,
            guest_count=2,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=1),
        )
        plans = list(reservation.room_plans.order_by("position"))
        self.assertEqual(len(plans), 2)
        plans[0].room = room_204
        plans[0].save(update_fields=["room"])
        plans[1].room = room_205
        plans[1].save(update_fields=["room"])
        ReservationAdditionalRoom.objects.create(reservation=reservation, room=room_205)
        return reservation, room_204, room_205, plans

    def test_new_group_check_in_lists_204_and_205_as_separate_room_plans(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        response = self.client.get(reverse("group_check_in"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "204")
        self.assertContains(response, "205")
        self.assertContains(response, f'name="room_plan" value="{plans[0].pk}"')
        self.assertContains(response, f'name="room_plan" value="{plans[1].pk}"')

    def test_new_group_check_in_checks_in_both_clean_selected_rooms(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        response = self.client.post(
            reverse("group_check_in"),
            {"room_plan": [str(plans[0].pk), str(plans[1].pk)]},
        )
        self.assertRedirects(response, reverse("rooms"))
        for plan in plans:
            plan.refresh_from_db()
            self.assertEqual(plan.status, Reservation.Status.CHECKED_IN)
            self.assertEqual(plan.checked_in_on, self.business_date)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)

    def test_new_group_check_in_is_atomic_when_205_is_dirty(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        room_205.housekeeping_status = Room.HousekeepingStatus.DIRTY
        room_205.save(update_fields=["housekeeping_status"])

        response = self.client.post(
            reverse("group_check_in"),
            {"room_plan": [str(plans[0].pk), str(plans[1].pk)]},
            follow=True,
        )
        self.assertContains(response, "ODALAR CHECK-IN İÇİN HAZIR DEĞİL!")
        self.assertContains(response, 'class="message warning"')
        self.assertContains(response, "205")
        self.assertContains(response, "Hiçbir odaya check-in yapılmadı.")
        for plan in plans:
            plan.refresh_from_db()
            self.assertEqual(plan.effective_status, Reservation.Status.RESERVED)
            self.assertIsNone(plan.checked_in_on)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)

    def test_new_group_check_in_is_atomic_when_204_is_dirty(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        room_204.housekeeping_status = Room.HousekeepingStatus.DIRTY
        room_204.save(update_fields=["housekeeping_status"])

        response = self.client.post(
            reverse("group_check_in"),
            {"room_plan": [str(plans[0].pk), str(plans[1].pk)]},
            follow=True,
        )
        self.assertContains(response, "ODALAR CHECK-IN İÇİN HAZIR DEĞİL!")
        self.assertContains(response, 'class="message warning"')
        self.assertContains(response, "204")
        for plan in plans:
            plan.refresh_from_db()
            self.assertEqual(plan.effective_status, Reservation.Status.RESERVED)
            self.assertIsNone(plan.checked_in_on)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)

    def test_new_group_check_in_leaves_unselected_205_reserved(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        response = self.client.post(
            reverse("group_check_in"), {"room_plan": [str(plans[0].pk)]},
        )
        self.assertRedirects(response, reverse("rooms"))
        plans[0].refresh_from_db()
        plans[1].refresh_from_db()
        self.assertEqual(plans[0].status, Reservation.Status.CHECKED_IN)
        self.assertEqual(plans[1].status, Reservation.Status.RESERVED)
        self.assertIsNone(plans[1].checked_in_on)
        reservation.refresh_from_db()
        # Reservation status is the aggregate: any checked-in room makes the
        # parent checked-in, while the unselected room remains reserved.
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)

    def test_group_check_in_of_205_marks_master_reservation_checked_in(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        response = self.client.post(
            reverse("group_check_in"), {"room_plan": [str(plans[1].pk)]},
        )
        self.assertRedirects(response, reverse("rooms"))
        plans[0].refresh_from_db()
        plans[1].refresh_from_db()
        reservation.refresh_from_db()
        master = reservation.folios.get(kind=ReservationFolio.Kind.MASTER)

        # MASTER check-in is represented by the reservation aggregate status;
        # the financial folio itself remains open and room 204 stays reserved.
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertTrue(master.is_open)
        self.assertEqual(plans[0].status, Reservation.Status.RESERVED)
        self.assertEqual(plans[1].status, Reservation.Status.CHECKED_IN)

    def test_group_check_in_blocked_by_dirty_room_does_not_check_in_master(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        room_205.housekeeping_status = Room.HousekeepingStatus.DIRTY
        room_205.save(update_fields=["housekeeping_status"])

        response = self.client.post(
            reverse("group_check_in"),
            {"room_plan": [str(plans[0].pk), str(plans[1].pk)]},
            follow=True,
        )
        self.assertContains(response, "ODALAR CHECK-IN İÇİN HAZIR DEĞİL!")
        reservation.refresh_from_db()
        master = reservation.folios.get(kind=ReservationFolio.Kind.MASTER)
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertTrue(master.is_open)
        for plan in plans:
            plan.refresh_from_db()
            self.assertEqual(plan.effective_status, Reservation.Status.RESERVED)
            self.assertIsNone(plan.checked_in_on)

    def test_new_group_check_in_rejects_empty_selection_without_changes(self):
        reservation, room_204, room_205, plans = self.create_204_205_group_check_in()
        response = self.client.post(reverse("group_check_in"), {}, follow=True)
        self.assertContains(response, "en az bir geçerli oda seçin")
        for plan in plans:
            plan.refresh_from_db()
            self.assertEqual(plan.effective_status, Reservation.Status.RESERVED)
            self.assertIsNone(plan.checked_in_on)

    def test_room_actions_match_reservation_status(self):
        reservation = self.create_reservation()
        response = self.client.get(reverse("rooms"))
        self.assertContains(response, "Hızlı Check-in")
        self.assertContains(response, reverse("check_in", args=[reservation.pk]))
        self.assertContains(response, "Walk-in (rezervasyon oluştur)")
        self.assertContains(response, 'data-room-selection-status role="status"')
        self.assertContains(response, "Grup Check-in")
        self.assertContains(response, reverse("group_check_in"))

    def test_checked_in_room_card_opens_its_own_folio_not_reservation_editor(self):
        reservation = self.create_reservation(status=Reservation.Status.CHECKED_IN)
        response = self.client.get(reverse("rooms"))
        folio_url = f"{reverse('room_folio', args=[reservation.pk])}?room={reservation.room.pk}"
        self.assertContains(response, f'data-folio-url="{folio_url}"')

    def test_room_card_marks_only_pending_arrivals_today_with_b(self):
        business_day = current_business_day()
        business_day.date = self.today
        business_day.save(update_fields=["date"])
        today_reservation = self.create_reservation(
            check_in=self.today,
            check_out=self.today + timedelta(days=1),
        )
        future_reservation = self.create_reservation(
            reservation_id="1001",
            room=Room.objects.get(number="100B"),
            check_in=self.today + timedelta(days=1),
            check_out=self.today + timedelta(days=2),
        )
        continuing = self.create_reservation(
            reservation_id="continuing",
            room=Room.objects.get(number="100C"),
            status=Reservation.Status.CHECKED_IN,
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=1),
        )
        checked_in_today = self.create_reservation(
            reservation_id="checked-in-today",
            room=Room.objects.get(number="100D"),
            status=Reservation.Status.CHECKED_IN,
            check_in=self.today,
            check_out=self.today + timedelta(days=1),
        )
        departing = self.create_reservation(
            reservation_id="departing",
            room=Room.objects.get(number="101"),
            status=Reservation.Status.CHECKED_IN,
            check_in=self.today - timedelta(days=1),
            check_out=self.today,
        )
        self.create_reservation(
            reservation_id="next-arrival",
            room=departing.room,
            check_in=self.today,
            check_out=self.today + timedelta(days=1),
        )
        cancelled = self.create_reservation(
            reservation_id="cancelled",
            room=Room.objects.get(number="102"),
            status=Reservation.Status.CANCELLED,
            check_in=self.today,
            check_out=self.today + timedelta(days=1),
        )

        response = self.client.get(reverse("rooms"))
        cards = response.content.decode().split('<div class="room-card-wrap"')
        def card_for(reservation):
            return next(card for card in cards if f'data-room-id="{reservation.room_id}"' in card).split("</a>", 1)[0]

        for reservation in (today_reservation, departing):
            self.assertIn('class="room-block-marker" aria-label="Bugün için odaya atanmış rezervasyon var">B</span>', card_for(reservation))
        for reservation in (future_reservation, continuing, checked_in_today, cancelled):
            self.assertNotIn("room-block-marker", card_for(reservation))
        future_card = card_for(future_reservation)
        self.assertIn("room-card free", future_card)
        self.assertNotIn("room-card reserved", future_card)

    def test_only_due_checkout_cards_turn_red_after_business_day_advances(self):
        due = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=self.today - timedelta(days=1),
            check_out=self.today,
        )
        future = self.create_reservation(
            reservation_id="1001",
            room=Room.objects.get(number="100B"),
            status=Reservation.Status.CHECKED_IN,
            check_in=self.today - timedelta(days=1),
            check_out=self.today + timedelta(days=1),
        )
        Room.objects.filter(pk__in=[due.room_id, future.room_id]).update(
            housekeeping_status=Room.HousekeepingStatus.CLEAN,
        )
        business_day = current_business_day()
        business_day.date = self.today - timedelta(days=1)
        business_day.save(update_fields=["date"])

        before_close = self.client.get(reverse("rooms"))
        self.assertContains(before_close, f'class="room-card occupied"\n       href="{reverse("room_folio", args=[due.pk])}"')
        self.assertContains(before_close, f'class="room-card occupied"\n       href="{reverse("room_folio", args=[future.pk])}"')

        business_day.date = self.today
        business_day.save(update_fields=["date"])
        after_close = self.client.get(reverse("rooms"))
        self.assertContains(after_close, f'class="room-card occupied departing"\n       href="{reverse("room_folio", args=[due.pk])}"')
        self.assertContains(after_close, f'class="room-card occupied"\n       href="{reverse("room_folio", args=[future.pk])}"')

    def test_room_hover_details_use_reservation_and_guest_data_only(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN, guest_count=2, children_count=1,
            board="Oda Kahvaltı", agency="Atlas & Tur",
        )
        Guest.objects.create(
            reservation=reservation, first_name="Deniz", last_name="Test",
            citizenship=Guest.Citizenship.FOREIGN, birth_date="1990-01-01",
        )
        Guest.objects.create(
            reservation=reservation, first_name="Mina", last_name="Kaya",
            citizenship=Guest.Citizenship.FOREIGN, birth_date="1990-01-01",
        )
        free_room = Room.objects.get(number="100B")
        response = self.client.get(reverse("rooms"))
        cards = response.content.decode().split('<div class="room-card-wrap"')
        occupied = next(card for card in cards if f'id="room-info-{self.room.pk}"' in card)
        free = next(card for card in cards if f'aria-label="{free_room.number} numaralı oda işlemleri"' in card)
        self.assertIn("Acente/Firma: Atlas &amp; Tur", occupied)
        self.assertIn(f'Rezervasyon No: {reservation.reservation_id}', occupied)
        self.assertIn("Rez. Grup Adı: Ada Yilmaz", occupied)
        self.assertIn("Rezervasyon sahibi: Ada Yilmaz", occupied)
        self.assertIn("Kişi Adet: 2 · Çocuk: 1", occupied)
        self.assertIn(f"Giriş Tarihi: {reservation.check_in:%d.%m.%Y}", occupied)
        self.assertIn(f"Çıkış Tarihi: {reservation.check_out:%d.%m.%Y}", occupied)
        self.assertIn('<div class="room-info-guest-list">', occupied)
        self.assertIn('<span class="room-info-guest-list-label">Misafir Listesi</span>', occupied)
        self.assertIn("<span>Deniz Test</span>", occupied)
        self.assertIn("<span>Mina Kaya</span>", occupied)
        self.assertNotIn("Deniz Test, Mina Kaya", occupied)
        self.assertIn("Pansiyon Tip: Oda Kahvaltı", occupied)
        tooltip = occupied.split(f'id="room-info-{self.room.pk}"', 1)[1].split("</div>\n    </div>", 1)[0]
        self.assertNotIn("Temizlik:", tooltip)
        self.assertNotIn("Durum:", tooltip)
        card_link = occupied.split("</a>", 1)[0]
        self.assertIn('<span class="room-document-name">Deniz Test</span>', card_link)
        self.assertIn('<span class="room-document-agency">Acente: Atlas &amp; Tur</span>', card_link)
        self.assertNotIn("Ada Yilmaz", card_link)
        self.assertIn(f'<div class="room-card-top"><strong>{reservation.room.number}</strong></div>', card_link)
        self.assertIn(f'aria-label="{reservation.guest_count} kişi">{reservation.guest_count}</span>', card_link)
        self.assertNotIn("Kirli", card_link)
        self.assertNotIn("Temiz", card_link)
        self.assertNotIn("DND", card_link)
        self.assertIn(f'aria-describedby="room-info-{free_room.pk}"', free)
        self.assertIn(f'<strong>{free_room.number} {free_room.room_type}</strong>', free)
        self.assertIn("<div>Pansiyon Tip</div>", free)
        self.assertNotIn("Rezervasyon sahibi:", free)
        free_card = free.split("</a>", 1)[0]
        self.assertNotIn('class="room-folder-document"', free_card)
        self.assertNotIn("Müsait", free_card)
        self.assertNotIn("Yeni rezervasyon için seç", free_card)
        self.assertIn(f'href="{reverse("reservation_create")}?room={free_room.pk}"', free_card)
        self.assertNotIn(">İşlemler</summary>", response.content.decode())

    def test_room_and_folio_guest_lists_exclude_reservation_holder_when_real_guests_exist(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            guest_first_name="Kamil",
            guest_last_name="Murtazaoglu",
            guest_count=2,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=1),
            checked_in_on=self.business_date,
        )
        self.create_saved_guest(
            reservation, first_name="Hamad", last_name="Akram", room=self.room,
        )
        self.create_saved_guest(
            reservation, first_name="Hamza", last_name="Akram", room=self.room,
        )

        dashboard = self.client.get(reverse("rooms"))
        self.assertEqual(dashboard.status_code, 200)
        room_card = next(
            item for item in dashboard.context["room_cards"]
            if item["room"].pk == self.room.pk
        )
        dashboard_guest_names = [
            f'{guest.first_name} {guest.last_name}'.strip()
            for guest in room_card["room_guests"]
        ]
        self.assertEqual(dashboard_guest_names, ["Hamad Akram", "Hamza Akram"])
        self.assertEqual(room_card["guest_count"], 2)

        folio = self.client.get(
            f'{reverse("room_folio", args=[reservation.pk])}?room={self.room.pk}',
        )
        self.assertEqual(folio.status_code, 200)
        folio_guest_names = [
            f'{guest.first_name} {guest.last_name}'.strip()
            for guest in folio.context["guest_rows"]
        ]
        self.assertEqual(folio_guest_names, ["Hamad Akram", "Hamza Akram"])
        self.assertEqual(reservation.guest_name, "Kamil Murtazaoglu")

    def test_room_folder_uses_reservation_name_when_no_guest_is_registered(self):
        self.create_reservation(status=Reservation.Status.CHECKED_IN)
        response = self.client.get(reverse("rooms"))
        cards = response.content.decode().split('<div class="room-card-wrap"')
        card = next(card for card in cards if f'data-room-id="{self.room.pk}"' in card)
        self.assertIn('<span class="room-document-name">Ada Yilmaz</span>', card.split("</a>", 1)[0])
        self.assertIn("Acente/Firma: —", card)
        self.assertIn('<span class="room-info-guest-list-label">Misafir Listesi</span>', card)
        self.assertIn('<span>—</span>', card)
        self.assertIn("Pansiyon Tip: —", card)

    def test_room_actions_show_all_options_and_enable_only_available_actions(self):
        reserved_room = Room.objects.get(number="100B")
        occupied = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            checked_in_on=self.business_date,
        )
        reserved = self.create_reservation(reservation_id="1001", room=reserved_room)
        response = self.client.get(reverse("rooms"))
        cards = response.content.decode().split('<div class="room-card-wrap"')

        def menu_for(number):
            card = next(card for card in cards if f'aria-label="{number} numaralı oda işlemleri"' in card)
            return card.split('<div class="room-actions-menu">', 1)[1].split("\n      </div>\n    </details>")[0]

        free_menu = menu_for("100C")
        reserved_menu = menu_for("100B")
        occupied_menu = menu_for("100A")
        labels = [
            "Walk-in", "Check-in", "Hızlı Check-in", "Oda Blokaj",
            "Check-in İptal", "Checkout", "Grup Checkout", "Rezervasyondaki Diğer Odaları Seç",
            "Mesaj Ekle", "İstek Ekle", "Tadilata al", "Emanet Kasa", "Oda Durum Değiştir",
            "Posting", "Ödeme", "Oda Detay", "Folyo Görüntüle", "Rezervasyonu Aç", "Reg.Kart",
            "Müşteri Fotoğrafları", "Oda Fotoğrafları",
        ]
        for menu in (free_menu, reserved_menu, occupied_menu):
            positions = [menu.index(f">{label}") for label in labels]
            self.assertEqual(positions, sorted(positions))
            for label in ("Oda Detay", "Müşteri Fotoğrafları"):
                self.assertIn(f'disabled title="Henüz kullanılamıyor">{label}', menu)
        self.assertIn('data-room-block-launch', free_menu)
        self.assertIn(">Oda Blokaj</button>", free_menu)
        for menu in (reserved_menu, occupied_menu):
            self.assertIn('disabled title="Oda blokajı yalnızca boş odalarda kullanılabilir">Oda Blokaj</button>', menu)

        self.assertIn(f'href="{reverse("reservation_create")}?room=', free_menu)
        self.assertIn('disabled title="Ödeme için önce rezervasyon oluşturun">Ödeme', free_menu)
        self.assertIn('disabled title="Bu oda için kullanılamıyor">Checkout', free_menu)
        self.assertIn(f'href="{reverse("check_in", args=[reserved.pk])}">Check-in', reserved_menu)
        self.assertIn(f'href="{reverse("room_payment", args=[reserved.pk])}">Ödeme', reserved_menu)
        self.assertIn(f'href="{reverse("folio_preview", args=[reserved.pk])}">Folyo Görüntüle', reserved_menu)
        self.assertIn(f'href="{reverse("room_folio", args=[reserved.pk])}">Rezervasyonu Aç', reserved_menu)
        self.assertIn(
            f'action="{reverse("cancel_room_check_in", args=[occupied.pk])}"',
            occupied_menu,
        )
        self.assertIn(">Check-in İptal</button>", occupied_menu)
        self.assertIn(
            'disabled title="Check-in iptali yalnızca check-in yapılmış rezervasyonlarda kullanılabilir.">Check-in İptal',
            reserved_menu,
        )
        self.assertIn(f'href="{reverse("check_out", args=[occupied.pk])}">Checkout', occupied_menu)
        self.assertIn(f'href="{reverse("customer_entry", args=[occupied.pk])}">Misafir ekle', occupied_menu)
        self.assertIn(f'href="{reverse("room_payment", args=[occupied.pk])}">Ödeme', occupied_menu)
        self.assertIn(f'href="{reverse("folio_preview", args=[occupied.pk])}">Folyo Görüntüle', occupied_menu)
        self.assertIn(f'data-room-posting data-payment-modal data-modal-title="Posting penceresi" href="{reverse("room_posting", args=[occupied.pk])}">Posting', occupied_menu)
        for menu in (free_menu, reserved_menu):
            self.assertIn('disabled title="Yalnızca check-in yapılmış konaklamalarda kullanılabilir">Posting', menu)
        self.assertIn(f'href="{reverse("room_folio", args=[occupied.pk])}">Rezervasyonu Aç', occupied_menu)
        self.assertIn('disabled title="Bu oda için kullanılamıyor">Rezervasyonu Aç', free_menu)
        self.assertIn('disabled title="Folyo için önce rezervasyon oluşturun">Folyo Görüntüle', free_menu)

    def test_room_status_submenu_is_conditional_and_only_shows_valid_transitions(self):
        clean_reserved_room = Room.objects.get(number="100A")
        clean_empty_room = Room.objects.get(number="100B")
        dirty_room = Room.objects.get(number="100C")
        dnd_room = Room.objects.get(number="100D")
        clean_reserved_room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        clean_reserved_room.save(update_fields=["housekeeping_status"])
        clean_empty_room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        clean_empty_room.save(update_fields=["housekeeping_status"])
        dirty_room.housekeeping_status = Room.HousekeepingStatus.DIRTY
        dirty_room.save(update_fields=["housekeeping_status"])
        dnd_room.housekeeping_status = Room.HousekeepingStatus.DND
        dnd_room.save(update_fields=["housekeeping_status"])
        self.create_reservation(room=clean_reserved_room)

        response = self.client.get(reverse("rooms"))
        cards = response.content.decode().split('<div class="room-card-wrap"')

        def status_options(room):
            card = next(card for card in cards if f'data-room-id="{room.pk}"' in card)
            form = card.split("data-room-status-options", 1)[1].split("</form>", 1)[0]
            return {status for status in ("clean", "dirty", "dnd") if f'value="{status}"' in form}

        self.assertEqual(status_options(clean_reserved_room), {"dirty", "dnd"})
        self.assertEqual(status_options(clean_empty_room), {"dirty"})
        self.assertEqual(status_options(dirty_room), {"clean"})
        self.assertEqual(status_options(dnd_room), {"clean", "dirty"})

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
        reservation = self.create_reservation(check_out=self.business_date)
        self.assertTrue(reservation_is_active(reservation))
        reservation.status = Reservation.Status.CHECKED_OUT
        self.assertFalse(reservation_is_active(reservation))

    def test_future_reservation_is_not_shown_on_an_earlier_business_day(self):
        reservation = self.create_reservation(
            check_in=self.business_date + timedelta(days=1),
            check_out=self.business_date + timedelta(days=2),
        )
        self.assertFalse(reservation_is_active(reservation, self.business_date))
        self.assertIsNone(room_reservation_for_today([reservation], self.business_date))
        self.assertTrue(reservation_is_active(reservation, reservation.check_in))
        self.assertEqual(
            room_reservation_for_today([reservation], reservation.check_in),
            reservation,
        )


    def test_checked_in_room_type_tab_locks_values_but_keeps_add_and_daily_rate_actions(self):
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
        )
        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertTrue(page.context["room_type_plans_readonly"])
        self.assertContains(page, '<fieldset class="reservation-room-fields" disabled>')
        self.assertContains(page, 'data-room-type-add aria-label="Oda tipi ekle">+</button>')
        self.assertContains(page, 'data-room-type-remove aria-label="Oda tipini sil" disabled>X</button>')
        self.assertContains(page, 'data-daily-rate-open data-plan-id=', count=3)
        self.assertContains(page, 'class="reservation-room-daily-rate-shortcut" data-daily-rate-open')
        edit_page = self.client.get(reverse("reservation_edit", args=[reservation.pk]))
        self.assertTrue(edit_page.context["room_type_plans_readonly"])
        self.assertContains(edit_page, "data-room-type-plan-locked-value")
        self.assertContains(page, '<button type="button" disabled>F</button>')


    def test_g_fiyat_updates_reservation_display_price_for_reserved_and_checked_in_guests(self):
        day = self.business_date
        for status, reservation_id in (
            (Reservation.Status.CHECKED_IN, "GFIYAT-IN"),
            (Reservation.Status.RESERVED, "GFIYAT-NEW"),
        ):
            reservation = self.create_reservation(
                reservation_id=reservation_id, status=status,
                check_in=day, check_out=day + timedelta(days=2),
                room_count=1, price=Decimal("120.00"), currency="TRY",
            )
            plan = ReservationRoomTypePlan.objects.create(
                reservation=reservation, position=1, room_type=self.room.room_type,
                room_count=1, guest_count=reservation.guest_count,
                price=Decimal("120.00"), currency="TRY",
            )
            response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), {
                "action": "save_daily_rates",
                "room_type_plan": str(plan.pk),
                "channel_room_type": self.room.room_type,
                "daily_rate_enabled": "on",
                "service_date": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
                "rate_currency": ["TRY", "TRY"],
                "rate_amount": ["155.50", "160.00"],
                "rate_is_free": ["off", "off"],
            })
            self.assertEqual(response.status_code, 302)
            reservation.refresh_from_db()
            plan.refresh_from_db()
            self.assertEqual(reservation.price, Decimal("155.50"))
            self.assertEqual(plan.price, Decimal("155.50"))


    def test_g_fiyat_materializes_missing_legacy_plan_for_checked_in_guest(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=day, check_out=day + timedelta(days=2),
            room_count=1, price=Decimal("120.00"), currency="TRY",
        )
        page = self.client.get(reverse("reservation_screen", args=[reservation.pk]))
        self.assertContains(page, 'data-daily-rate-open data-plan-id=""')
        response = self.client.post(reverse("reservation_edit", args=[reservation.pk]), {
            "action": "save_daily_rates",
            "room_type_plan": "",
            "channel_room_type": self.room.room_type,
            "daily_rate_enabled": "on",
            "service_date": [day.isoformat(), (day + timedelta(days=1)).isoformat()],
            "rate_currency": ["TRY", "TRY"],
            "rate_amount": ["155.50", "160.00"],
            "rate_is_free": ["off", "off"],
            "return_screen": "on",
        })
        self.assertRedirects(response, reverse("reservation_screen", args=[reservation.pk]))
        reservation.refresh_from_db()
        plan = reservation.room_type_plans.get()
        self.assertEqual(plan.price, Decimal("155.50"))
        self.assertEqual(reservation.price, Decimal("155.50"))
        self.assertEqual(plan.nightly_rates.count(), 2)


    def test_checked_in_single_room_row_permissions_and_choices(self):
        day = self.business_date
        reservation = self.create_reservation(
            status=Reservation.Status.CHECKED_IN,
            check_in=day, check_out=day + timedelta(days=2),
        )
        page = self.client.get(reverse("reservation_edit", args=[reservation.pk]))
        self.assertContains(page, 'data-single-room-date="check_in"')
        self.assertContains(page, 'data-single-room-date="check_out"')
        html = page.content.decode()
        self.assertRegex(html, r'data-single-room-field="price"[^>]*disabled')
        self.assertRegex(html, r'data-single-room-field="currency"[^>]*disabled')
        self.assertContains(page, 'data-single-room-field="board"')
        self.assertContains(page, 'value="RO"')
        self.assertContains(page, 'value="BB"')
        self.assertContains(page, 'data-single-room-field="credit_type"')
        self.assertContains(page, 'data-single-room-field="payment_type"')
        self.assertContains(page, 'data-daily-rate-open data-plan-id=""')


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



class MultiRoomIndependentCheckInTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="multi-room-frontdesk", password="secure-pass-123",
        )
        self.client.force_login(self.user)
        self.business_date = current_business_day().date
        self.room_204 = Room.objects.get(number="100A")
        self.room_205 = Room.objects.get(number="100B")
        self.reservation = Reservation.objects.create(
            reservation_id="MULTI-ROOM-TEST",
            guest_first_name="Ada",
            guest_last_name="Yilmaz",
            room=self.room_204,
            room_type=self.room_204.room_type,
            room_count=2,
            guest_count=2,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
            price=Decimal("120.00"),
        )
        # Reservation post_save creates one room plan per requested room.
        # Reuse those plans instead of inserting duplicate (reservation, room) rows.
        self.plan_204 = self.reservation.room_plans.get(room=self.room_204)
        self.plan_205 = self.reservation.room_plans.get(position=2)
        self.plan_205.room = self.room_205
        self.plan_205.planned_guest_count = 1
        self.plan_205.save(update_fields=["room", "planned_guest_count"])
        self.plan_204.planned_guest_count = 1
        self.plan_204.save(update_fields=["planned_guest_count"])

    def test_master_folio_snapshots_selected_agency_for_single_and_multi_room_reservations(self):
        for room_count, reservation_id, agency in (
            (1, "AGENCY-SINGLE", "Walk in"),
            (2, "AGENCY-MULTI", "Expedia"),
        ):
            with self.subTest(room_count=room_count, agency=agency):
                reservation = Reservation.objects.create(
                    reservation_id=reservation_id,
                    guest_first_name="Agency",
                    guest_last_name="Snapshot",
                    agency=agency,
                    room=self.room_204,
                    room_type=self.room_204.room_type,
                    room_count=room_count,
                    guest_count=1,
                    check_in=self.business_date,
                    check_out=self.business_date + timedelta(days=1),
                )
                master = reservation.folios.get(kind=ReservationFolio.Kind.MASTER)
                self.assertEqual(master.agency, agency)

                reservation.agency = "Changed later"
                reservation.save(update_fields=["agency"])
                master.refresh_from_db()
                self.assertEqual(master.agency, agency)

    def test_master_folio_screen_displays_its_saved_agency_snapshot(self):
        self.reservation.agency = "Booking.com"
        self.reservation.save(update_fields=["agency"])
        master = self.reservation.folios.get(kind=ReservationFolio.Kind.MASTER)
        master.agency = "Expedia"
        master.save(update_fields=["agency"])

        response = self.client.get(
            reverse("room_folio", args=[self.reservation.pk]),
            {"folio": "master"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<span>Expedia</span>')
        self.assertNotContains(response, '<span>Booking.com</span>')

    def test_room_dashboard_posts_multi_room_check_in_to_selected_room_plan(self):
        response = self.client.get(reverse("rooms"))

        self.assertEqual(response.status_code, 200)
        check_in_url = reverse(
            "room_plan_check_in",
            args=[self.reservation.pk, self.plan_204.pk],
        )
        sibling_check_in_url = reverse(
            "room_plan_check_in",
            args=[self.reservation.pk, self.plan_205.pk],
        )
        # Both menu actions and the double-click data URL must target the
        # selected room's guest form, never the reservation-wide form.
        self.assertContains(response, f'href="{check_in_url}?modal=1"', count=2)
        self.assertContains(response, f'data-check-in-url="{check_in_url}?modal=1"')
        self.assertContains(response, f'href="{sibling_check_in_url}?modal=1"', count=2)
        self.assertContains(response, f'data-check-in-url="{sibling_check_in_url}?modal=1"')
        self.assertNotContains(
            response,
            f'data-check-in-url="{reverse("check_in", args=[self.reservation.pk])}?modal=1"',
        )

    def test_room_plan_check_in_form_only_loads_selected_room_guests(self):
        Guest.objects.create(
            reservation=self.reservation, room=self.room_205, room_plan=self.plan_205,
            citizenship=Guest.Citizenship.FOREIGN, nationality="USA",
            document_number="P205-ONLY", document_type="Pasaport", title="Bay",
            last_name="OTHERROOM", first_name="GUEST",
            birth_date=date(1990, 1, 1), marital_status="Bekar", gender="Erkek",
        )
        response = self.client.get(reverse(
            "room_plan_check_in", args=[self.reservation.pk, self.plan_204.pk],
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(response.context["plan"].pk, self.plan_204.pk)
        self.assertNotContains(response, "P205-ONLY")
        self.assertContains(response, 'name="form-TOTAL_FORMS"')

    def test_room_plan_check_in_saves_guest_only_to_selected_room_and_checks_in_only_that_room(self):
        Guest.objects.create(
            reservation=self.reservation, room=self.room_205, room_plan=self.plan_205,
            citizenship=Guest.Citizenship.FOREIGN, nationality="USA",
            document_number="P205-KEEP", document_type="Pasaport", title="Bay",
            last_name="SECOND", first_name="ROOM",
            birth_date=date(1991, 2, 2), marital_status="Bekar", gender="Erkek",
        )
        response = self.client.post(
            reverse("room_plan_check_in", args=[self.reservation.pk, self.plan_204.pk]),
            {
                "form-TOTAL_FORMS": "1",
                "form-INITIAL_FORMS": "0",
                "form-MIN_NUM_FORMS": "0",
                "form-MAX_NUM_FORMS": "50",
                "form-0-nationality": "USA",
                "form-0-document_number": "P204-NEW",
                "form-0-document_type": "Pasaport",
                "form-0-title": "Bay",
                "form-0-last_name": "FIRST",
                "form-0-first_name": "ROOM",
                "form-0-birth_date": "1992-03-03",
                "form-0-marital_status": "Bekar",
                "form-0-gender": "Erkek",
            },
        )
        self.assertRedirects(response, reverse("rooms"))
        guest_204 = Guest.objects.get(document_number="P204-NEW")
        guest_205 = Guest.objects.get(document_number="P205-KEEP")
        self.assertEqual(guest_204.room_plan_id, self.plan_204.pk)
        self.assertEqual(guest_204.room_id, self.room_204.pk)
        self.assertEqual(guest_205.room_plan_id, self.plan_205.pk)
        self.assertEqual(guest_205.room_id, self.room_205.pk)
        self.plan_204.refresh_from_db()
        self.plan_205.refresh_from_db()
        self.assertEqual(self.plan_204.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(self.plan_205.status, Reservation.Status.RESERVED)

    def test_room_row_permissions_follow_each_room_plan_status(self):
        self.plan_204.status = Reservation.Status.CHECKED_IN
        self.plan_204.checked_in_on = self.business_date
        self.plan_204.save(update_fields=["status", "checked_in_on"])
        self.reservation.status = Reservation.Status.CHECKED_IN
        self.reservation.save(update_fields=["status"])
        response = self.client.get(reverse("reservation_edit", args=[self.reservation.pk]))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn(f'data-room-status="Check-in" data-position="{self.plan_204.position}"', html)
        self.assertIn(f'data-room-status="Rezervasyon" data-position="{self.plan_205.position}"', html)
        checked_in_row = html.split(f'data-room-status="Check-in" data-position="{self.plan_204.position}"', 1)[1].split("</tr>", 1)[0]
        reserved_row = html.split(f'data-room-status="Rezervasyon" data-position="{self.plan_205.position}"', 1)[1].split("</tr>", 1)[0]
        # Checked-in room rows keep the six operational commercial/stay fields editable.
        for field in ("check_out", "board", "room_price", "room_currency", "credit_type", "payment_type"):
            self.assertRegex(checked_in_row, rf'name="{field}"[^>]*>')
            self.assertNotRegex(checked_in_row, rf'name="{field}"[^>]*disabled')
        # Unrelated permissions remain unchanged: check-in date and guest count stay locked.
        self.assertRegex(checked_in_row, r'name="check_in"[^>]*disabled')
        self.assertRegex(checked_in_row, r'name="room_guest_count"[^>]*disabled')
        self.assertRegex(reserved_row, r'name="board"[^>]*>')
        self.assertNotRegex(reserved_row, r'name="board"[^>]*disabled')

    def test_checking_in_one_room_does_not_check_in_its_sibling(self):
        empty_guest_formset = {
            "form-TOTAL_FORMS": "0", "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "50",
        }
        response = self.client.post(
            reverse("room_plan_check_in", args=[self.reservation.pk, self.plan_204.pk]),
            empty_guest_formset,
        )

        self.assertEqual(response.status_code, 302)
        self.plan_204.refresh_from_db()
        self.plan_205.refresh_from_db()
        self.reservation.refresh_from_db()
        self.assertEqual(self.plan_204.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(self.plan_204.checked_in_on, self.business_date)
        self.assertEqual(self.plan_205.status, Reservation.Status.RESERVED)
        self.assertIsNone(self.plan_205.checked_in_on)
        self.assertEqual(self.reservation.status, Reservation.Status.CHECKED_IN)

    def test_sibling_room_can_be_checked_in_later_independently(self):
        empty_guest_formset = {
            "form-TOTAL_FORMS": "0", "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0", "form-MAX_NUM_FORMS": "50",
        }
        self.client.post(
            reverse("room_plan_check_in", args=[self.reservation.pk, self.plan_204.pk]),
            empty_guest_formset,
        )
        response = self.client.post(
            reverse("room_plan_check_in", args=[self.reservation.pk, self.plan_205.pk]),
            empty_guest_formset,
        )

        self.assertEqual(response.status_code, 302)
        self.plan_204.refresh_from_db()
        self.plan_205.refresh_from_db()
        self.assertEqual(self.plan_204.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(self.plan_205.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(self.plan_204.checked_in_on, self.business_date)
        self.assertEqual(self.plan_205.checked_in_on, self.business_date)

    def test_master_is_an_optional_manual_transfer_target_and_preserves_source_movement(self):
        self.reservation.status = Reservation.Status.CHECKED_IN
        self.reservation.save(update_fields=["status"])
        self.plan_204.status = Reservation.Status.CHECKED_IN
        self.plan_204.checked_in_on = self.business_date
        self.plan_204.save(update_fields=["status", "checked_in_on"])
        posting = ManualPosting.objects.create(
            reservation=self.reservation,
            room_plan=self.plan_204,
            business_date=self.business_date,
            created_by=self.user,
            account=ManualPosting.Account.BREAKFAST,
            currency="TRY",
            amount=Decimal("100.00"),
            exchange_rate=Decimal("1.000000"),
            discount_percent=Decimal("0.00"),
            total_currency=Decimal("100.00"),
            total_try=Decimal("100.00"),
            description="Şirketin karşıladığı kahvaltı",
        )
        personal_posting = ManualPosting.objects.create(
            reservation=self.reservation,
            room_plan=self.plan_204,
            business_date=self.business_date,
            created_by=self.user,
            account=ManualPosting.Account.RESTAURANT,
            currency="TRY",
            amount=Decimal("30.00"),
            exchange_rate=Decimal("1.000000"),
            discount_percent=Decimal("0.00"),
            total_currency=Decimal("30.00"),
            total_try=Decimal("30.00"),
            description="Misafirin kendi ödediği kahve",
        )

        transfer_url = reverse("folio_transfer", args=[self.reservation.pk])
        page = self.client.get(transfer_url, {
            "movement": f"manual-{posting.pk}",
            "room": self.room_204.pk,
        })
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "MASTER")

        response = self.client.post(transfer_url, {
            "movement": f"manual-{posting.pk}",
            "target_room": "master",
            "source_room": str(self.room_204.pk),
        })

        self.assertEqual(response.status_code, 302)
        posting.refresh_from_db()
        self.assertEqual(posting.reservation_id, self.reservation.pk)
        self.assertEqual(posting.room_plan_id, self.plan_204.pk)
        self.assertEqual(FolioMovementTransfer.objects.count(), 1)
        transfer = FolioMovementTransfer.objects.get()
        self.assertEqual(transfer.manual_posting_id, posting.pk)
        self.assertEqual(transfer.source_room_plan_id, self.plan_204.pk)
        self.assertEqual(transfer.amount_try, Decimal("100.00"))
        master = ReservationFolio.objects.get(
            reservation=self.reservation, kind=ReservationFolio.Kind.MASTER,
        )
        self.assertEqual(transfer.master_folio_id, master.pk)
        personal_posting.refresh_from_db()
        self.assertEqual(personal_posting.reservation_id, self.reservation.pk)
        self.assertEqual(personal_posting.room_plan_id, self.plan_204.pk)
        self.assertEqual(FolioMovementTransfer.objects.filter(manual_posting=personal_posting).count(), 0)
        self.assertEqual(room_plan_balance(self.plan_204), Decimal("30.00"))

    def test_master_folio_print_and_invoice_use_only_transferred_movements(self):
        self.reservation.status = Reservation.Status.CHECKED_IN
        self.reservation.save(update_fields=["status"])
        self.plan_204.status = Reservation.Status.CHECKED_IN
        self.plan_204.checked_in_on = self.business_date
        self.plan_204.save(update_fields=["status", "checked_in_on"])
        transferred = ManualPosting.objects.create(
            reservation=self.reservation, room_plan=self.plan_204,
            business_date=self.business_date, created_by=self.user,
            account=ManualPosting.Account.BREAKFAST, currency="TRY",
            amount=Decimal("100.00"), exchange_rate=Decimal("1.000000"),
            discount_percent=Decimal("0.00"), total_currency=Decimal("100.00"),
            total_try=Decimal("100.00"), description="MASTER aktarilan kahvalti",
        )
        not_transferred = ManualPosting.objects.create(
            reservation=self.reservation, room_plan=self.plan_204,
            business_date=self.business_date, created_by=self.user,
            account=ManualPosting.Account.RESTAURANT, currency="TRY",
            amount=Decimal("30.00"), exchange_rate=Decimal("1.000000"),
            discount_percent=Decimal("0.00"), total_currency=Decimal("30.00"),
            total_try=Decimal("30.00"), description="Odada kalan kahve",
        )
        transfer_url = reverse("folio_transfer", args=[self.reservation.pk])
        response = self.client.post(transfer_url, {
            "movement": f"manual-{transferred.pk}",
            "target_room": "master",
            "source_room": str(self.room_204.pk),
        })
        self.assertEqual(response.status_code, 302)

        folio_page = self.client.get(
            reverse("room_folio", args=[self.reservation.pk]), {"folio": "master"},
        )
        self.assertContains(folio_page, f'href="{reverse("folio_preview", args=[self.reservation.pk])}?folio=master">')
        self.assertContains(folio_page, f'href="{reverse("room_invoice", args=[self.reservation.pk])}?folio=master">')

        preview = self.client.get(
            reverse("folio_preview", args=[self.reservation.pk]), {"folio": "master"},
        )
        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "MASTER FOLYO")
        self.assertContains(preview, "MASTER aktarilan kahvalti")
        self.assertNotContains(preview, "Odada kalan kahve")

        invoice = self.client.get(
            reverse("room_invoice", args=[self.reservation.pk]), {"folio": "master"},
        )
        self.assertEqual(invoice.status_code, 200)
        self.assertContains(invoice, "MASTER aktarilan kahvalti")
        self.assertNotContains(invoice, "Odada kalan kahve")

    def test_single_room_reservation_does_not_offer_master_transfer(self):
        self.reservation.room_count = 1
        self.reservation.status = Reservation.Status.CHECKED_IN
        self.reservation.save(update_fields=["room_count", "status"])
        self.plan_204.status = Reservation.Status.CHECKED_IN
        self.plan_204.checked_in_on = self.business_date
        self.plan_204.save(update_fields=["status", "checked_in_on"])
        self.plan_205.room = None
        self.plan_205.save(update_fields=["room"])
        posting = ManualPosting.objects.create(
            reservation=self.reservation, room_plan=self.plan_204,
            business_date=self.business_date, created_by=self.user,
            account=ManualPosting.Account.BREAKFAST, currency="TRY",
            amount=Decimal("100.00"), exchange_rate=Decimal("1.000000"),
            discount_percent=Decimal("0.00"), total_currency=Decimal("100.00"),
            total_try=Decimal("100.00"), description="Tek odalı rezervasyon",
        )
        transfer_url = reverse("folio_transfer", args=[self.reservation.pk])
        page = self.client.get(transfer_url, {"movement": f"manual-{posting.pk}", "room": self.room_204.pk})
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "MASTER folyosunu seç")
        response = self.client.post(transfer_url, {
            "movement": f"manual-{posting.pk}", "target_room": "master",
            "source_room": str(self.room_204.pk),
        })
        self.assertEqual(response.status_code, 302)
        posting.refresh_from_db()
        self.assertEqual(posting.reservation_id, self.reservation.pk)
        self.assertEqual(posting.room_plan_id, self.plan_204.pk)
        self.assertFalse(FolioMovementTransfer.objects.filter(manual_posting=posting).exists())

    def test_active_folios_hides_master_row_for_single_room_reservation(self):
        self.reservation.room_count = 1
        self.reservation.save(update_fields=["room_count"])
        self.plan_205.room = None
        self.plan_205.save(update_fields=["room"])
        response = self.client.get(reverse("active_folios"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, f"{self.reservation.reservation_id}-02")
        self.assertContains(response, 'window.open(row.dataset.folioUrl, "_blank", "noopener")')
    def test_repeating_manual_master_transfer_does_not_duplicate_or_move_source(self):
        self.reservation.status = Reservation.Status.CHECKED_IN
        self.reservation.save(update_fields=["status"])
        self.plan_204.status = Reservation.Status.CHECKED_IN
        self.plan_204.checked_in_on = self.business_date
        self.plan_204.save(update_fields=["status", "checked_in_on"])
        posting = ManualPosting.objects.create(
            reservation=self.reservation,
            room_plan=self.plan_204,
            business_date=self.business_date,
            created_by=self.user,
            account=ManualPosting.Account.BREAKFAST,
            currency="TRY",
            amount=Decimal("100.00"),
            exchange_rate=Decimal("1.000000"),
            discount_percent=Decimal("0.00"),
            total_currency=Decimal("100.00"),
            total_try=Decimal("100.00"),
            description="Şirket hesabı",
        )
        transfer_url = reverse("folio_transfer", args=[self.reservation.pk])
        data = {
            "movement": f"manual-{posting.pk}",
            "target_room": "master",
            "source_room": str(self.room_204.pk),
        }

        first = self.client.post(transfer_url, data)
        second = self.client.post(transfer_url, data)

        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 302)
        posting.refresh_from_db()
        self.assertEqual(posting.reservation_id, self.reservation.pk)
        self.assertEqual(posting.room_plan_id, self.plan_204.pk)
        self.assertEqual(FolioMovementTransfer.objects.filter(manual_posting=posting).count(), 1)

    def test_manual_master_transfer_remains_available_after_checkout(self):
        self.reservation.status = Reservation.Status.CHECKED_OUT
        self.reservation.save(update_fields=["status"])
        self.plan_204.status = Reservation.Status.CHECKED_OUT
        self.plan_204.checked_in_on = self.business_date
        self.plan_204.checked_out_on = self.business_date
        self.plan_204.save(update_fields=["status", "checked_in_on", "checked_out_on"])
        posting = ManualPosting.objects.create(
            reservation=self.reservation,
            room_plan=self.plan_204,
            business_date=self.business_date,
            created_by=self.user,
            account=ManualPosting.Account.BREAKFAST,
            currency="TRY",
            amount=Decimal("75.00"),
            exchange_rate=Decimal("1.000000"),
            discount_percent=Decimal("0.00"),
            total_currency=Decimal("75.00"),
            total_try=Decimal("75.00"),
            description="Checkout sonrası şirket faturası aktarımı",
        )

        response = self.client.post(reverse("folio_transfer", args=[self.reservation.pk]), {
            "movement": f"manual-{posting.pk}",
            "target_room": "master",
            "source_room": str(self.room_204.pk),
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(FolioMovementTransfer.objects.filter(manual_posting=posting).count(), 1)


class GeminiAuditContextTests(TestCase):
    def test_context_explains_scheduled_postings_and_date_guard(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from .gemini_service import build_night_audit_context

        reservation = SimpleNamespace(
            reservation_id="R-1001", pk=101, assigned_room_numbers=["305"],
            status="checked_in", check_in=date(2026, 12, 18),
            check_out=date(2026, 12, 20), room_count=1, guest_count=1,
            room_type="STANDARD",
        )
        room_plan = SimpleNamespace(room_id=1, room=SimpleNamespace(number="305"))
        posting = {"reservation": reservation, "plan": None, "room_plans": [room_plan], "room_count": 1}
        day = SimpleNamespace(date=date(2026, 12, 18))
        snapshot = {"missing": [], "departures": [], "problems": [], "postings": [posting], "unpriced_rates": []}

        with patch("hotel.gemini_service.timezone.localdate", return_value=date(2026, 12, 18)):
            context = build_night_audit_context(day, snapshot)

        self.assertTrue(context["read_only"])
        self.assertFalse(context["local_date_guard"]["can_start_audit_by_date_rule"])
        self.assertEqual(context["local_date_guard"]["message_if_blocked"], "Yalnızca tamamlanmış bir otel günü kapatılabilir.")
        self.assertEqual(context["counts"]["postings"], 1)
        self.assertEqual(context["posting_rows"][0]["reservation_no"], "R-1001")
        self.assertEqual(context["posting_rows"][0]["rooms_in_this_posting"], ["305"])
        self.assertEqual(context["posting_rows"][0]["classification"], "scheduled_nightly_room_charge")
        self.assertFalse(context["posting_rows"][0]["blocks_night_audit"])
        self.assertIn("not pending manual postings", context["posting_semantics"])
        serialized = json.dumps(context, ensure_ascii=False)
        self.assertNotIn('"guest_name"', serialized)
        self.assertNotIn('"folio_balance"', serialized)

    def test_context_exposes_partial_guest_registration_counts_without_guest_pii(self):
        from types import SimpleNamespace
        from .gemini_service import build_night_audit_context

        reservation = SimpleNamespace(
            reservation_id="PARTIAL-1043", pk=1043, assigned_room_numbers=["405"],
            status="Check-in", check_in=date(2026, 12, 19),
            check_out=date(2026, 12, 20), room_count=1, guest_count=2,
            guests=SimpleNamespace(count=lambda: 1),
        )
        day = SimpleNamespace(date=date(2026, 12, 19))
        snapshot = {
            "missing": [(reservation, "Müşteri kaydı eksik")],
            "departures": [], "problems": [], "postings": [], "unpriced_rates": [],
        }
        context = build_night_audit_context(day, snapshot)
        row = context["missing_rows"][0]
        self.assertEqual(row["registered_guest_count"], 1)
        self.assertEqual(row["missing_guest_count"], 1)
        self.assertEqual(row["guest_count"], 2)
        self.assertEqual(row["reason"], "Müşteri kaydı eksik")
        self.assertTrue(context["read_only"])

    def test_completed_business_day_passes_date_guard(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from .gemini_service import build_night_audit_context

        day = SimpleNamespace(date=date(2026, 12, 18))
        snapshot = {"missing": [], "departures": [], "problems": [], "postings": [], "unpriced_rates": []}
        with patch("hotel.gemini_service.timezone.localdate", return_value=date(2026, 12, 19)):
            context = build_night_audit_context(day, snapshot)
        self.assertTrue(context["local_date_guard"]["can_start_audit_by_date_rule"])
        self.assertIsNone(context["local_date_guard"]["message_if_blocked"])


class GeminiAvailabilityTests(TestCase):
    def test_availability_intent_is_recognized_in_turkish(self):
        from .gemini_service import availability_query_requested

        self.assertTrue(availability_query_requested("27-30 Aralık müsaitlik var mı?"))
        self.assertTrue(availability_query_requested("Bu tarihlerde boş oda var mı?"))
        self.assertFalse(availability_query_requested("Gün Sonu neden başlamıyor?"))

    def test_availability_uses_reservation_inventory_and_preserves_guest_counts(self):
        import json
        from unittest.mock import patch
        from .gemini_service import parse_availability_request

        Room.objects.create(number="AV-TEST", room_type="ECO")
        extracted = {
            "check_in": "2026-12-27",
            "check_out": "2026-12-30",
            "room_type": "",
            "room_count": 1,
            "room_count_assumed": True,
            "adults": 2,
            "children": 2,
        }
        inventory = {
            "options": [
                {
                    "room_type": "ECO",
                    "compatible_types": ["ECO", "STD"],
                    "available_count": 2,
                    "room_numbers": ["101", "102"],
                    "is_same_rank": True,
                },
                {
                    "room_type": "TWN",
                    "compatible_types": ["TWN"],
                    "available_count": 1,
                    "room_numbers": ["201"],
                    "is_same_rank": False,
                },
            ],
            "shortages_by_day": [],
        }
        with (
            patch("hotel.gemini_service.timezone.localdate", return_value=date(2026, 12, 20)),
            patch("hotel.gemini_service.ask_gemini", return_value=json.dumps(extracted)),
            patch("hotel.gemini_service.availability_options", return_value=inventory) as lookup,
        ):
            context = parse_availability_request(
                "27-30 Aralık 2 yetişkin 2 çocuk için müsaitlik var mı?"
            )

        lookup.assert_called_once_with("ECO", date(2026, 12, 27), date(2026, 12, 30), include_tariffs=False)
        self.assertEqual(context["adults"], 2)
        self.assertEqual(context["children"], 2)
        self.assertEqual(context["total_guests"], 4)
        self.assertTrue(context["room_count_assumed"])
        self.assertEqual(context["options"][0]["room_numbers"], ["101", "102"])
        self.assertTrue(context["options"][0]["enough_for_requested_rooms"])
        self.assertEqual(context["options"][1]["room_type"], "TWN")
        self.assertFalse(context["occupancy_limit_verified"])
        self.assertTrue(context["read_only"])

    def test_invalid_date_range_is_rejected_before_inventory_lookup(self):
        import json
        from unittest.mock import patch
        from .gemini_service import GeminiUnavailable, parse_availability_request

        extracted = {
            "check_in": "2026-12-30",
            "check_out": "2026-12-27",
            "room_type": "",
            "room_count": 1,
            "room_count_assumed": True,
            "adults": 2,
            "children": 0,
        }
        with (
            patch("hotel.gemini_service.timezone.localdate", return_value=date(2026, 12, 20)),
            patch("hotel.gemini_service.ask_gemini", return_value=json.dumps(extracted)),
            patch("hotel.gemini_service.availability_options") as lookup,
        ):
            with self.assertRaises(GeminiUnavailable):
                parse_availability_request("27-30 Aralık 2 kişi")
        lookup.assert_not_called()


class RoomFinancialStatisticsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="statistics-user", password="secure-pass-123",
        )
        self.client.force_login(self.user)
        self.business_date = current_business_day().date
        self.room = Room.objects.get(number="100A")

    def test_financial_statistics_returns_realized_room_revenue_and_booking_value(self):
        reservation = Reservation.objects.create(
            reservation_id="STAT-1001",
            guest_first_name="Ada",
            guest_last_name="Yilmaz",
            room=self.room,
            room_type=self.room.room_type,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=2),
            price=Decimal("100.00"),
            currency="TRY",
            exchange_rate=Decimal("1"),
        )
        audit = NightAudit.objects.create(
            date=self.business_date,
            completed_by=self.user,
        )
        NightAuditPosting.objects.create(
            audit=audit,
            reservation=reservation,
            room_count=1,
            room_number=self.room.number,
            guest_name=reservation.guest_name,
            currency="TRY",
            amount=Decimal("1500.00"),
            exchange_rate=Decimal("1"),
            total_try=Decimal("1500.00"),
        )

        with patch("hotel.views.refresh_tcmb_rates_in_background") as refresh:
            response = self.client.get(
                reverse("room_financial_statistics"),
                {"currency": "TRY"},
            )
        refresh.assert_called_once_with()

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["room_revenue_try"], "1500.00")
        self.assertEqual(payload["reservation_revenue_try"], "200.00")
        self.assertEqual(payload["total_revenue_try"], "1700.00")
        self.assertEqual(payload["average_room_rate_try"], "1500.00")
        self.assertEqual(payload["sold_room_nights"], 1)


class RoomTypeOccupancyProfileTests(TestCase):
    def test_room_type_profiles_match_hotel_bed_and_capacity_rules(self):
        from .room_inventory import ROOM_TYPE_PROFILES

        expected = {
            "ECO": (2, "1 büyük yatak"),
            "STD": (2, "1 French Bed (büyük yatak)"),
            "TWN": (2, "2 ayrı tek kişilik yatak"),
            "STUDIO": (4, "1 büyük yatak + 1 sofa + 1 ek yatak"),
            "SUIT": (5, "1 büyük yatak + 2 ayrı tek kişilik yatak + 1 sofa"),
            "PENTHOUSE": (3, "1 büyük yatak + salonda 1 koltuk"),
        }
        for code, (capacity, beds) in expected.items():
            with self.subTest(room_type=code):
                self.assertEqual(ROOM_TYPE_PROFILES[code]["capacity"], capacity)
                self.assertEqual(ROOM_TYPE_PROFILES[code]["beds"], beds)

    def test_studio_suite_and_penthouse_capacities_are_distinct(self):
        from .room_inventory import ROOM_TYPE_PROFILES

        self.assertEqual(ROOM_TYPE_PROFILES["STUDIO"]["capacity"], 4)
        self.assertEqual(ROOM_TYPE_PROFILES["SUIT"]["capacity"], 5)
        self.assertEqual(ROOM_TYPE_PROFILES["PENTHOUSE"]["capacity"], 3)
        self.assertIn("deniz manzaralı", ROOM_TYPE_PROFILES["PENTHOUSE"]["description"])


class GeminiAvailabilityIntentNormalizationTests(TestCase):
    def test_uppercase_turkish_dotted_i_availability_is_detected(self):
        from .gemini_service import availability_query_requested

        self.assertTrue(availability_query_requested(
            "27-30 ARALIK ARASINDA 4 KİŞİ (2 YETİŞKİN, 2 ÇOCUK) MÜSAİTLİK VAR MI?"
        ))

    def test_plain_turkish_and_ascii_availability_are_detected(self):
        from .gemini_service import availability_query_requested

        self.assertTrue(availability_query_requested("27-30 Aralık müsaitlik var mı?"))
        self.assertTrue(availability_query_requested("27-30 Aralık musaitlik var mi?"))


class GeminiAvailabilityIsolationTests(TestCase):
    def test_availability_request_does_not_build_or_attach_day_end_context(self):
        from unittest.mock import patch
        from django.test import RequestFactory
        from django.contrib.auth.models import AnonymousUser
        from . import gemini_views

        request = RequestFactory().post(
            "/gemini/chat/",
            data=json.dumps({"message": "27-30 Aralık 2 yetişkin 2 çocuk müsaitlik var mı?"}),
            content_type="application/json",
        )
        request.user = AnonymousUser()
        with patch.object(gemini_views, "availability_query_requested", return_value=True), \
             patch.object(gemini_views, "parse_availability_request", return_value={"options": []}), \
             patch.object(gemini_views, "answer_availability_request", return_value="Müsaitlik sonucu"), \
             patch.object(gemini_views, "build_night_audit_context", side_effect=AssertionError("Gün Sonu verisi çağrılmamalı")):
            response = gemini_views.gemini_chat.__wrapped__.__wrapped__.__wrapped__(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["mode"], "reservation_availability")
        self.assertNotIn("Gün Sonu", json.loads(response.content)["answer"])


class GeminiAvailabilityCompactAnswerTests(TestCase):
    def test_room_numbers_are_grouped_by_real_room_type_and_sofa_note_is_short(self):
        from .gemini_service import answer_availability_request

        context = {
            "options": [
                {
                    "room_numbers_by_type": {
                        "STUDIO": ["102", "201", "202"],
                        "SUIT": ["100D", "101"],
                    },
                },
            ],
        }
        self.assertEqual(
            answer_availability_request("müsaitlik?", availability_context=context),
            "Studio: 102 - 201 - 202\\nSuit: 100D - 101\\n\\n"
            "Not: Studio 4 kişi (sofa dahil; sofa 1 çocuk için uygundur).\\n"
            "Not: Suit 5 kişi (sofa dahil).",
        )

    def test_empty_availability_is_reported_concisely(self):
        from .gemini_service import answer_availability_request

        self.assertEqual(
            answer_availability_request("müsaitlik?", availability_context={"options": []}),
            "Belirtilen tarihlerde uygun oda bulunamadı.",
        )


class GeminiRoomNumberIntentTests(TestCase):
    def test_extracts_room_number_from_turkish_room_question(self):
        from .gemini_service import extract_room_number

        self.assertEqual(extract_room_number("BUGÜN 105 NUMARALI ODA MÜSAİT Mİ?"), "105")
        self.assertEqual(extract_room_number("Oda 100D bugün boş mu?"), "100D")
        self.assertIsNone(extract_room_number("Bugün Studio oda müsait mi?"))


class HousekeepingDndAvailabilityTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="housekeeping-dnd", password="secure-pass-123",
        )
        self.client.force_login(self.user)
        self.business_date = current_business_day().date
        self.occupied_room = Room.objects.get(number="100A")
        self.empty_room = Room.objects.exclude(pk=self.occupied_room.pk).order_by("pk").first()
        self.assertIsNotNone(self.empty_room, "DND testi için ikinci bir oda gerekli.")
        self.empty_room.housekeeping_status = Room.HousekeepingStatus.CLEAN
        self.empty_room.save(update_fields=["housekeeping_status"])

    def create_inhouse_reservation(self):
        return Reservation.objects.create(
            reservation_id="HK-DND-TEST",
            guest_first_name="Ada",
            guest_last_name="Yilmaz",
            room=self.occupied_room,
            room_type=self.occupied_room.room_type,
            check_in=self.business_date,
            check_out=self.business_date + timedelta(days=1),
            checked_in_on=self.business_date,
            status=Reservation.Status.CHECKED_IN,
            price=Decimal("100.00"),
        )

    def test_empty_room_dnd_button_is_disabled_with_hover_hint(self):
        self.create_inhouse_reservation()
        response = self.client.get(reverse("housekeeping"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()

        empty_start = html.index(f"<strong>{self.empty_room.number}</strong>")
        empty_row = html[empty_start:html.index("</tr>", empty_start)]
        self.assertIn("housekeeping-dnd-unavailable", empty_row)
        self.assertIn('data-tooltip="Oda boş, DND konulamaz"', empty_row)
        self.assertIn("disabled", empty_row)
        self.assertIn('aria-disabled="true"', empty_row)

        occupied_start = html.index(f"<strong>{self.occupied_room.number}</strong>")
        occupied_row = html[occupied_start:html.index("</tr>", occupied_start)]
        self.assertNotIn("housekeeping-dnd-unavailable", occupied_row)
        self.assertNotIn("aria-disabled=\"true\"", occupied_row)

    def test_bulk_dnd_does_not_change_an_empty_room(self):
        response = self.client.post(reverse("housekeeping"), {
            "action": "dnd",
            "room": [str(self.empty_room.pk)],
        }, follow=True)

        self.empty_room.refresh_from_db()
        self.assertEqual(self.empty_room.housekeeping_status, Room.HousekeepingStatus.CLEAN)
        self.assertContains(response, "Boş odalara DND uygulanamaz.")

    def test_bulk_dnd_updates_occupied_rooms_and_skips_empty_rooms(self):
        self.create_inhouse_reservation()
        response = self.client.post(reverse("housekeeping"), {
            "action": "dnd",
            "room": [str(self.occupied_room.pk), str(self.empty_room.pk)],
        }, follow=True)

        self.occupied_room.refresh_from_db()
        self.empty_room.refresh_from_db()
        self.assertEqual(self.occupied_room.housekeeping_status, Room.HousekeepingStatus.DND)
        self.assertEqual(self.empty_room.housekeeping_status, Room.HousekeepingStatus.CLEAN)
        self.assertContains(response, "1 dolu oda DND olarak işaretlendi; 1 boş oda atlandı.")


class TadilatMobileStickyLayoutTests(TestCase):
    def test_mobile_toolbar_stays_outside_the_internal_scroll_region(self):
        from pathlib import Path

        template = (
            Path(__file__).resolve().parent
            / "templates" / "hotel" / "work_orders.html"
        ).read_text(encoding="utf-8")
        toolbar_index = template.index('class="wo-toolbar"')
        scroll_index = template.index('class="wo-content-scroll"')
        form_index = template.index('id="wo-form"')
        history_index = template.index('class="wo-history"')
        self.assertLess(toolbar_index, scroll_index)
        self.assertLess(scroll_index, form_index)
        self.assertLess(form_index, history_index)
        self.assertIn('form="wo-form"', template)

    def test_mobile_scroll_region_is_the_only_tadilat_content_scroller(self):
        from pathlib import Path

        stylesheet = (
            Path(__file__).resolve().parent
            / "static" / "hotel" / "tadilat.css"
        ).read_text(encoding="utf-8")
        mobile_rules = stylesheet.split(
            "/* Mobile: keep the page heading", 1
        )[1]
        self.assertIn(".work-orders-page {", mobile_rules)
        self.assertIn("height:calc(100dvh - 140px)", mobile_rules)
        self.assertIn("overflow:hidden", mobile_rules)
        self.assertIn(".work-orders-page .wo-content-scroll", mobile_rules)
        self.assertIn("overflow-y:auto", mobile_rules)
        self.assertIn("overscroll-behavior:contain", mobile_rules)
