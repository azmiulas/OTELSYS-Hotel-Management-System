import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from hotel.models import Room


class Command(BaseCommand):
    help = "Import the Aston Hotel Taksim room inventory into the selected hotel database."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="aston")
        parser.add_argument("--file", default="deployment/inventory/aston_hotel_rooms.json")

    def handle(self, *args, **options):
        alias = options["database"]
        if alias == "default":
            raise CommandError("Refusing to import Aston inventory into the default/Cheya database.")
        path = Path(options["file"])
        if not path.is_absolute():
            path = Path.cwd() / path
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError(f"Cannot read inventory specification: {exc}") from exc

        records = payload.get("room_records", [])
        if len(records) != 22:
            raise CommandError(f"Expected 22 room records, found {len(records)}.")
        if sum(bool(item["fields"]["licensed"]) for item in records) != 20:
            raise CommandError("Inventory must contain exactly 20 licensed rooms.")
        numbers = [item["fields"]["room_number"] for item in records]
        if len(set(numbers)) != 22:
            raise CommandError("Room numbers must be unique.")

        with transaction.atomic(using=alias):
            for item in records:
                fields = item["fields"]
                Room.objects.using(alias).update_or_create(
                    number=fields["room_number"],
                    defaults={
                        "room_type": fields["room_type"],
                        "licensed": fields["licensed"],
                        "online_channel_enabled": fields["online_channel_enabled"],
                        "bed_configuration": fields["bed_configuration"],
                        "balcony": fields["balcony"],
                        "terrace": fields["terrace"],
                        "smoking_area": fields["smoking_area"],
                        "extra_bed_allowed": fields["extra_bed_allowed"],
                        "max_occupancy": fields["max_occupancy"],
                        "inventory_notes": fields["notes"],
                    },
                )
        actual = Room.objects.using(alias).count()
        if actual != 22:
            raise CommandError(f"Aston database contains {actual} rooms after import; expected exactly 22.")
        self.stdout.write(self.style.SUCCESS("Aston inventory imported: 22 rooms (20 licensed, 2 unlicensed)."))
