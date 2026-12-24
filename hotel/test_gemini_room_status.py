from datetime import date

from django.test import TestCase

from .gemini_service import answer_room_status_request
from .models import Room


class GeminiVacantRoomStatusFormattingTests(TestCase):
    def test_vacant_room_status_uses_real_line_breaks(self):
        room = Room.objects.create(
            number="GEMINI-FREE-TEST",
            room_type="STD",
            housekeeping_status=Room.HousekeepingStatus.CLEAN,
        )

        answer = answer_room_status_request(
            room.number,
            service_date=date(2026, 12, 24),
        )

        self.assertIn("GEMINI-FREE-TEST numaralı oda:", answer)
        self.assertIn("\nTemizlik:", answer)
        self.assertIn("\nServis/OOO kontrolü:", answer)
        self.assertNotIn("\\n", answer)
