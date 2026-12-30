from rest_framework import serializers

from apps.customers.models import Customer
from apps.products.models import DeploymentType, Edition, Product

from . import crypto
from .models import License, Plan, SigningKey


class SigningKeySerializer(serializers.ModelSerializer):
    public_key_base64 = serializers.SerializerMethodField()

    class Meta:
        model = SigningKey
        fields = [
            "id",
            "kid",
            "algorithm",
            "public_key_hex",
            "public_key_base64",
            "private_key_ref",
            "is_active",
            "retired_at",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "algorithm", "public_key_base64", "retired_at", "created_at", "updated_at"]

    def get_public_key_base64(self, obj) -> str:
        return crypto.public_key_base64_from_hex(obj.public_key_hex)

    def validate_kid(self, value: str) -> str:
        if value.lower().startswith("dev-mock-"):
            raise serializers.ValidationError("Key ID prefix 'dev-mock-' is reserved and forbidden.")
        return value


class PlanSerializer(serializers.ModelSerializer):
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    edition_slug = serializers.CharField(source="edition.slug", read_only=True)

    class Meta:
        model = Plan
        fields = [
            "id",
            "code",
            "name_en",
            "name_ar",
            "product",
            "product_slug",
            "edition",
            "edition_slug",
            "currency",
            "price",
            "duration_type",
            "duration_days",
            "v1_type_alias",
            "deployment_type",
            "max_installations",
            "default_offline_lease_days",
            "default_limits",
            "default_features",
            "is_active",
            "is_archived",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "product_slug",
            "edition_slug",
            "is_archived",
            "created_at",
            "updated_at",
        ]


class LicenseReadSerializer(serializers.ModelSerializer):
    """Safe read serializer — NEVER exposes key hashes, salts, digests, or plaintext keys."""

    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    customer_name = serializers.CharField(source="customer.company_name_en", read_only=True)
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    edition_slug = serializers.CharField(source="edition.slug", read_only=True)
    masked_key = serializers.CharField(read_only=True)
    is_perpetual = serializers.BooleanField(read_only=True)
    effective_status = serializers.SerializerMethodField()

    class Meta:
        model = License
        fields = [
            "id",
            "customer",
            "customer_code",
            "customer_name",
            "product",
            "product_slug",
            "edition",
            "edition_slug",
            "plan",
            "deployment_type",
            "key_prefix",
            "key_hint",
            "masked_key",
            "is_legacy_key",
            "status",
            "effective_status",
            "is_perpetual",
            "issued_at",
            "valid_from",
            "expires_at",
            "max_installations",
            "offline_lease_days",
            "entitlements_snapshot",
            "legacy_id",
            "notes",
            "is_archived",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_effective_status(self, obj) -> str:
        return obj.effective_status()


class LicenseIssueSerializer(serializers.Serializer):
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.active())
    product = serializers.SlugRelatedField(slug_field="slug", queryset=Product.objects.active())
    edition = serializers.SlugRelatedField(slug_field="slug", queryset=Edition.objects.all())
    plan = serializers.PrimaryKeyRelatedField(
        queryset=Plan.objects.active(), required=False, allow_null=True
    )
    deployment_type = serializers.ChoiceField(choices=DeploymentType.choices, required=False, default="")
    duration_days = serializers.IntegerField(min_value=1, max_value=36500, required=False, allow_null=True)
    is_perpetual = serializers.BooleanField(required=False, allow_null=True, default=None)
    max_installations = serializers.IntegerField(
        min_value=1, max_value=10000, required=False, allow_null=True
    )
    offline_lease_days = serializers.IntegerField(min_value=1, max_value=365, required=False, allow_null=True)
    limits_override = serializers.DictField(required=False, allow_null=True)
    features_override = serializers.ListField(
        child=serializers.CharField(), required=False, allow_null=True
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class LicenseExtendSerializer(serializers.Serializer):
    add_days = serializers.IntegerField(min_value=1, max_value=3650)


class LicenseStatusActionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")
