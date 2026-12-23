from contextvars import ContextVar


_current_database = ContextVar("otelsys_current_hotel_database", default=None)


def get_current_database():
    return _current_database.get()


def set_current_database(alias):
    return _current_database.set(alias)


def reset_current_database(token):
    _current_database.reset(token)
