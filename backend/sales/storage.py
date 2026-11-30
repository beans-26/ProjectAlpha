"""Django storage backend that keeps uploaded files (product images) in MongoDB Atlas.

Serverless instances have no persistent, shared disk, so uploads written to
``/tmp`` would vanish and be invisible to other instances.
"""

import mimetypes
from io import BytesIO

from django.conf import settings
from django.core.files.base import File
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible
from django.utils.encoding import filepath_to_uri

from . import mongo


@deconstructible
class MongoMediaStorage(Storage):
    """Store each file as one document in the ``media`` collection (max ~15 MB)."""

    def _open(self, name, mode="rb"):
        doc = mongo.get_media(name)
        if doc is None:
            raise FileNotFoundError(name)
        return File(BytesIO(bytes(doc["data"])), name=name)

    def _save(self, name, content):
        if hasattr(content, "seek"):
            content.seek(0)
        data = content.read()
        if isinstance(data, str):
            data = data.encode("utf-8")
        # Never trust the uploader's Content-Type: derive it from the (server-chosen) name.
        content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        mongo.save_media(name, data, content_type)
        return name

    def exists(self, name):
        return mongo.media_exists(name)

    def delete(self, name):
        if name:
            mongo.delete_media(name)

    def size(self, name):
        doc = mongo.get_media(name)
        if doc is None:
            raise FileNotFoundError(name)
        return int(doc.get("size") or len(doc["data"]))

    def url(self, name):
        return f"{settings.MEDIA_URL}{filepath_to_uri(name)}"

    def get_content_type(self, name):
        doc = mongo.get_media(name)
        return doc.get("content_type") if doc else None
