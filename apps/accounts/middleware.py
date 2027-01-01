"""Admin MFA session enforcement middleware."""

from urllib.parse import urlencode

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

from .models import ADMIN_MFA_ROLES
from .permissions import has_verified_mfa_session

EXEMPT_PREFIXES = (
    "/health/",
    "/i18n/",
    "/static/",
    "/api/v2/accounts/me/",
    "/api/v2/accounts/roles/",
    "/api/v2/accounts/mfa/",
    "/api/v2/schema/",
    "/api/v2/docs/",
    "/admin/login/",
    "/admin/logout/",
    "/admin/jsi18n/",
    "/dashboard/login/",
    "/dashboard/logout/",
    "/dashboard/two-step/",
)


class AdminMFAEnforcementMiddleware:
    """Blocks admin-role users without verified TOTP MFA session on sensitive API/admin routes."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, "ADMIN_MFA_REQUIRED", True):
            return self.get_response(request)

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return self.get_response(request)

        if not (user.is_superuser or user.role in ADMIN_MFA_ROLES):
            return self.get_response(request)

        path = request.path or ""
        if any(path.startswith(prefix) for prefix in EXEMPT_PREFIXES):
            return self.get_response(request)

        # Pages: send the user to enter a code, or to set up an authenticator first.
        if path.startswith(("/dashboard/", "/admin/")) and not (
            user.mfa_enabled and has_verified_mfa_session(request)
        ):
            url = reverse("dashboard:two-step")
            if request.method == "GET":
                url += "?" + urlencode({"next": request.get_full_path()})
            return redirect(url)

        # Enforce on all /api/v2/ paths when MFA is enabled on the account
        if (
            path.startswith("/api/v2/")
            and user.mfa_enabled
            and not has_verified_mfa_session(request)
        ):
            return JsonResponse(
                {
                    "code": "mfa_required",
                    "detail": "TOTP multi-factor authentication is required for this session.",
                },
                status=403,
            )

        return self.get_response(request)
