from rest_framework import serializers

from .models import Payment, Renewal


class PaymentSerializer(serializers.ModelSerializer):
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    customer_name = serializers.CharField(source="customer.company_name_en", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "receipt_number",
            "customer",
            "customer_code",
            "customer_name",
            "license",
            "plan",
            "amount",
            "currency",
            "method",
            "status",
            "reference_number",
            "paid_at",
            "gateway_name",
            "notes",
            "recorded_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "receipt_number",
            "customer_code",
            "customer_name",
            "paid_at",
            "recorded_by",
            "created_at",
            "updated_at",
        ]


class RenewalSerializer(serializers.ModelSerializer):
    license_masked_key = serializers.CharField(source="license.masked_key", read_only=True)
    customer_name = serializers.CharField(source="license.customer.company_name_en", read_only=True)

    class Meta:
        model = Renewal
        fields = [
            "id",
            "license",
            "license_masked_key",
            "customer_name",
            "plan",
            "payment",
            "duration_days",
            "previous_expires_at",
            "new_expires_at",
            "status",
            "notes",
            "requested_by",
            "completed_by",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "license_masked_key",
            "customer_name",
            "previous_expires_at",
            "new_expires_at",
            "status",
            "requested_by",
            "completed_by",
            "completed_at",
            "created_at",
            "updated_at",
        ]
