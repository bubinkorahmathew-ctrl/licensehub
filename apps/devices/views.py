"""Devices & transfers API views with tenant isolation, release, TradeFlow JSON, and recovery."""

import json

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import (
    IsResellerOrStaff,
    IsSupportTeam,
    RequiresAdminMFA,
    scope_queryset_for_user,
)

from . import services
from .models import Device, DeviceTransfer
from .serializers import (
    DeviceActionSerializer,
    DeviceSerializer,
    DeviceTransferSerializer,
    ReinstallRecoverySerializer,
    TransferCreateSerializer,
)


class DeviceViewSet(viewsets.ModelViewSet):
    queryset = Device.objects.select_related("customer", "product", "license").all()
    serializer_class = DeviceSerializer
    filterset_fields = ["status", "product__slug", "license", "customer"]
    search_fields = ["device_fingerprint", "installation_id", "label", "os_info"]
    http_method_names = ["get", "patch", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsResellerOrStaff(), RequiresAdminMFA()]
        return [IsSupportTeam(), RequiresAdminMFA()]

    def get_queryset(self):
        qs = super().get_queryset()
        return scope_queryset_for_user(
            qs, self.request.user, reseller_field="customer__reseller_id", customer_field="customer_id"
        )

    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        device = self.get_object()
        s = DeviceActionSerializer(data=request.data or {})
        s.is_valid(raise_exception=True)
        device = services.release_device(device, actor=request.user, reason=s.validated_data["reason"])
        return Response(DeviceSerializer(device).data)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        device = self.get_object()
        s = DeviceActionSerializer(data=request.data or {})
        s.is_valid(raise_exception=True)
        device = services.deactivate_device(device, actor=request.user, reason=s.validated_data["reason"])
        return Response(DeviceSerializer(device).data)


class DeviceTransferViewSet(viewsets.ModelViewSet):
    queryset = DeviceTransfer.objects.select_related("license__customer", "old_device").all()
    serializer_class = DeviceTransferSerializer
    filterset_fields = ["status", "transfer_type", "license"]
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create"):
            return [IsResellerOrStaff(), RequiresAdminMFA()]
        return [IsSupportTeam(), RequiresAdminMFA()]

    def get_queryset(self):
        qs = super().get_queryset()
        return scope_queryset_for_user(
            qs,
            self.request.user,
            reseller_field="license__customer__reseller_id",
            customer_field="license__customer_id",
        )

    def create(self, request, *args, **kwargs):
        s = TransferCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        transfer = services.create_transfer_request(
            lic=d["license"],
            old_device=d.get("old_device"),
            old_fingerprint=d["old_fingerprint"],
            new_fingerprint=d["new_fingerprint"],
            new_installation_id=d["new_installation_id"],
            transfer_type=d["transfer_type"],
            reason=d["reason"],
            actor=request.user,
        )
        return Response(DeviceTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        transfer = self.get_object()
        transfer = services.approve_transfer(transfer, actor=request.user)
        return Response(DeviceTransferSerializer(transfer).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        transfer = self.get_object()
        s = DeviceActionSerializer(data=request.data or {})
        s.is_valid(raise_exception=True)
        transfer = services.reject_transfer(transfer, actor=request.user, reason=s.validated_data["reason"])
        return Response(DeviceTransferSerializer(transfer).data)

    @action(
        detail=False,
        methods=["post"],
        url_path="import-tradeflow",
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    def import_tradeflow(self, request):
        payload = request.data.get("payload")
        uploaded = request.FILES.get("file")
        if uploaded:
            try:
                payload = json.loads(uploaded.read().decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return Response({"detail": "Uploaded transfer file is not valid JSON."}, status=400)
        if not payload and isinstance(request.data, dict) and request.data.get("request"):
            payload = request.data
        if not payload:
            return Response({"detail": "Provide transfer JSON 'file' or 'payload'."}, status=400)

        auto_approve = str(request.data.get("auto_approve", "")).lower() in ("1", "true", "yes")
        try:
            transfer = services.import_tradeflow_transfer_file(
                payload, actor=request.user, auto_approve=auto_approve
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(DeviceTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)


class ReinstallRecoveryView(APIView):
    permission_classes = [IsSupportTeam, RequiresAdminMFA]

    def post(self, request):
        s = ReinstallRecoverySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        transfer = services.perform_reinstall_recovery(
            lic=d["license"],
            old_device=d.get("old_device"),
            old_fingerprint=d["old_fingerprint"],
            new_fingerprint=d["new_fingerprint"],
            new_installation_id=d["new_installation_id"],
            reason=d["reason"],
            actor=request.user,
        )
        return Response(DeviceTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)
