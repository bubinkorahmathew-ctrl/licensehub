from rest_framework import serializers

from .models import ALL_DEPLOYMENT_TYPES, DeploymentType, Edition, Feature, Product


class EditionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Edition
        fields = [
            "id",
            "slug",
            "name_en",
            "name_ar",
            "sort_order",
            "v1_edition_alias",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class FeatureSerializer(serializers.ModelSerializer):
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    edition_slugs = serializers.SlugRelatedField(
        source="editions",
        slug_field="slug",
        many=True,
        queryset=Edition.objects.all(),
        required=False,
    )

    class Meta:
        model = Feature
        fields = [
            "id",
            "product",
            "product_slug",
            "code",
            "name_en",
            "name_ar",
            "description",
            "is_mandatory_compliance",
            "edition_slugs",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "product_slug", "created_at", "updated_at"]


class ProductSerializer(serializers.ModelSerializer):
    features = FeatureSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "slug",
            "name_en",
            "name_ar",
            "description",
            "key_prefix",
            "v1_product_code",
            "external_aliases",
            "supported_deployment_types",
            "default_offline_lease_days",
            "is_active",
            "is_archived",
            "archived_at",
            "features",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_archived", "archived_at", "features", "created_at", "updated_at"]

    def validate_key_prefix(self, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized.endswith("-"):
            raise serializers.ValidationError("Key prefix must end with a hyphen (e.g. SW-TF-).")
        return normalized

    def validate_supported_deployment_types(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Must be a list of deployment type codes.")
        invalid = [dt for dt in value if dt not in ALL_DEPLOYMENT_TYPES]
        if invalid:
            raise serializers.ValidationError(f"Unsupported deployment types: {invalid}")
        return value


class DeploymentTypeSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()


def deployment_type_choices():
    return [{"code": code, "label": str(label)} for code, label in DeploymentType.choices]
