from django.contrib import admin

from .models import DiagnosticEvent


@admin.register(DiagnosticEvent)
class DiagnosticEventAdmin(admin.ModelAdmin):
    list_display = ("error_code", "severity", "correlation_id", "product_slug", "http_status", "created_at")
    list_filter = ("error_code", "severity", "product_slug")
    search_fields = ("correlation_id", "device_prefix", "internal_detail")
    readonly_fields = tuple(f.name for f in DiagnosticEvent._meta.fields)
