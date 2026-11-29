"""Initialize ephemeral SQLite storage and restore MongoDB data on Vercel cold starts."""

import os
import threading

_init_lock = threading.Lock()
_initialized = False


def ensure_vercel_db() -> None:
    """Run migrations, seed default users, and restore Atlas data once per Vercel instance."""
    global _initialized
    if _initialized or not (os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV")):
        return

    with _init_lock:
        if _initialized:
            return
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.db import connection

        table_names = connection.introspection.table_names()
        if get_user_model()._meta.db_table not in table_names:
            call_command("migrate", interactive=False, verbosity=0)
            call_command("seed_default_users", verbosity=0)
            try:
                from sales.mongo import restore_from_mongo

                restore_from_mongo()
            except Exception:
                pass
        _initialized = True
