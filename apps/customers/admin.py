from django.contrib import admin

from .models import Customer, Reseller


@admin.register(Reseller)
class ResellerAdmin(admin.ModelAdmin):
    list_display = ("code", "company_name_en", "email", "country", "commission_rate", "is_archived")
    list_filter = ("country", "is_archived")
    search_fields = ("code", "company_name_en", "company_name_ar", "email", "legacy_id")
    readonly_fields = ("code", "archived_at", "created_at", "updated_at")

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        "customer_code",
        "company_name_en",
        "email",
        "vat_number",
        "country",
        "reseller",
        "is_archived",
    )
    list_filter = ("country", "is_archived", "reseller")
    search_fields = (
        "customer_code",
        "company_name_en",
        "company_name_ar",
        "email",
        "vat_number",
        "cr_number",
        "legacy_id",
    )
    readonly_fields = ("customer_code", "archived_at", "created_at", "updated_at")

    def has_delete_permission(self, request, obj=None) -> bool:
        return False  # Soft-archive only
