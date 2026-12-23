from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from management.models import Hotel


class Command(BaseCommand):
    help = "Register Aston Hotel Taksim in the central management database."

    def handle(self, *args, **options):
        if "management" not in connections.databases:
            raise CommandError("MANAGEMENT_DATABASE_URL is not configured.")
        if "aston" not in connections.databases:
            raise CommandError("DATABASE_URL_ASTON is not configured; refusing registration.")
        hotel, created = Hotel.objects.using("management").update_or_create(
            slug="aston",
            defaults={
                "name": "Aston Hotel Taksim",
                "database_alias": "aston",
                "connection_env": "DATABASE_URL_ASTON",
                "is_active": True,
            },
        )
        action = "registered" if created else "updated"
        self.stdout.write(self.style.SUCCESS(f"Aston Hotel Taksim {action} in management DB."))
