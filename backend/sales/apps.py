"""App configuration for sales."""

from django.apps import AppConfig


class SalesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "sales"

    def ready(self):
        import mimetypes

        # Not in every OS's MIME table (e.g. Windows); uploads are stored as WebP.
        mimetypes.add_type("image/webp", ".webp")
        from . import signals  # noqa: F401
