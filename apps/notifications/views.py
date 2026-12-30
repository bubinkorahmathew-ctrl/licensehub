from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import (
    IsInternalStaff,
    IsLicenseAdmin,
    IsResellerOrStaff,
    RequiresAdminMFA,
    scope_queryset_for_user,
)
from apps.accounts.services import record_audit_event

from .models import NotificationLog, NotificationStatus, NotificationTemplate
from .serializers import NotificationLogSerializer, NotificationTemplateSerializer
from .tasks import dispatch_expiry_reminders


class NotificationTemplateViewSet(viewsets.ModelViewSet):
    queryset = NotificationTemplate.objects.all()
    serializer_class = NotificationTemplateSerializer
    filterset_fields = ["code", "channel", "is_active"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsInternalStaff(), RequiresAdminMFA()]
        return [IsLicenseAdmin(), RequiresAdminMFA()]

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="notifications.template_updated",
            actor=self.request.user,
            resource_type="NotificationTemplate",
            resource_id=str(obj.id),
            changes={"code": obj.code, "channel": obj.channel},
        )


class NotificationLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = NotificationLog.objects.select_related("customer", "license", "template").all()
    serializer_class = NotificationLogSerializer
    permission_classes = [IsResellerOrStaff, RequiresAdminMFA]
    filterset_fields = ["channel", "status", "threshold_days", "customer", "license"]

    def get_queryset(self):
        return scope_queryset_for_user(
            super().get_queryset(),
            self.request.user,
            reseller_field="customer__reseller_id",
            customer_field="customer_id",
        )

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, pk=None):
        log = self.get_object()
        log.status = NotificationStatus.READ
        log.read_at = timezone.now()
        log.save(update_fields=["status", "read_at", "updated_at"])
        return Response(NotificationLogSerializer(log).data)


class TriggerExpiryRemindersView(APIView):
    permission_classes = [IsLicenseAdmin, RequiresAdminMFA]

    def post(self, request):
        summary = dispatch_expiry_reminders()
        record_audit_event(
            action="notifications.reminders_triggered",
            actor=request.user,
            metadata=summary,
        )
        return Response(summary)
