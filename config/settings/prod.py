"""Production settings for Sparkwings License Hub 2.0 (fails fast on unsafe config)."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403,F401

DEBUG = False

if not SECRET_KEY or len(SECRET_KEY) < 50 or SECRET_KEY.startswith("CHANGE_ME"):  # noqa: F405
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a strong random value (>=50 chars) in production."
    )

if (
    not LICENSE_KEY_HMAC_SECRET
    or len(LICENSE_KEY_HMAC_SECRET) < 32
    or LICENSE_KEY_HMAC_SECRET.startswith("CHANGE_ME")
):
    raise ImproperlyConfigured(
        "LICENSE_KEY_HMAC_SECRET must be set to a strong random secret (>=32 chars) in production."
    )

if not MFA_ENCRYPTION_KEY or len(MFA_ENCRYPTION_KEY) < 32 or MFA_ENCRYPTION_KEY.startswith("CHANGE_ME"):  # noqa: F405
    raise ImproperlyConfigured(
        "MFA_ENCRYPTION_KEY must be set to a strong random secret (>=32 chars) in production."
    )

FORCE_HTTPS = env_bool("FORCE_HTTPS", True)  # noqa: F405
SESSION_COOKIE_SECURE = FORCE_HTTPS
CSRF_COOKIE_SECURE = FORCE_HTTPS
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = False  # Terminated at reverse proxy; never emit 301 on /v1/ API calls
SECURE_HSTS_SECONDS = 31536000 if FORCE_HTTPS else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = FORCE_HTTPS
SECURE_HSTS_PRELOAD = False
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
