from rest_framework import serializers

from .models import NotificationLog, NotificationTemplate


class NotificationTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationTemplate
        fields = [
            "id",
            "code",
            "channel",
            "subject_en",
            "subject_ar",
            "body_en",
            "body_ar",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class NotificationLogSerializer(serializers.ModelSerializer):
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True, default="")

    class Meta:
        model = NotificationLog
        fields = [
            "id",
            "template",
            "customer",
            "customer_code",
            "license",
            "channel",
            "threshold_days",
            "cycle_expiry_date",
            "recipient_address",
            "subject",
            "body",
            "status",
            "sent_at",
            "read_at",
            "error_message",
            "created_at",
        ]
        read_only_fields = fields
