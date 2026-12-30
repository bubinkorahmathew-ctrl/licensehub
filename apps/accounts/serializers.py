"""DRF serializers for account profile, roles, TOTP MFA, and AuditLog."""

from rest_framework import serializers

from .models import AuditLog, User


class UserProfileSerializer(serializers.ModelSerializer):
    role_display = serializers.CharField(source="get_role_display", read_only=True)
    requires_mfa = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "full_name_ar",
            "phone",
            "role",
            "role_display",
            "preferred_language",
            "preferred_theme",
            "mfa_enabled",
            "requires_mfa",
            "reseller_scope_id",
            "customer_scope_id",
            "date_joined",
        ]
        read_only_fields = [
            "id",
            "email",
            "role",
            "role_display",
            "mfa_enabled",
            "requires_mfa",
            "reseller_scope_id",
            "customer_scope_id",
            "date_joined",
        ]


class RoleSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()


class MFACodeSerializer(serializers.Serializer):
    code = serializers.CharField(min_length=6, max_length=16, trim_whitespace=True)


class MFASetupRequestSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=64, required=False, default="Authenticator App")


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "created_at",
            "correlation_id",
            "actor_email",
            "actor_role",
            "action",
            "resource_type",
            "resource_id",
            "ip_address",
            "changes",
            "metadata",
            "prev_hash",
            "record_hash",
        ]
        read_only_fields = fields
