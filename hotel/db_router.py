from django.conf import settings

from .tenant_context import get_current_database


class TenantDatabaseRouter:
    """Route operational ORM reads/writes to the selected hotel's database."""

    OPERATIONAL_DATABASES = {"default", "aston"}

    def db_for_read(self, model, **hints):
        alias = get_current_database()
        return alias if alias in settings.DATABASES else "default"

    def db_for_write(self, model, **hints):
        alias = get_current_database()
        return alias if alias in settings.DATABASES else "default"

    def allow_relation(self, obj1, obj2, **hints):
        db1 = obj1._state.db
        db2 = obj2._state.db
        if db1 and db2:
            return db1 == db2
        # Django checks relations while constructing a new, unsaved model
        # instance (for example AstonRoomMetadata(room=room)). Permit that
        # relation only when the persisted object belongs to an operational
        # hotel database. Two persisted objects from different DBs are denied.
        known_db = db1 or db2
        if known_db:
            return known_db in self.OPERATIONAL_DATABASES and known_db in settings.DATABASES
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == "management":
            return False
        if model_name == "astonroommetadata":
            return db == "aston"
        return db in {"default", "aston"}
