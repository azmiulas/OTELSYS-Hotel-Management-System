import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections


def _enabled(name):
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


class Command(BaseCommand):
    help = "Create the first administrator and optionally prepare configured hotel databases."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")

    def handle(self, *args, **options):
        alias = options["database"]
        if alias not in connections.databases:
            raise CommandError(f"Unknown database alias: {alias}")

        # The default service start command calls this after migrating Cheya.
        # Optional tenant preparation is explicitly controlled by Render flags.
        if alias == "default" and _enabled("OTELSYS_MIGRATE_TENANTS"):
            for tenant_alias in sorted(
                set(getattr(settings, "TENANT_DATABASE_ALIASES", {"default"})) - {"default"}
            ):
                if tenant_alias in connections.databases:
                    self.stdout.write(f"Applying migrations to {tenant_alias}...")
                    call_command("migrate", database=tenant_alias, interactive=False)

        self._ensure_database_admin(alias)

        if alias != "default":
            return

        if _enabled("OTELSYS_BOOTSTRAP_ALL_TENANTS"):
            for tenant_alias in sorted(
                set(getattr(settings, "TENANT_DATABASE_ALIASES", {"default"})) - {"default"}
            ):
                if tenant_alias in connections.databases:
                    self._ensure_database_admin(tenant_alias)

        if _enabled("OTELSYS_IMPORT_ASTON_INVENTORY") and "aston" in connections.databases:
            call_command("import_aston_inventory", database="aston")

    def _ensure_database_admin(self, alias):
        db = connections[alias]
        # DatabaseCache needs its table before the web workers start.
        with db.cursor():
            tables = db.introspection.table_names()
        if "otelsys_cache" not in tables:
            call_command("createcachetable", "otelsys_cache", database=alias, verbosity=0)

        User = get_user_model()
        users = User.objects.db_manager(alias)
        if users.filter(is_superuser=True).exists():
            self.stdout.write(f"An administrator already exists in {alias}; bootstrap skipped.")
            return

        username = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_USERNAME", "").strip()
        email = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_EMAIL", "").strip()
        password = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_PASSWORD", "")
        if not username or not password:
            raise CommandError(
                "Set DJANGO_BOOTSTRAP_ADMIN_USERNAME and "
                "DJANGO_BOOTSTRAP_ADMIN_PASSWORD before starting the service."
            )
        if users.filter(username=username).exists():
            raise CommandError(
                f"Username {username!r} already exists in {alias} without administrator access."
            )

        candidate = User(username=username, email=email)
        try:
            validate_password(password, user=candidate)
        except ValidationError as error:
            raise CommandError("; ".join(error.messages)) from error

        users.create_superuser(username=username, email=email, password=password)
        self.stdout.write(self.style.SUCCESS(f"Initial administrator created in {alias}."))
