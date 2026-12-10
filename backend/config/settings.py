"""Django settings for ProjectAlpha backend."""

from datetime import timedelta
import os

from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE pairs from a local .env file if present."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BASE_DIR / ".env")

TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"
MONGODB_URI = os.environ.get("MONGODB_URI", "").strip()
MONGODB_DB_NAME = os.environ.get("MONGODB_DB_NAME", "ProjectAlpha").strip() or "ProjectAlpha"

IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
_IS_VERCEL = IS_VERCEL

# MongoDB Atlas is the system of record whenever sync is enabled: always on
# Vercel, and locally only when MONGO_SYNC=1 (so local experiments never write
# into the production database by accident). See sales/mongo.py.
MONGO_SYNC_ENABLED = bool(MONGODB_URI) and not TESTING and (
    IS_VERCEL or os.environ.get("MONGO_SYNC", "").strip() == "1"
)
if IS_VERCEL and not MONGODB_URI:
    raise ImproperlyConfigured(
        "MONGODB_URI must be set on Vercel; it is the only persistent storage."
    )

# The secret key signs login tokens; the public fallback must never be used in production.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    if IS_VERCEL:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set in the Vercel environment.")
    # Local development only: one random key, created once and kept in a
    # git-ignored file, so logins survive restarts. Never a fixed value in source.
    _dev_key_file = BASE_DIR / ".dev_secret_key"
    if _dev_key_file.is_file():
        SECRET_KEY = _dev_key_file.read_text(encoding="utf-8").strip()
    else:
        import secrets as _secrets

        SECRET_KEY = _secrets.token_urlsafe(50)
        _dev_key_file.write_text(SECRET_KEY, encoding="utf-8")

DEBUG = os.environ.get(
    "DJANGO_DEBUG",
    "False" if _IS_VERCEL else "True",
).lower() in ("1", "true", "yes")

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,.vercel.app").split(",")

VERCEL_URL = os.environ.get("VERCEL_URL", "").strip()
VERCEL_PROJECT_PRODUCTION_URL = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "").strip()

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "accounts",
    "sales",
]

MIDDLEWARE = [
    # Compress JSON for slow mobile data, and answer unchanged GETs with 304.
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.http.ConditionalGetMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "sales.middleware.MongoPullMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# SQLite is the working database. With Atlas sync enabled it is only a
# disposable per-instance cache, rebuilt from Atlas on startup, so it uses its
# own file and never touches the local-dev db.sqlite3.
if IS_VERCEL:
    _SQLITE_PATH = Path("/tmp/db.sqlite3")
elif MONGO_SYNC_ENABLED:
    _SQLITE_PATH = BASE_DIR / "mongo_cache.sqlite3"
else:
    # SQLITE_PATH lets tests/tools run against a copy instead of the dev database.
    _SQLITE_PATH = Path(os.environ.get("SQLITE_PATH") or BASE_DIR / "db.sqlite3")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": _SQLITE_PATH,
        # Each request is one transaction, so a failed Atlas write rolls back
        # the local change too (see config/exceptions.py).
        "ATOMIC_REQUESTS": True,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
STORAGES = {
    "default": {
        "BACKEND": (
            "sales.storage.MongoMediaStorage"
            if MONGO_SYNC_ENABLED
            else "django.core.files.storage.FileSystemStorage"
        ),
    },
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Customer emails (Gmail SMTP with an app password, set in environment variables only).
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "").strip()
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "").strip() or EMAIL_HOST_USER or "noreply@localhost"
# On Vercel the SMTP backend is always used, so a missing login fails loudly instead of
# pretending the email was sent. Locally, without credentials, emails print to the console.
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if (EMAIL_HOST_USER or IS_VERCEL)
    else "django.core.mail.backends.console.EmailBackend"
)
# Emails are sent while the customer or staff member waits. Never let a slow mail server hang the request.
EMAIL_TIMEOUT = 10
# Base address of the public website, used to build tracking links in emails.
def _default_site_url() -> str:
    """Used only when SITE_URL is not set: this deployment's own address on Vercel, localhost otherwise."""
    if IS_VERCEL:
        if os.environ.get("VERCEL_ENV") == "production" and VERCEL_PROJECT_PRODUCTION_URL:
            return f"https://{VERCEL_PROJECT_PRODUCTION_URL}"
        host = os.environ.get("VERCEL_BRANCH_URL", "").strip() or VERCEL_URL
        if host:
            return f"https://{host}"
    return "http://localhost:5173"


SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/") or _default_site_url()
# Where the thank-you email asks customers to leave a rating (the shop's Google Maps listing).
REVIEW_URL = os.environ.get("REVIEW_URL", "").strip() or "https://maps.app.goo.gl/673u8NawxmcCz8SaA"

_default_cors = "http://localhost:5173,http://127.0.0.1:5173"
if VERCEL_PROJECT_PRODUCTION_URL:
    _default_cors += f",https://{VERCEL_PROJECT_PRODUCTION_URL}"
if VERCEL_URL:
    _default_cors += f",https://{VERCEL_URL}"

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        _default_cors,
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True
# Idempotency-Key lets a retried checkout return the original order.
CORS_ALLOW_HEADERS = (*default_headers, "idempotency-key")
CORS_EXPOSE_HEADERS = ("Idempotent-Replayed",)

CSRF_TRUSTED_ORIGINS = [
    origin for origin in CORS_ALLOWED_ORIGINS if origin.startswith("https://")
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "accounts.authentication.CookieJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "EXCEPTION_HANDLER": "config.exceptions.api_exception_handler",
    # Per-instance soft limits (cache is per serverless instance); real login
    # brute-force protection is the Atlas-backed lockout in accounts/security.py.
    "DEFAULT_THROTTLE_CLASSES": () if TESTING else ("rest_framework.throttling.UserRateThrottle",),
    "DEFAULT_THROTTLE_RATES": {
        "user": "600/minute",
        "checkout": "60/minute",
        "login": "10/minute",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# TESTING ONLY. When set to 1, weak passwords such as admin/admin are allowed to sign in
# without the forced "change your password" step. Leave unset (off) in production.
ALLOW_WEAK_PASSWORDS = os.environ.get("ALLOW_WEAK_PASSWORDS", "").strip() == "1"

JWT_ACCESS_COOKIE_NAME = "pa_access"
JWT_REFRESH_COOKIE_NAME = "pa_refresh"
JWT_REMEMBER_COOKIE_NAME = "pa_remember"
JWT_COOKIE_SECURE = _IS_VERCEL or (not DEBUG)
JWT_COOKIE_SAMESITE = "Lax"

X_FRAME_OPTIONS = "DENY"

# HTTPS hardening on Vercel (TLS ends at Vercel's proxy, which sets X-Forwarded-Proto).
if IS_VERCEL:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 31536000
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
