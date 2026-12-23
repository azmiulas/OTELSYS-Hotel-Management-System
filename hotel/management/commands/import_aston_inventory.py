import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

from hotel.models import AstonRoomMetadata, Room


class Command(BaseCommand):
    help = "Import the 22-room Aston Hotel inventory into the isolated Aston database."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="aston")

    def handle(self, *args, **options):
        alias = options["database"]
        if alias != "aston":
            raise CommandError("Aston inventory may only be imported into the 'aston' database.")
        if alias not in settings.DATABASES:
            raise CommandError("DATABASE_URL_ASTON is not configured; Aston import stopped.")
        if connections[alias].vendor != "postgresql":
            raise CommandError("The Aston inventory import requires the Aston PostgreSQL database.")

        inventory_path = settings.BASE_DIR / "deployment" / "inventory" / "aston_hotel_rooms.json"
        try:
            inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError(f"Cannot read Aston inventory specification: {exc}") from exc

        records = inventory.get("room_records", [])
        if len(records) != 22:
            raise CommandError(f"Expected exactly 22 Aston rooms; found {len(records)}.")

        room_numbers = {item["fields"]["room_number"] for item in records}
        if len(room_numbers) != 22 or not {"601", "602"}.issubset(room_numbers):
            raise CommandError("Aston inventory contains duplicate or missing room numbers.")

        unlicensed = {
            item["fields"]["room_number"]
            for item in records
            if not item["fields"].get("licensed", True)
        }
        if unlicensed != {"601", "602"}:
            raise CommandError("Only rooms 601 and 602 may be marked unlicensed.")

        licensed_count = sum(item["fields"].get("licensed", True) for item in records)
        if licensed_count != 20:
            raise CommandError(f"Expected 20 licensed rooms; found {licensed_count}.")

        with transaction.atomic(using=alias):
            for item in records:
                fields = item["fields"]
                room, _ = Room.objects.using(alias).update_or_create(
                    number=fields["room_number"],
                    defaults={"room_type": fields["room_type"]},
                )
                AstonRoomMetadata.objects.using(alias).update_or_create(
                    room_id=room.pk,
                    defaults={
                        "licensed": fields.get("licensed", True),
                        "online_channel_enabled": fields.get("online_channel_enabled", True),
                        "bed_configuration": fields.get("bed_configuration", ""),
                        "balcony": fields.get("balcony", False),
                        "terrace": fields.get("terrace", False),
                        "smoking_area": fields.get("smoking_area", False),
                        "extra_bed_allowed": fields.get("extra_bed_allowed", False),
                        "max_occupancy": fields.get("max_occupancy"),
                        "notes": fields.get("notes", ""),
                    },
                )

        imported = Room.objects.using(alias).count()
        metadata_count = AstonRoomMetadata.objects.using(alias).count()
        unlicensed_after = set(
            AstonRoomMetadata.objects.using(alias)
            .filter(licensed=False)
            .values_list("room__number", flat=True)
        )
        licensed_after = AstonRoomMetadata.objects.using(alias).filter(licensed=True).count()
        unlicensed_online = AstonRoomMetadata.objects.using(alias).filter(
            licensed=False, online_channel_enabled=True,
        ).exists()
        if (
            imported != 22
            or metadata_count != 22
            or licensed_after != 20
            or unlicensed_after != {"601", "602"}
            or unlicensed_online
        ):
            raise CommandError(
                "Post-import verification failed: "
                f"{imported} rooms, {metadata_count} metadata rows, "
                f"{licensed_after} licensed, unlicensed={sorted(unlicensed_after)}."
            )
        self.stdout.write(self.style.SUCCESS(
            "Aston inventory verified: 22 rooms (20 licensed, 2 unlicensed: 601/602)."
        ))
