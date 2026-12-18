"""
Django settings for Savoure Restaurant project.
Hardened configuration aligned with spec/spec-security-infra.md (Zero Hardcoded Credentials,
PostgreSQL in production, Railway Volume media, Brevo SMTP, Audit Logging).
"""

import os
from pathlib import Path
from typing import Any, Literal, cast

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR: Path = Path(__file__).resolve().parent.parent

# Load environment variables from .env file (local development only)
load_dotenv(BASE_DIR / ".env")

# Security settings — Zero Hardcoded Credentials
_secret_key: str | None = os.getenv("SECRET_KEY")
if not _secret_key or not _secret_key.strip():
    raise ImproperlyConfigured(
        "SECRET_KEY environment variable is required and has no insecure fallback."
    )
SECRET_KEY: str = _secret_key.strip()

# Production-safe DEBUG default (False unless explicitly enabled)
DEBUG: bool = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")

_allowed_hosts: str = os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
ALLOWED_HOSTS: list[str] = [h.strip() for h in _allowed_hosts.split(",") if h.strip()]
if DEBUG and "testserver" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("testserver")

_csrf_trusted: str = os.getenv("CSRF_TRUSTED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS: list[str] = [
    origin.strip() for origin in _csrf_trusted.split(",") if origin.strip()
]
CSRF_FAILURE_VIEW: str = "core.views.csrf_failure_view"


# Application definition
INSTALLED_APPS: list[str] = [
    # Third-party apps required before admin
    "modeltranslation",
    # Django core apps
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    # Savoure domain apps
    "core.apps.CoreConfig",
    "menu.apps.MenuConfig",
    "reservations.apps.ReservationsConfig",
    "blog.apps.BlogConfig",
]

MIDDLEWARE: list[str] = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.SecurityHardeningMiddleware",
]

ROOT_URLCONF: str = "config.urls"

TEMPLATES: list[dict[str, Any]] = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.staff_unread_context",
            ],
        },
    },
]

WSGI_APPLICATION: str = "config.wsgi.application"


# Database
# Production (DEBUG=False) requires a valid PostgreSQL DATABASE_URL (no silent SQLite fallback).
# Local development (DEBUG=True) may use SQLite if DATABASE_URL is not set.
db_url: str = os.getenv("DATABASE_URL", "").strip()

if not DEBUG:
    if not db_url:
        raise ImproperlyConfigured(
            "DATABASE_URL must be set to a PostgreSQL URL when DEBUG=False."
        )
    if not db_url.startswith(("postgres://", "postgresql://")):
        raise ImproperlyConfigured(
            "Production DATABASE_URL must use PostgreSQL (postgres:// or postgresql://)."
        )

if db_url:
    _default_db: dict[str, Any] = cast(
        dict[str, Any],
        dj_database_url.parse(
            db_url,
            conn_max_age=600,
            conn_health_checks=True,
        ),
    )
else:
    _default_db = {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }

DATABASES: dict[str, dict[str, Any]] = {
    "default": _default_db,
}


# Password validation
AUTH_PASSWORD_VALIDATORS: list[dict[str, str]] = [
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


# Internationalization & Localization (Default EN + toggle UK)
LANGUAGE_CODE: str = "en"
LANGUAGES: list[tuple[str, str]] = [
    ("en", "English"),
    ("uk", "Українська"),
]
MODELTRANSLATION_DEFAULT_LANGUAGE: str = "en"
MODELTRANSLATION_FALLBACK_LANGUAGES: tuple[str, ...] = ("en", "uk")
LOCALE_PATHS: list[Path] = [BASE_DIR / "locale"]
TIME_ZONE: str = "Europe/Kyiv"
USE_I18N: bool = True
USE_TZ: bool = True


# Static files (CSS, JavaScript, Images)
STATIC_URL: str = "static/"
STATICFILES_DIRS: list[Path] = [BASE_DIR / "static"]
STATIC_ROOT: Path = BASE_DIR / "staticfiles"

STORAGES: dict[str, dict[str, Any]] = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}
WHITENOISE_MANIFEST_STRICT: bool = False

# Media files (User & Admin uploads — configurable for Railway Volume)
MEDIA_URL: str = "/media/"
MEDIA_ROOT: Path = Path(os.getenv("MEDIA_ROOT", str(BASE_DIR / "media")))

# Email configuration
# Primary: Brevo HTTPS API (port 443, Railway-safe)
# Fallback: Django SMTP (for local dev)
BREVO_API_KEY: str = os.getenv("BREVO_API_KEY", "").strip()
BREVO_SENDER_EMAIL: str = os.getenv("BREVO_SENDER_EMAIL", "").strip()

# SMTP fallback (for local development or if BREVO_API_KEY not set)
EMAIL_HOST: str = os.getenv("EMAIL_HOST", "").strip()
EMAIL_PORT: int = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS: bool = os.getenv("EMAIL_USE_TLS", "True").lower() in ("true", "1", "yes")
EMAIL_HOST_USER: str = os.getenv("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD: str = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT: int = int(os.getenv("EMAIL_TIMEOUT", "30"))
DEFAULT_FROM_EMAIL: str = os.getenv("DEFAULT_FROM_EMAIL", "Savoure <noreply@savoure.example>")

EMAIL_BACKEND: str = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)

# Default primary key field type
DEFAULT_AUTO_FIELD: str = "django.db.models.BigAutoField"

# Structured Logging (Security & Error Audit Trail — no secrets)
LOGGING: dict[str, Any] = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{asctime}] {levelname} {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "loggers": {
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
        "config.emails": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "savoure.security": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "savoure.errors": {
            "handlers": ["console"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}

# Production security headers
_SAMESITE_LAX: Literal["Lax"] = "Lax"

if not DEBUG:
    SECURE_PROXY_SSL_HEADER: tuple[str, str] = ("HTTP_X_FORWARDED_PROTO", "https")
    _ssl_redirect = os.getenv("SECURE_SSL_REDIRECT", "True").lower()
    SECURE_SSL_REDIRECT: bool = _ssl_redirect in ("true", "1", "yes")
    SECURE_BROWSER_XSS_FILTER: bool = True
    SECURE_CONTENT_TYPE_NOSNIFF: bool = True
    X_FRAME_OPTIONS: str = "DENY"
    SESSION_COOKIE_SECURE: bool = True
    SESSION_COOKIE_HTTPONLY: bool = True
    CSRF_COOKIE_SECURE: bool = True
    SESSION_COOKIE_SAMESITE: Literal["Lax", "Strict", "None"] = _SAMESITE_LAX
    CSRF_COOKIE_SAMESITE: Literal["Lax", "Strict", "None"] = _SAMESITE_LAX
    SECURE_HSTS_SECONDS: int = 31536000  # 1 year HSTS
    SECURE_HSTS_INCLUDE_SUBDOMAINS: bool = True
    SECURE_HSTS_PRELOAD: bool = True

    if SECRET_KEY.startswith("django-insecure-"):
        raise ImproperlyConfigured(
            "Production cannot run with a 'django-insecure-' SECRET_KEY."
        )
