from django.contrib import admin

from .models import NotificationLog, NotificationTemplate


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(admin.ModelAdmin):
    list_display = ("code", "channel", "subject_en", "is_active", "updated_at")
    list_filter = ("channel", "is_active")
    search_fields = ("code", "subject_en", "subject_ar")


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ("channel", "threshold_days", "recipient_address", "status", "sent_at")
    list_filter = ("channel", "status", "threshold_days")
    readonly_fields = tuple(f.name for f in NotificationLog._meta.fields)
