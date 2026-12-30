from rest_framework import serializers

from apps.licensing.models import License

from .models import Activation, OfflineActivationRequest


class ActivationSerializer(serializers.ModelSerializer):
    license_masked_key = serializers.CharField(source="license.masked_key", read_only=True)
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    customer_code = serializers.CharField(source="license.customer.customer_code", read_only=True)

    class Meta:
        model = Activation
        fields = [
            "id",
            "license",
            "license_masked_key",
            "customer_code",
            "product_slug",
            "device_fingerprint",
            "installation_id",
            "os_info",
            "app_version",
            "last_ip",
            "status",
            "source",
            "activated_at",
            "last_verified_at",
            "released_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class OfflineRequestLogSerializer(serializers.ModelSerializer):
    license_masked_key = serializers.CharField(source="license.masked_key", read_only=True)

    class Meta:
        model = OfflineActivationRequest
        fields = [
            "id",
            "license",
            "license_masked_key",
            "activation",
            "request_format",
            "device_fingerprint",
            "installation_id",
            "request_ts",
            "lease_days",
            "signing_key_kid",
            "exported_filename",
            "status",
            "rejection_reason",
            "created_at",
        ]
        read_only_fields = fields


class OfflineActivationInputSerializer(serializers.Serializer):
    license = serializers.PrimaryKeyRelatedField(queryset=License.objects.active())
    lease_mode = serializers.ChoiceField(
        choices=["7", "15", "30", "90", "custom", "contract"], default="7"
    )
    custom_lease_days = serializers.IntegerField(min_value=1, max_value=3650, required=False, allow_null=True)
    max_age_hours = serializers.IntegerField(min_value=1, max_value=8760, required=False, allow_null=True)
    request_json = serializers.JSONField(required=False)
