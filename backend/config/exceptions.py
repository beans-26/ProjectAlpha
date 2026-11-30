"""DRF exception handling."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler, set_rollback


def api_exception_handler(exc, context):
    """Turn failed MongoDB Atlas writes into a 503 and roll back the local change."""
    from sales.mongo import MongoSyncError

    if isinstance(exc, MongoSyncError):
        set_rollback()
        return Response(
            {"detail": "Could not save to the database. Please check the connection and try again."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return exception_handler(exc, context)
