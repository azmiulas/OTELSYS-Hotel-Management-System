from django.core.exceptions import ImproperlyConfigured
from django.db import models


class Hotel(models.Model):
    """Central registry only; operational records live in the hotel's own DB."""
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=60, unique=True)
    database_alias = models.CharField(max_length=64, unique=True)
    connection_env = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def resolve_database(self):
        from django.conf import settings
        from django.db import connections
        from django.db.utils import ConnectionDoesNotExist

        try:
            config = settings.DATABASES[self.database_alias]
        except KeyError as exc:
            raise ImproperlyConfigured(
                f"Hotel database alias '{self.database_alias}' is not configured."
            ) from exc
        if not config.get("NAME"):
            raise ImproperlyConfigured(f"Hotel database '{self.database_alias}' has no NAME.")
        try:
            connections[self.database_alias]
        except ConnectionDoesNotExist as exc:
            raise ImproperlyConfigured(
                f"Hotel database '{self.database_alias}' is unavailable."
            ) from exc
        return self.database_alias
