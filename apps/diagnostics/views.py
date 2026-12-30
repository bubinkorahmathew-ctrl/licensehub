from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsSupportTeam, RequiresAdminMFA
from apps.accounts.services import record_audit_event

from .codes import LIC_ERROR_SPECS
from .models import DiagnosticEvent


class DiagnosticCodeSerializer(serializers.Serializer):
    code = serializers.CharField()
    title = serializers.CharField()
    customer_message_en = serializers.CharField()
    customer_message_ar = serializers.CharField()
    internal_hint = serializers.CharField()
    http_status = serializers.IntegerField()
    severity = serializers.CharField()


class DiagnosticEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiagnosticEvent
        fields = [
            "id",
            "error_code",
            "severity",
            "correlation_id",
            "license",
            "product_slug",
            "device_prefix",
            "endpoint",
            "http_status",
            "customer_message",
            "internal_detail",
            "context",
            "resolved_at",
            "resolved_by",
            "resolution_note",
            "created_at",
        ]
        read_only_fields = fields


class DiagnosticCodeCatalogView(APIView):
    permission_classes = [IsSupportTeam, RequiresAdminMFA]

    def get(self, request):
        return Response(DiagnosticCodeSerializer(LIC_ERROR_SPECS, many=True).data)


class DiagnosticEventViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = DiagnosticEvent.objects.select_related("license").all()
    serializer_class = DiagnosticEventSerializer
    permission_classes = [IsSupportTeam, RequiresAdminMFA]
    filterset_fields = ["error_code", "severity", "product_slug", "correlation_id", "license"]

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        event = self.get_object()
        event.resolved_at = timezone.now()
        event.resolved_by = request.user
        event.resolution_note = str(request.data.get("note", ""))[:255]
        event.save(update_fields=["resolved_at", "resolved_by", "resolution_note", "updated_at"])
        record_audit_event(
            action="diagnostics.event_resolved",
            actor=request.user,
            resource_type="DiagnosticEvent",
            resource_id=str(event.id),
            changes={"error_code": event.error_code},
        )
        return Response(DiagnosticEventSerializer(event).data)
