from django.contrib import admin

from .models import Device, DeviceTransfer


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("device_fingerprint", "product", "customer", "status", "last_seen_at")
    list_filter = ("product", "status")
    search_fields = ("device_fingerprint", "installation_id", "label", "customer__company_name_en")
    readonly_fields = ("first_seen_at", "last_seen_at", "released_at", "created_at", "updated_at")


@admin.register(DeviceTransfer)
class DeviceTransferAdmin(admin.ModelAdmin):
    list_display = ("license", "transfer_type", "status", "requested_by", "approved_by", "completed_at")
    list_filter = ("transfer_type", "status")
    search_fields = ("old_fingerprint", "new_fingerprint", "reason")
    readonly_fields = ("created_at", "updated_at", "completed_at")
