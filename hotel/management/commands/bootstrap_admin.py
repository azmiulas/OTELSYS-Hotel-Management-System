import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Create the first Django administrator from environment variables."

    def handle(self, *args, **options):
        # DatabaseCache needs its table before the web workers start.
        with connection.cursor():
            tables = connection.introspection.table_names()
        if "otelsys_cache" not in tables:
            call_command("createcachetable", "otelsys_cache", verbosity=0)

        User = get_user_model()
        if User.objects.filter(is_superuser=True).exists():
            self.stdout.write("An administrator already exists; bootstrap skipped.")
            return

        username = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_USERNAME", "").strip()
        email = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_EMAIL", "").strip()
        password = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_PASSWORD", "")
        if not username or not password:
            raise CommandError(
                "Set DJANGO_BOOTSTRAP_ADMIN_USERNAME and "
                "DJANGO_BOOTSTRAP_ADMIN_PASSWORD before starting the service."
            )
        if User.objects.filter(username=username).exists():
            raise CommandError(f"Username {username!r} already exists without administrator access.")

        candidate = User(username=username, email=email)
        try:
            validate_password(password, user=candidate)
        except ValidationError as error:
            raise CommandError("; ".join(error.messages)) from error

        User.objects.create_superuser(username=username, email=email, password=password)
        self.stdout.write("Initial administrator created.")
