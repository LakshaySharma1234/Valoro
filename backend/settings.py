import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent
DEVELOPMENT = os.getenv("VALORO_ENV", "development") == "development"
DEBUG = DEVELOPMENT
PUBLIC_ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://127.0.0.1:3000" if DEVELOPMENT else "").rstrip("/")
origin = urlsplit(PUBLIC_ORIGIN)
if not DEVELOPMENT and (origin.scheme != "https" or not origin.hostname or origin.path or origin.query or origin.fragment or origin.username):
    raise ImproperlyConfigured("PUBLIC_ORIGIN must be the public HTTPS origin.")
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY") or (
    "local-development-valoro-key-not-for-other-environments" if DEVELOPMENT else ""
)
if not DEVELOPMENT and len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("Set a private DJANGO_SECRET_KEY with at least 50 characters.")
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"] if DEVELOPMENT else [origin.hostname]
CSRF_TRUSTED_ORIGINS = [PUBLIC_ORIGIN]
if DEVELOPMENT:
    CSRF_TRUSTED_ORIGINS += ["http://localhost:3000"]
SECURE_PROXY_SSL_HEADER = None if DEVELOPMENT else ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEVELOPMENT
SECURE_HSTS_SECONDS = 0 if DEVELOPMENT else 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_PRELOAD = not DEVELOPMENT
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_HTTPONLY = True
SESSION_SAVE_EVERY_REQUEST = False
CSRF_FAILURE_VIEW = "commerce.api.csrf_failure"
X_FRAME_OPTIONS = "DENY"
ROOT_URLCONF = "urls"
WSGI_APPLICATION = "wsgi.application"
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "commerce",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware", "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request", "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv("POSTGRES_DB", "valoro" if DEVELOPMENT else ""),
    "USER": os.getenv("POSTGRES_USER", "valoro" if DEVELOPMENT else ""),
    "PASSWORD": os.getenv("POSTGRES_PASSWORD", "valoro" if DEVELOPMENT else ""),
    "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1" if DEVELOPMENT else ""),
    "PORT": os.getenv("POSTGRES_PORT", "5432"),
    "OPTIONS": {"sslmode": os.getenv("POSTGRES_SSLMODE", "prefer" if DEVELOPMENT else "verify-full"),
                **({"sslrootcert": os.environ["POSTGRES_SSLROOTCERT"]} if "POSTGRES_SSLROOTCERT" in os.environ else {})},
    "CONN_MAX_AGE": 0 if DEVELOPMENT else 60,
    "CONN_HEALTH_CHECKS": True,
}}
if not DEVELOPMENT and not all(DATABASES["default"][name] for name in ("NAME", "USER", "PASSWORD", "HOST")):
    raise ImproperlyConfigured("Set managed PostgreSQL connection settings.")
AUTH_USER_MODEL = "commerce.User"
AUTH_PASSWORD_VALIDATORS = [{"NAME": f"django.contrib.auth.password_validation.{name}"} for name in (
    "UserAttributeSimilarityValidator", "MinimumLengthValidator", "CommonPasswordValidator", "NumericPasswordValidator",
)]
USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/django-static/"
STATIC_ROOT = os.getenv("STATIC_ROOT", BASE_DIR / "staticfiles")
MEDIA_URL = "/media/"
MEDIA_ROOT = os.getenv("MEDIA_ROOT", BASE_DIR / "media")
FILE_UPLOAD_PERMISSIONS = 0o644
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend" if DEVELOPMENT else "django.core.mail.backends.smtp.EmailBackend"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL") or "Valoro <orders@example.test>"
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 10
CHECKOUT_ENABLED = os.getenv("CHECKOUT_ENABLED", "1" if DEVELOPMENT else "0") == "1"
RESERVATION_MINUTES = int(os.getenv("RESERVATION_MINUTES", "15"))
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "commerce.api.exception_handler",
}
