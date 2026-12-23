from .tenant import get_current_database


class HotelDatabaseRouter:
    """Route central registry and hotel operations to their own databases."""

    def db_for_read(self, model, **hints):
        if model._meta.app_label == "management":
            return "management"
        if model._meta.app_label == "hotel":
            return get_current_database()
        return None

    def db_for_write(self, model, **hints):
        if model._meta.app_label == "management":
            return "management"
        if model._meta.app_label == "hotel":
            return get_current_database()
        return None

    def allow_relation(self, obj1, obj2, **hints):
        labels = {obj1._meta.app_label, obj2._meta.app_label}
        if labels.intersection({"management", "hotel"}):
            db1, db2 = obj1._state.db, obj2._state.db
            return db1 == db2 if db1 and db2 else None
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label == "management":
            return db == "management"
        if app_label == "hotel":
            return db != "management"
        return None
