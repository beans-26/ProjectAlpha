"""WSGI config for ProjectAlpha backend."""

import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

if os.environ.get("VERCEL"):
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
