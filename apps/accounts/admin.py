"""Django Admin configuration — strictly restricted to technical superusers."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import AuditLog, MFADevice, Role, User


def _superuser_only_has_permission(request) -> bool:
    user = getattr(request, "user", None)
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and not getattr(user, "is_archived", False)
        and (user.is_superuser or (user.is_staff and user.role == Role.SUPER_ADMIN))
    )


def restrict_admin_site(site: admin.AdminSite) -> None:
    """Restricts Django Admin strictly to technical superusers."""
    site.has_permission = _superuser_only_has_permission


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "full_name", "role", "mfa_enabled", "is_active", "is_archived")
    list_filter = ("role", "mfa_enabled", "is_active", "is_archived")
    search_fields = ("email", "full_name", "full_name_ar", "phone")
    ordering = ("email",)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Profile",
            {"fields": ("full_name", "full_name_ar", "phone", "preferred_language", "preferred_theme")},
        ),
        ("RBAC & Scope", {"fields": ("role", "reseller_scope_id", "customer_scope_id", "mfa_enabled")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Archive & Dates", {"fields": ("is_archived", "archived_at", "last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "role", "password1", "password2", "is_staff"),
            },
        ),
    )
    readonly_fields = ("archived_at", "last_login", "date_joined")

    def has_delete_permission(self, request, obj=None) -> bool:
        return False  # Users are soft-archived only


@admin.register(MFADevice)
class MFADeviceAdmin(admin.ModelAdmin):
    list_display = ("user", "label", "is_confirmed", "confirmed_at", "updated_at")
    list_filter = ("is_confirmed",)
    search_fields = ("user__email",)
    exclude = ("secret_encrypted", "recovery_code_hashes")
    readonly_fields = (
        "user",
        "label",
        "is_confirmed",
        "confirmed_at",
        "last_verified_step",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request) -> bool:
        return False


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Strictly read-only admin view for immutable audit logs."""

    list_display = (
        "created_at",
        "action",
        "actor_email",
        "actor_role",
        "resource_type",
        "resource_id",
        "ip_address",
    )
    list_filter = ("actor_role", "resource_type", "action")
    search_fields = ("actor_email", "action", "resource_id", "correlation_id")
    readonly_fields = tuple(f.name for f in AuditLog._meta.fields)
    ordering = ("-created_at",)

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False
