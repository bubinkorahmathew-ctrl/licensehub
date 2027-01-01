"""Strictly isolated Customer Self-Service Portal API & HTML views."""

from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, render
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.accounts.services import record_audit_event
from apps.activations.services import ActivationError, process_offline_request
from apps.billing.models import Renewal
from apps.billing.serializers import RenewalSerializer
from apps.customers.models import Customer
from apps.devices.models import Device, DeviceTransfer
from apps.devices.serializers import DeviceSerializer, DeviceTransferSerializer
from apps.devices.services import create_transfer_request
from apps.licensing.models import License
from apps.licensing.serializers import LicenseReadSerializer
from apps.licensing.services import export_trusted_public_keys
from apps.notifications.models import NotificationLog
from apps.notifications.serializers import NotificationLogSerializer

from .models import SupportTicket


class _IsScopedCustomer(IsAuthenticated):
    """Fail-closed permission ensuring user belongs to a single Customer scope."""

    message = "Customer portal access requires an assigned customer account."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            super().has_permission(request, view)
            and user.is_active
            and not user.is_archived
            and user.role == Role.CUSTOMER
            and user.customer_scope_id
        )


class SupportTicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportTicket
        fields = [
            "id",
            "ticket_number",
            "license",
            "category",
            "subject",
            "message",
            "status",
            "resolution_note",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "ticket_number", "status", "resolution_note", "created_at", "updated_at"]


class PortalLicenseViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = LicenseReadSerializer
    permission_classes = [_IsScopedCustomer]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return License.objects.none()
        return License.objects.select_related("customer", "product", "edition", "plan").filter(
            customer_id=self.request.user.customer_scope_id, is_archived=False
        )

    @action(detail=True, methods=["get"])
    def certificate(self, request, pk=None):
        lic = self.get_object()
        trust = export_trusted_public_keys()
        payload = {
            "license_id": str(lic.id),
            "customer_code": lic.customer.customer_code,
            "product": lic.product.slug,
            "edition": lic.edition.slug,
            "status": lic.effective_status(),
            "expires_at": lic.expires_at.isoformat() if lic.expires_at else None,
            "masked_key": lic.masked_key,
            "max_installations": lic.max_installations,
            "trusted_public_keys": trust["keys"],
            "active_kid": trust["active_kid"],
            "data_protection_policy": lic.entitlements_snapshot.get("data_protection_policy", {}),
        }
        return Response(payload)


class PortalDeviceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DeviceSerializer
    permission_classes = [_IsScopedCustomer]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Device.objects.none()
        return Device.objects.select_related("customer", "product", "license").filter(
            customer_id=self.request.user.customer_scope_id
        )


class PortalOfflineUploadView(APIView):
    """Allows a customer to upload an offline request JSON ONLY for their own license."""

    permission_classes = [_IsScopedCustomer]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        lic_id = request.data.get("license")
        lic = get_object_or_404(
            License,
            pk=lic_id,
            customer_id=request.user.customer_scope_id,
            is_archived=False,
        )
        req_data = request.data.get("request_json")
        uploaded = request.FILES.get("file")
        if uploaded:
            if uploaded.size > 100_000:
                return Response({"detail": "File exceeds 100 KB limit."}, status=400)
            try:
                req_data = json.loads(uploaded.read().decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return Response({"detail": "File must be valid UTF-8 JSON."}, status=400)
        if not req_data:
            return Response({"detail": "Provide 'file' or 'request_json'."}, status=400)

        try:
            envelope, filename, _log = process_offline_request(
                lic=lic,
                request_data=req_data,
                actor=request.user,
                lease_mode="7",
            )
        except ActivationError as exc:
            return Response({"detail": exc.message}, status=exc.status_code)

        resp = JsonResponse(envelope, json_dumps_params={"indent": 2})
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        resp["Cache-Control"] = "no-store, private"
        return resp


class PortalTransferViewSet(viewsets.ModelViewSet):
    serializer_class = DeviceTransferSerializer
    permission_classes = [_IsScopedCustomer]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DeviceTransfer.objects.none()
        return DeviceTransfer.objects.select_related("license__customer", "old_device").filter(
            license__customer_id=self.request.user.customer_scope_id
        )

    def create(self, request, *args, **kwargs):
        lic = get_object_or_404(
            License,
            pk=request.data.get("license"),
            customer_id=request.user.customer_scope_id,
            is_archived=False,
        )
        transfer = create_transfer_request(
            lic=lic,
            old_fingerprint=str(request.data.get("old_fingerprint", "")),
            new_fingerprint=str(request.data.get("new_fingerprint", "")),
            reason=str(request.data.get("reason", "")),
            actor=request.user,
        )
        return Response(DeviceTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)


class PortalRenewalViewSet(viewsets.ModelViewSet):
    serializer_class = RenewalSerializer
    permission_classes = [_IsScopedCustomer]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Renewal.objects.none()
        return Renewal.objects.select_related("license__customer", "plan").filter(
            license__customer_id=self.request.user.customer_scope_id
        )

    def create(self, request, *args, **kwargs):
        lic = get_object_or_404(
            License,
            pk=request.data.get("license"),
            customer_id=request.user.customer_scope_id,
            is_archived=False,
        )
        duration_days = int(request.data.get("duration_days", 365))
        renewal = Renewal.objects.create(
            license=lic,
            plan=lic.plan,
            duration_days=max(1, min(3650, duration_days)),
            notes=str(request.data.get("notes", ""))[:500],
            requested_by=request.user,
        )
        record_audit_event(
            action="portal.renewal_requested",
            actor=request.user,
            resource_type="Renewal",
            resource_id=str(renewal.id),
            changes={"license_id": str(lic.id)},
        )
        return Response(RenewalSerializer(renewal).data, status=status.HTTP_201_CREATED)


class PortalTicketViewSet(viewsets.ModelViewSet):
    serializer_class = SupportTicketSerializer
    permission_classes = [_IsScopedCustomer]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SupportTicket.objects.none()
        return SupportTicket.objects.filter(customer_id=self.request.user.customer_scope_id)

    def perform_create(self, serializer):
        lic = serializer.validated_data.get("license")
        if lic and lic.customer_id != self.request.user.customer_scope_id:
            raise serializers.ValidationError({"license": "Invalid license selection."})
        ticket = serializer.save(
            customer_id=self.request.user.customer_scope_id,
            created_by=self.request.user,
        )
        record_audit_event(
            action="portal.ticket_created",
            actor=self.request.user,
            resource_type="SupportTicket",
            resource_id=str(ticket.id),
            changes={"ticket_number": ticket.ticket_number},
        )


class PortalNotificationListView(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationLogSerializer
    permission_classes = [_IsScopedCustomer]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationLog.objects.none()
        return NotificationLog.objects.filter(
            customer_id=self.request.user.customer_scope_id,
            channel="in_app",
        )


@login_required
def portal_home(request):
    """Isolated Customer Self-Service HTML Portal at /portal/."""
    user = request.user
    if user.role != Role.CUSTOMER or not user.customer_scope_id:
        return HttpResponseForbidden("Customer portal access requires an assigned customer account.")

    customer = get_object_or_404(Customer, pk=user.customer_scope_id)
    context = {
        "customer": customer,
        "licenses": License.objects.select_related("product", "edition").filter(
            customer=customer, is_archived=False
        ),
        "devices": Device.objects.select_related("product", "license").filter(customer=customer),
        "tickets": SupportTicket.objects.filter(customer=customer)[:10],
        "notifications": NotificationLog.objects.filter(customer=customer, channel="in_app")[:10],
    }
    return render(request, "portal/home.html", context)
