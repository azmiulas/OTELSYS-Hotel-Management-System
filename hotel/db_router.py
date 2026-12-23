from django.conf import settings

from .tenant_context import get_current_database


class TenantDatabaseRouter:
    """Route operational ORM reads/writes to the selected hotel's database."""

    def db_for_read(self, model, **hints):
        alias = get_current_database()
        return alias if alias in settings.DATABASES else "default"

    def db_for_write(self, model, **hints):
        alias = get_current_database()
        return alias if alias in settings.DATABASES else "default"

    def allow_relation(self, obj1, obj2, **hints):
        if obj1._state.db and obj2._state.db:
            return obj1._state.db == obj2._state.db
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == "management":
            return False
        if model_name == "astonroommetadata":
            return db == "aston"
        return db in {"default", "aston"}
