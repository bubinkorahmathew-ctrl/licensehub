from django.contrib import admin

from .models import Activation, ConsumedNonce, OfflineActivationRequest


@admin.register(Activation)
class ActivationAdmin(admin.ModelAdmin):
    list_display = (
        "license",
        "product",
        "device_fingerprint",
        "installation_id",
        "status",
        "source",
        "last_verified_at",
    )
    list_filter = ("product", "status", "source")
    search_fields = ("device_fingerprint", "installation_id", "license__key_hint")
    readonly_fields = ("created_at", "updated_at", "activated_at", "last_verified_at", "released_at")


@admin.register(ConsumedNonce)
class ConsumedNonceAdmin(admin.ModelAdmin):
    list_display = ("product_slug", "nonce", "source", "consumed_at")
    list_filter = ("product_slug", "source")
    search_fields = ("nonce",)
    readonly_fields = ("product_slug", "nonce", "source", "license", "consumed_at")

    def has_add_permission(self, request) -> bool:
        return False


@admin.register(OfflineActivationRequest)
class OfflineActivationRequestAdmin(admin.ModelAdmin):
    list_display = ("license", "request_format", "lease_days", "signing_key_kid", "status", "created_at")
    list_filter = ("request_format", "status")
    search_fields = ("device_fingerprint", "nonce", "signing_key_kid")
    readonly_fields = tuple(f.name for f in OfflineActivationRequest._meta.fields)

    def has_add_permission(self, request) -> bool:
        return False
