"""URL configuration for ProjectAlpha backend."""

import mimetypes
import posixpath
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.core.files.storage import default_storage
from django.http import Http404, HttpResponse
from django.urls import include, path, re_path
from django.views.static import serve


def serve_media(request, path):
    """Serve uploaded media from the active storage, falling back to bundled backend/media."""
    # Normalise first, so "./receipts/x", "shop/../receipts/x" or "Receipts/x" can't get past the check.
    path = posixpath.normpath(path.replace("\\", "/")).lstrip("/")
    if path in ("", ".") or path == ".." or path.startswith("../"):
        raise Http404("Media file not found.")
    # Payment screenshots are private: only staff reach them, through an authenticated endpoint.
    if path.lower() == "receipts" or path.lower().startswith("receipts/"):
        raise Http404("Media file not found.")
    get_content_type = getattr(default_storage, "get_content_type", None)
    if get_content_type is not None:
        # Database-backed storage (shared across serverless instances).
        try:
            with default_storage.open(path) as fh:
                data = fh.read()
        except FileNotFoundError:
            data = None
        if data is not None:
            content_type = (
                get_content_type(path)
                or mimetypes.guess_type(path)[0]
                or "application/octet-stream"
            )
            response = HttpResponse(data, content_type=content_type)
            response["Cache-Control"] = "public, max-age=604800"
            return response
    else:
        primary = Path(settings.MEDIA_ROOT) / path
        if primary.is_file():
            response = serve(request, path, document_root=settings.MEDIA_ROOT)
            response["Cache-Control"] = "public, max-age=604800"
            return response

    fallback_root = Path(settings.BASE_DIR) / "media"
    if (fallback_root / path).is_file():
        response = serve(request, path, document_root=fallback_root)
        response["Cache-Control"] = "public, max-age=604800"
        return response
    raise Http404("Media file not found.")


urlpatterns = [
    path("api/auth/", include("accounts.urls")),
    path("api/sales/", include("sales.urls")),
    re_path(r"^media/(?P<path>.*)$", serve_media),
]

# Django's admin site is for local development only; it is not served in production.
if not settings.IS_VERCEL:
    urlpatterns.insert(0, path("django-admin/", admin.site.urls))
