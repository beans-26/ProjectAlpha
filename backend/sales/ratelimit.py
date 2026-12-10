"""Rate limits for public endpoints, shared across serverless instances.

Counts live in MongoDB Atlas (collection ``rate_limits``, expired by a TTL index)
when Atlas sync is on, so every instance sees the same count. Without Atlas
(local development, tests) the Django cache is used instead. Client IP
addresses are hashed before they are stored.
"""

import hashlib
import logging
import time
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.core.cache import cache

from .mongo import _db_or_raise, _pymongo_errors, is_sync_enabled

logger = logging.getLogger(__name__)
COLL_RATE_LIMITS = "rate_limits"
_ttl_ready = False


def client_ip(request) -> str:
    """The caller's IP address, taken only from a source the caller cannot fake.

    On Vercel, the edge proxy writes the real client address into its own headers (a value sent
    by the caller is replaced). Anywhere else there is no trusted proxy, so the address of the
    direct connection is used. The first X-Forwarded-For entry is never trusted: the caller
    controls it, and trusting it would let anyone skip every rate limit.
    """
    meta = request.META
    if getattr(settings, "IS_VERCEL", False):
        for header in ("HTTP_X_VERCEL_FORWARDED_FOR", "HTTP_X_REAL_IP"):
            value = meta.get(header, "").split(",")[0].strip()
            if value:
                return value
    return meta.get("REMOTE_ADDR", "") or "unknown"


def _hash(value: str) -> str:
    return hashlib.sha256(f"{settings.SECRET_KEY}:{value}".encode()).hexdigest()[:32]


def _bucket_key(scope: str, subject: str, window_seconds: int) -> tuple[str, int]:
    bucket = int(time.time()) // window_seconds
    return f"{scope}:{_hash(subject)}:{bucket}", bucket


def _ensure_ttl_index(db):
    global _ttl_ready
    if not _ttl_ready:
        db[COLL_RATE_LIMITS].create_index("expires_at", expireAfterSeconds=0)
        _ttl_ready = True


def hit(scope: str, subject: str, limit: int, window_seconds: int) -> bool:
    """Count one request. Returns False once ``limit`` is exceeded within the window."""
    key, bucket = _bucket_key(scope, subject, window_seconds)
    if is_sync_enabled():
        try:
            db = _db_or_raise()
            _ensure_ttl_index(db)
            expires = datetime.fromtimestamp((bucket + 2) * window_seconds, dt_timezone.utc)
            doc = db[COLL_RATE_LIMITS].find_one_and_update(
                {"_id": key},
                {"$inc": {"count": 1}, "$setOnInsert": {"expires_at": expires}},
                upsert=True,
                return_document=True,
            )
            return int(doc["count"]) <= limit
        except _pymongo_errors():
            # Fail open: a counter outage must not block customers from ordering.
            logger.warning("Rate limit store unavailable; allowing request", exc_info=True)
            return True
    count = cache.get_or_set(key, 0, timeout=window_seconds * 2)
    cache.incr(key)
    return count + 1 <= limit


def allow_request(request, scope: str, limit: int, window_seconds: int, extra: str = "") -> bool:
    """True when this client (and, if given, this ``extra`` subject) is under the limit."""
    if not hit(scope, client_ip(request), limit, window_seconds):
        return False
    if extra and not hit(f"{scope}-subject", extra, limit * 4, window_seconds):
        return False
    return True
