from rest_framework import serializers

from .models import Customer, Reseller


class ResellerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Reseller
        fields = [
            "id",
            "code",
            "company_name_en",
            "company_name_ar",
            "contact_name",
            "email",
            "phone",
            "whatsapp",
            "country",
            "commission_rate",
            "notes",
            "legacy_id",
            "is_archived",
            "archived_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "code", "is_archived", "archived_at", "created_at", "updated_at"]


class CustomerSerializer(serializers.ModelSerializer):
    reseller_code = serializers.CharField(source="reseller.code", read_only=True, default="")
    reseller_name = serializers.CharField(source="reseller.company_name_en", read_only=True, default="")

    class Meta:
        model = Customer
        fields = [
            "id",
            "customer_code",
            "company_name_en",
            "company_name_ar",
            "contact_name",
            "email",
            "phone",
            "whatsapp",
            "vat_number",
            "cr_number",
            "address_en",
            "address_ar",
            "city",
            "country",
            "reseller",
            "reseller_code",
            "reseller_name",
            "notes",
            "legacy_id",
            "is_archived",
            "archived_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "customer_code",
            "reseller_code",
            "reseller_name",
            "is_archived",
            "archived_at",
            "created_at",
            "updated_at",
        ]
