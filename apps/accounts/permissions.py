"""RBAC permissions, MFA checks, and strict tenant isolation helpers."""

from __future__ import annotations

from django.db.models import QuerySet
from rest_framework.permissions import BasePermission

from .models import ADMIN_MFA_ROLES, INTERNAL_STAFF_ROLES, Role

SESSION_MFA_VERIFIED_KEY = "lhv2_mfa_verified_user_id"


def has_verified_mfa_session(request) -> bool:
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return False
    session = getattr(request, "session", None)
    if not session:
        return False
    return session.get(SESSION_MFA_VERIFIED_KEY) == str(user.id)


def mark_mfa_session_verified(request, user) -> None:
    request.session[SESSION_MFA_VERIFIED_KEY] = str(user.id)
    request.session.modified = True


def clear_mfa_session(request) -> None:
    request.session.pop(SESSION_MFA_VERIFIED_KEY, None)


class HasRole(BasePermission):
    """Base DRF permission matching explicit RBAC roles."""

    allowed_roles: frozenset[str] = frozenset()

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or not user.is_active or user.is_archived:
            return False
        if user.is_superuser:
            return True
        return user.role in self.allowed_roles


class IsSuperAdmin(HasRole):
    allowed_roles = frozenset({Role.SUPER_ADMIN})


class IsLicenseAdmin(HasRole):
    allowed_roles = frozenset({Role.SUPER_ADMIN, Role.LICENSE_ADMIN})


class IsSalesTeam(HasRole):
    allowed_roles = frozenset({Role.SUPER_ADMIN, Role.LICENSE_ADMIN, Role.SALES_EXECUTIVE})


class IsAccountsTeam(HasRole):
    allowed_roles = frozenset({Role.SUPER_ADMIN, Role.ACCOUNTS_EXECUTIVE})


class IsSupportTeam(HasRole):
    allowed_roles = frozenset({Role.SUPER_ADMIN, Role.LICENSE_ADMIN, Role.TECHNICAL_SUPPORT})


class IsInternalStaff(HasRole):
    allowed_roles = INTERNAL_STAFF_ROLES


class IsAuditLogReader(HasRole):
    allowed_roles = frozenset({Role.SUPER_ADMIN, Role.LICENSE_ADMIN})


class IsResellerOrStaff(HasRole):
    allowed_roles = INTERNAL_STAFF_ROLES | frozenset({Role.RESELLER})


class IsCustomer(HasRole):
    allowed_roles = frozenset({Role.CUSTOMER})


class RequiresAdminMFA(BasePermission):
    """Requires TOTP MFA verification in session for admin roles when enabled."""

    message = "Multi-factor authentication (TOTP) is required for this role."

    def has_permission(self, request, view) -> bool:
        from django.conf import settings

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if not getattr(settings, "ADMIN_MFA_REQUIRED", True):
            return True
        if not (user.is_superuser or user.role in ADMIN_MFA_ROLES):
            return True
        return user.mfa_enabled and has_verified_mfa_session(request)


def scope_queryset_for_user(
    queryset: QuerySet,
    user,
    *,
    reseller_field: str | None = "reseller_id",
    customer_field: str | None = "customer_id",
) -> QuerySet:
    """Enforces strict tenant isolation for Reseller and Customer roles.

    Internal staff roles see all records; Reseller sees only records matching
    `user.reseller_scope_id`; Customer sees only records matching `user.customer_scope_id`.
    Missing scope IDs fail closed (`queryset.none()`).
    """
    if not user or not user.is_authenticated or not user.is_active or user.is_archived:
        return queryset.none()
    if user.is_superuser or user.role in INTERNAL_STAFF_ROLES:
        return queryset
    if user.role == Role.RESELLER:
        if not user.reseller_scope_id or not reseller_field:
            return queryset.none()
        return queryset.filter(**{reseller_field: user.reseller_scope_id})
    if user.role == Role.CUSTOMER:
        if not user.customer_scope_id or not customer_field:
            return queryset.none()
        return queryset.filter(**{customer_field: user.customer_scope_id})
    return queryset.none()
