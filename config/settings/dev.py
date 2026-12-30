"""Local development settings for Sparkwings License Hub 2.0."""

import os
import secrets

from .base import *  # noqa: F403,F401

DEBUG = True

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or f"dev-only-{secrets.token_urlsafe(48)}"
LICENSE_KEY_HMAC_SECRET = os.environ.get("LICENSE_KEY_HMAC_SECRET") or "dev-only-hmac-" + "0" * 32
MFA_ENCRYPTION_KEY = os.environ.get("MFA_ENCRYPTION_KEY") or "dev-only-mfa-" + "0" * 32

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")  # noqa: F405
ADMIN_MFA_REQUIRED = env_bool("ADMIN_MFA_REQUIRED", True)  # noqa: F405

if not os.environ.get("POSTGRES_PASSWORD"):
    DATABASES["default"] = {  # noqa: F405
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "dev.sqlite3",  # noqa: F405
    }

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "licensehub-v2-dev",
    }
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
