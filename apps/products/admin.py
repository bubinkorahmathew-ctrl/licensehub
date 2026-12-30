from django.contrib import admin

from .models import Edition, Feature, Product


@admin.register(Edition)
class EditionAdmin(admin.ModelAdmin):
    list_display = ("name_en", "slug", "v1_edition_alias", "sort_order", "is_active")
    list_filter = ("is_active", "v1_edition_alias")
    search_fields = ("name_en", "name_ar", "slug")
    ordering = ("sort_order",)


class FeatureInline(admin.TabularInline):
    model = Feature
    extra = 0
    fields = ("code", "name_en", "is_mandatory_compliance", "is_active")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name_en",
        "slug",
        "key_prefix",
        "v1_product_code",
        "default_offline_lease_days",
        "is_active",
        "is_archived",
    )
    list_filter = ("is_active", "is_archived")
    search_fields = ("name_en", "name_ar", "slug", "key_prefix")
    inlines = [FeatureInline]

    def has_delete_permission(self, request, obj=None) -> bool:
        return False


@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
    list_display = ("code", "name_en", "product", "is_mandatory_compliance", "is_active")
    list_filter = ("product", "is_mandatory_compliance", "is_active")
    search_fields = ("code", "name_en", "name_ar")
    filter_horizontal = ("editions",)
