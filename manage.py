#!/usr/bin/env python
import os
import sys


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import call_command, execute_from_command_line
    from django.conf import settings

    # Render's existing start command is "manage.py migrate --noinput".
    # When enabled, migrate each isolated hotel DB; never include the central
    # management DB. Ordinary local/explicit --database invocations stay standard.
    migrate_all_tenants = (
        len(sys.argv) > 1
        and sys.argv[1] == "migrate"
        and os.environ.get("OTELSYS_MIGRATE_TENANTS", "").lower() in {"1", "true", "yes"}
        and not any(arg == "--database" or arg.startswith("--database=") for arg in sys.argv[2:])
    )
    bootstrap_all_tenants = (
        len(sys.argv) > 1
        and sys.argv[1] == "bootstrap_admin"
        and os.environ.get("OTELSYS_BOOTSTRAP_ALL_TENANTS", "").lower() in {"1", "true", "yes"}
        and not any(arg == "--database" or arg.startswith("--database=") for arg in sys.argv[2:])
    )
    if migrate_all_tenants or bootstrap_all_tenants:
        import django
        django.setup()

    if migrate_all_tenants:
        for alias in ("default", "aston"):
            if alias in settings.DATABASES:
                call_command("migrate", *sys.argv[2:], database=alias)
        if "aston" in settings.DATABASES and os.environ.get("OTELSYS_IMPORT_ASTON_INVENTORY", "").lower() in {"1", "true", "yes"}:
            call_command("import_aston_inventory", database="aston")
    elif bootstrap_all_tenants:
        for alias in ("default", "aston"):
            if alias in settings.DATABASES:
                call_command("bootstrap_admin", database=alias)
    else:
        execute_from_command_line(sys.argv)
