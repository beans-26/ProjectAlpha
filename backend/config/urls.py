"""URL configuration for ProjectAlpha backend."""

from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve


def serve_media(request, path):
    """Serve uploaded media from MEDIA_ROOT, falling back to bundled backend/media."""
    primary = Path(settings.MEDIA_ROOT) / path
    if primary.exists():
        return serve(request, path, document_root=settings.MEDIA_ROOT)
    fallback_root = Path(settings.BASE_DIR) / "media"
    return serve(request, path, document_root=fallback_root)


urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/sales/", include("sales.urls")),
    re_path(r"^media/(?P<path>.*)$", serve_media),
]
