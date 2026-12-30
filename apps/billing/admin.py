from django.contrib import admin

from .models import Payment, Renewal


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "customer", "currency", "amount", "method", "status", "paid_at")
    list_filter = ("currency", "method", "status")
    search_fields = ("receipt_number", "reference_number", "customer__company_name_en")
    readonly_fields = ("receipt_number", "paid_at", "created_at", "updated_at")


@admin.register(Renewal)
class RenewalAdmin(admin.ModelAdmin):
    list_display = ("license", "duration_days", "status", "new_expires_at", "completed_at")
    list_filter = ("status",)
    readonly_fields = ("previous_expires_at", "new_expires_at", "completed_at", "created_at", "updated_at")
