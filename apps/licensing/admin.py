from django.contrib import admin

from .models import License, Plan, SigningKey


@admin.register(SigningKey)
class SigningKeyAdmin(admin.ModelAdmin):
    list_display = ("kid", "algorithm", "is_active", "retired_at", "created_at")
    list_filter = ("is_active",)
    search_fields = ("kid", "public_key_hex")
    readonly_fields = ("algorithm", "retired_at", "created_at", "updated_at")

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = (
        "name_en",
        "code",
        "product",
        "edition",
        "currency",
        "price",
        "duration_type",
        "is_active",
        "is_archived",
    )
    list_filter = ("product", "currency", "duration_type", "is_active", "is_archived")
    search_fields = ("code", "name_en", "name_ar")

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(License)
class LicenseAdmin(admin.ModelAdmin):
    """Technical superuser read-only view — never exposes key hashes or salts."""

    list_display = (
        "masked_key",
        "customer",
        "product",
        "edition",
        "status",
        "expires_at",
        "max_installations",
        "is_archived",
    )
    list_filter = ("product", "edition", "status", "is_legacy_key", "is_archived")
    search_fields = ("id", "key_hint", "customer__company_name_en", "customer__customer_code", "legacy_id")
    exclude = ("key_lookup_hash", "key_salt", "key_digest")
    readonly_fields = (
        "id",
        "customer",
        "product",
        "edition",
        "plan",
        "deployment_type",
        "key_prefix",
        "key_hint",
        "is_legacy_key",
        "entitlements_snapshot",
        "issued_at",
        "valid_from",
        "expires_at",
        "max_installations",
        "offline_lease_days",
        "legacy_id",
        "archived_at",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request) -> bool:
        return False  # Issue via API/service so plaintext key is shown once

    def has_delete_permission(self, request, obj=None) -> bool:
        return False
