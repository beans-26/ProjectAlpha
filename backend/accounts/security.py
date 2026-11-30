"""Login lockout and refresh-token revocation shared by every server instance.

With Atlas sync enabled (production) the state lives in MongoDB Atlas so it
holds across all serverless instances and survives cold starts; TTL indexes
delete expired entries automatically, so these collections stay tiny.
Locally (no sync) Django's cache is used.
"""

import logging
from datetime import datetime, timedelta, timezone

from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError

logger = logging.getLogger(__name__)

MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)

COLL_LOGIN_FAILURES = "login_failures"
COLL_REVOKED_TOKENS = "revoked_tokens"

_indexes_ready = False


def _atlas():
    from sales import mongo

    if not mongo.is_sync_enabled():
        return None
    db = mongo.get_mongo_db()
    global _indexes_ready
    if db is not None and not _indexes_ready:
        db[COLL_LOGIN_FAILURES].create_index("expires", expireAfterSeconds=0)
        db[COLL_REVOKED_TOKENS].create_index("expires", expireAfterSeconds=0)
        _indexes_ready = True
    return db


def _now():
    return datetime.now(timezone.utc)


def _key(username: str) -> str:
    return (username or "").strip().lower()[:150]


# --------------------------------------------------------------------------- #
# Login lockout
# --------------------------------------------------------------------------- #


def is_locked_out(username: str) -> bool:
    key = _key(username)
    if not key:
        return False
    db = _atlas()
    if db is None:
        return cache.get(f"login-fail:{key}", 0) >= MAX_FAILED_LOGINS
    try:
        doc = db[COLL_LOGIN_FAILURES].find_one({"_id": key})
    except Exception:
        logger.warning("Lockout check failed; allowing attempt", exc_info=True)
        return False
    if not doc or doc.get("n", 0) < MAX_FAILED_LOGINS:
        return False
    expires = doc.get("expires")
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires is None or expires > _now()


def record_failed_login(username: str) -> None:
    key = _key(username)
    if not key:
        return
    db = _atlas()
    if db is None:
        cache_key = f"login-fail:{key}"
        cache.add(cache_key, 0, int(LOCKOUT.total_seconds()))
        try:
            cache.incr(cache_key)
        except ValueError:
            cache.set(cache_key, 1, int(LOCKOUT.total_seconds()))
        return
    try:
        # Every failure pushes the expiry out: the lock lasts LOCKOUT after the last try.
        db[COLL_LOGIN_FAILURES].update_one(
            {"_id": key}, {"$inc": {"n": 1}, "$set": {"expires": _now() + LOCKOUT}}, upsert=True
        )
    except Exception:
        logger.warning("Could not record failed login", exc_info=True)


def clear_failed_logins(username: str) -> None:
    key = _key(username)
    db = _atlas()
    if db is None:
        cache.delete(f"login-fail:{key}")
        return
    try:
        db[COLL_LOGIN_FAILURES].delete_one({"_id": key})
    except Exception:
        logger.warning("Could not clear failed logins", exc_info=True)


# --------------------------------------------------------------------------- #
# Weak / default passwords
# --------------------------------------------------------------------------- #


def is_weak_password(password: str, user) -> bool:
    """True for passwords Django's validators reject (e.g. admin/admin, 12345678)."""
    try:
        validate_password(password, user=user)
    except ValidationError:
        return True
    return False


# --------------------------------------------------------------------------- #
# Refresh-token revocation (logout / rotation)
# --------------------------------------------------------------------------- #


def revoke_refresh_token(jti: str, expires_at) -> None:
    """Remember a logged-out / rotated refresh token on every instance."""
    db = _atlas()
    if db is None or not jti:
        return  # local: simplejwt's own blacklist table is enough
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    try:
        db[COLL_REVOKED_TOKENS].update_one(
            {"_id": jti}, {"$set": {"expires": expires_at or _now() + timedelta(days=7)}}, upsert=True
        )
    except Exception:
        logger.warning("Could not store revoked token", exc_info=True)


def is_refresh_token_revoked(jti: str) -> bool:
    db = _atlas()
    if db is None or not jti:
        return False
    try:
        return db[COLL_REVOKED_TOKENS].count_documents({"_id": jti}, limit=1) > 0
    except Exception:
        # Fail closed: a refresh can simply be retried, a revoked token must not slip through.
        logger.warning("Revocation check failed; refusing refresh", exc_info=True)
        return True
