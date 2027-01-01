"""Password sign-in with a limit on wrong attempts, shared by /dashboard/ and /admin/."""

from __future__ import annotations

import hashlib

from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils.translation import gettext as _

from apps.core.middleware import get_client_ip

from .services import record_audit_event

LOGIN_LOCKOUT_SECONDS = 15 * 60
# Counted per visitor address, so a stranger cannot lock the real owner out of an account.
LOGIN_MAX_FAILURES_PER_ACCOUNT = 5
LOGIN_MAX_FAILURES_PER_ADDRESS = 20


def _limits(email: str) -> dict[str, int]:
    address = get_client_ip()
    account = hashlib.sha256(f"{address}|{email.strip().lower()}".encode()).hexdigest()
    return {
        f"login-failures:account:{account}": LOGIN_MAX_FAILURES_PER_ACCOUNT,
        f"login-failures:address:{address}": LOGIN_MAX_FAILURES_PER_ADDRESS,
    }


def is_login_locked(email: str) -> bool:
    return any(cache.get(key, 0) >= limit for key, limit in _limits(email).items())


def login_locked_message() -> str:
    return _("Too many wrong attempts. Wait 15 minutes, then try again.")


def _record_failure(email: str) -> None:
    for key, limit in _limits(email).items():
        cache.add(key, 0, LOGIN_LOCKOUT_SECONDS)
        try:
            failures = cache.incr(key)
        except ValueError:  # expired between the two calls
            cache.set(key, 1, LOGIN_LOCKOUT_SECONDS)
            continue
        if failures == limit:
            record_audit_event(
                action="accounts.login_locked",
                metadata={"email": email.strip().lower()[:254], "failures": failures},
            )


class LimitedModelBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        email = username or kwargs.get("email") or ""
        if is_login_locked(email):
            raise PermissionDenied  # refused before the password is checked
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is None:
            _record_failure(email)
        else:
            cache.delete(next(iter(_limits(email))))  # the address count stays
        return user


class LimitedAdminAuthenticationForm(AdminAuthenticationForm):
    def get_invalid_login_error(self):
        if is_login_locked(self.cleaned_data.get("username") or ""):
            return ValidationError(login_locked_message(), code="locked")
        return super().get_invalid_login_error()
