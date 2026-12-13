import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.getenv(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


DEBUG = env_bool("DEBUG", False)

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key"
    else:
        raise RuntimeError("SECRET_KEY must be set when DEBUG is off.")

ALLOWED_HOSTS = [h.strip() for h in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "universities",
    "study",
    "studygroups",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

# ---- PostgreSQL ----
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "questudy"),
        "USER": os.getenv("DB_USER", "questudy"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "127.0.0.1"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}

# Hosted databases such as Neon need SSL: set DB_SSLMODE=require in .env.
if os.getenv("DB_SSLMODE"):
    DATABASES["default"]["OPTIONS"] = {"sslmode": os.getenv("DB_SSLMODE")}

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]

# Passwords are hashed with Django's default PBKDF2-SHA256. Length rule matches the frontend (6+).
PASSWORD_MIN_LENGTH = 6

# ---- Sessions (stored in PostgreSQL, httpOnly cookie) ----
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
TRUST_PROXY = env_bool("TRUST_PROXY", False)

# CSRF cookie must stay readable by script.js (it sends it back in the X-CSRFToken header).
CSRF_COOKIE_HTTPONLY = False

if not DEBUG:
    # Set SECURE_COOKIES=0 in .env while the site is on plain http (IP address, no domain)
    SECURE_COOKIES = env_bool("SECURE_COOKIES", True)
    SESSION_COOKIE_SECURE = SECURE_COOKIES
    CSRF_COOKIE_SECURE = SECURE_COOKIES
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # behind nginx
    if SECURE_COOKIES:
        SECURE_HSTS_SECONDS = 31536000
    SECURE_CONTENT_TYPE_NOSNIFF = True

# Rate-limit counters live in the cache. LocMem is per-process: in production with several
# gunicorn workers, switch to Redis (django.core.cache.backends.redis.RedisCache) or DatabaseCache.
REDIS_URL = os.getenv("REDIS_URL", "")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                          "LOCATION": REDIS_URL, "KEY_PREFIX": "questudy"}}
else:
    # Development only. The default MAX_ENTRIES is 300, which would silently drop chat messages.
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                          "OPTIONS": {"MAX_ENTRIES": 20000}}}

# ---- Applink (SMS + Subscription + OTP) ----
# APPLINK_MODE: "live" calls the real Applink. "console" fakes it (only allowed when DEBUG=1).
APPLINK_MODE = os.getenv("APPLINK_MODE", "console")
APPLINK_APP_ID = os.getenv("APPLINK_APP_ID", "")        # e.g. APP_019225
APPLINK_PASSWORD = os.getenv("APPLINK_PASSWORD", "")    # the API key from the approval email
APPLINK_TIMEOUT = int(os.getenv("APPLINK_TIMEOUT", "15"))
APPLINK_SMS_SEND_URL = os.getenv("APPLINK_SMS_SEND_URL", "https://api.applink.com.bd/sms/send")
APPLINK_OTP_REQUEST_URL = os.getenv("APPLINK_OTP_REQUEST_URL", "https://api.applink.com.bd/otp/request")
APPLINK_OTP_VERIFY_URL = os.getenv("APPLINK_OTP_VERIFY_URL", "https://api.applink.com.bd/otp/verify")
APPLINK_SUBSCRIPTION_URL = os.getenv("APPLINK_SUBSCRIPTION_URL", "https://api.applink.com.bd/subscription/send")

# ---- OTP ----
DEV_FIXED_OTP = os.getenv("DEV_FIXED_OTP", "") if DEBUG else ""
REQUIRE_BANGLALINK = env_bool("REQUIRE_BANGLALINK", False)
OTP_TTL_SECONDS = 300
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_SECONDS = 60
REG_TOKEN_TTL_SECONDS = 600
# ---- Email (sign-up codes go to the user's Gmail) ----
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER or "QueStudy <noreply@questudy.local>")

MEDIA_ROOT = BASE_DIR / "media"   # uploaded circular PDFs

FRONTEND_DIR = BASE_DIR / "frontend"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = False
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"  # for the admin's CSS: python manage.py collectstatic
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}


# ---- Tests only (python manage.py test) ----
# Build the temporary test database straight from the models, because the partner's tables are
# created by SQL files and the migrations cannot create them in an empty database.
import sys  # noqa: E402

if "test" in sys.argv:
    class _NoMigrations:
        def __contains__(self, item):
            return True

        def __getitem__(self, item):
            return None

    MIGRATION_MODULES = _NoMigrations()
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]   # fast hasher, tests only
    TEST_RUNNER = "config.test_runner.ManagedModelsRunner"