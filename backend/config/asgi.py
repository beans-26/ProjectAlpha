"""ASGI config for ProjectAlpha backend."""

import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_asgi_application()

from config.startup import ensure_database_ready  # noqa: E402

ensure_database_ready()
