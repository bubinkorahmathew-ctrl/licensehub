from rest_framework import serializers

from apps.licensing.models import License

from .models import Device, DeviceTransfer, TransferType


class DeviceSerializer(serializers.ModelSerializer):
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    license_masked_key = serializers.CharField(source="license.masked_key", read_only=True)

    class Meta:
        model = Device
        fields = [
            "id",
            "customer",
            "customer_code",
            "product",
            "product_slug",
            "license",
            "license_masked_key",
            "activation",
            "device_fingerprint",
            "installation_id",
            "label",
            "os_info",
            "app_version",
            "last_ip",
            "status",
            "first_seen_at",
            "last_seen_at",
            "released_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [f for f in fields if f != "label"]


class DeviceActionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255, default="")


class DeviceTransferSerializer(serializers.ModelSerializer):
    license_masked_key = serializers.CharField(source="license.masked_key", read_only=True)

    class Meta:
        model = DeviceTransfer
        fields = [
            "id",
            "license",
            "license_masked_key",
            "old_device",
            "old_fingerprint",
            "old_installation_id",
            "new_fingerprint",
            "new_installation_id",
            "transfer_type",
            "status",
            "reason",
            "rejection_reason",
            "raw_transfer_payload",
            "requested_by",
            "approved_by",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "license_masked_key",
            "status",
            "rejection_reason",
            "raw_transfer_payload",
            "requested_by",
            "approved_by",
            "completed_at",
            "created_at",
            "updated_at",
        ]


class ReinstallRecoverySerializer(serializers.Serializer):
    license = serializers.PrimaryKeyRelatedField(queryset=License.objects.active())
    old_device = serializers.PrimaryKeyRelatedField(
        queryset=Device.objects.all(), required=False, allow_null=True
    )
    old_fingerprint = serializers.CharField(required=False, allow_blank=True, default="")
    new_fingerprint = serializers.CharField(required=False, allow_blank=True, default="")
    new_installation_id = serializers.CharField(required=False, allow_blank=True, default="")
    reason = serializers.CharField(required=False, allow_blank=True, default="Reinstallation recovery")


class TransferCreateSerializer(serializers.Serializer):
    license = serializers.PrimaryKeyRelatedField(queryset=License.objects.active())
    old_device = serializers.PrimaryKeyRelatedField(
        queryset=Device.objects.all(), required=False, allow_null=True
    )
    old_fingerprint = serializers.CharField(required=False, allow_blank=True, default="")
    new_fingerprint = serializers.CharField(required=False, allow_blank=True, default="")
    new_installation_id = serializers.CharField(required=False, allow_blank=True, default="")
    transfer_type = serializers.ChoiceField(choices=TransferType.choices, default=TransferType.STANDARD)
    reason = serializers.CharField(required=False, allow_blank=True, default="")
