"""Keep this instance's local cache in step with MongoDB Atlas."""

from config.startup import ensure_database_ready

from .mongo import pull_changes
from .online_sync import pull_online_changes


class MongoPullMiddleware:
    """Before each API request, pull documents other instances changed in Atlas."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith("/api/"):
            ensure_database_ready()
            pull_changes()
            pull_online_changes()
        return self.get_response(request)
