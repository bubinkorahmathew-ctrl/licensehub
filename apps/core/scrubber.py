"""Sensitive field scrubbing for logs, audit records, and diagnostics."""

from __future__ import annotations

import logging
import re
from typing import Any

REDACTED = "[REDACTED]"

SENSITIVE_KEY_PARTS = (
    "authorization",
    "activation_key",
    "license_key",
    "bearer",
    "password",
    "passwd",
    "secret",
    "private_key",
    "signing_key",
    "totp",
    "mfa_secret",
    "otp",
    "recovery_code",
    "backup_code",
    "api_key",
    "access_token",
    "refresh_token",
    "csrf",
    "cookie",
    "credential",
)

# Exact short key names that often carry plaintext secrets
SENSITIVE_EXACT_KEYS = frozenset({"key", "token", "pwd", "auth", "pin"})

_PEM_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_LICENSE_KEY_RE = re.compile(r"\b(?:SW|DEV)-(?:[A-Z]{2,4}-)?[A-Za-z0-9-]{8,}\b")


def is_sensitive_key(key: str) -> bool:
    lowered = str(key).strip().lower()
    if lowered in SENSITIVE_EXACT_KEYS:
        return True
    return any(part in lowered for part in SENSITIVE_KEY_PARTS)


def scrub_text(value: str) -> str:
    """Scrub private keys, Bearer tokens, and activation keys from free-form text."""
    text = _PEM_PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", value)
    text = _BEARER_RE.sub(r"\1[REDACTED]", text)
    text = _LICENSE_KEY_RE.sub("[REDACTED_LICENSE_KEY]", text)
    return text


def scrub_data(value: Any, *, max_depth: int = 8) -> Any:
    """Recursively scrub sensitive fields from dicts, lists, tuples, and strings."""
    if max_depth <= 0:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        cleaned = {}
        for k, v in value.items():
            if is_sensitive_key(str(k)):
                cleaned[str(k)] = REDACTED
            else:
                cleaned[str(k)] = scrub_data(v, max_depth=max_depth - 1)
        return cleaned
    if isinstance(value, list):
        return [scrub_data(item, max_depth=max_depth - 1) for item in value]
    if isinstance(value, tuple):
        return [scrub_data(item, max_depth=max_depth - 1) for item in value]
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, (bytes, bytearray)):
        return "[BINARY_REDACTED]"
    return value


class SensitiveDataLogFilter(logging.Filter):
    """Logging filter that scrubs sensitive secrets from formatted log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = scrub_text(record.msg)
            if record.args:
                if isinstance(record.args, dict):
                    record.args = scrub_data(record.args)
                elif isinstance(record.args, tuple):
                    record.args = tuple(scrub_data(arg) for arg in record.args)
        except Exception:  # noqa: BLE001 - never break logging pipeline
            record.msg = "[LOG_SCRUB_ERROR]"
            record.args = ()
        return True
