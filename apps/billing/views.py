"""Billing API views: payments, renewals, pending pipeline, and real MRR/ARR metrics."""

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import (
    IsAccountsTeam,
    IsResellerOrStaff,
    RequiresAdminMFA,
    scope_queryset_for_user,
)
from apps.accounts.services import record_audit_event
from apps.licensing.serializers import LicenseReadSerializer

from . import services
from .models import Payment, Renewal
from .serializers import PaymentSerializer, RenewalSerializer


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related("customer", "license", "plan").all()
    serializer_class = PaymentSerializer
    filterset_fields = ["currency", "method", "status", "customer", "license"]
    search_fields = ["receipt_number", "reference_number", "customer__company_name_en"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsResellerOrStaff(), RequiresAdminMFA()]
        return [IsAccountsTeam(), RequiresAdminMFA()]

    def get_queryset(self):
        return scope_queryset_for_user(
            super().get_queryset(),
            self.request.user,
            reseller_field="customer__reseller_id",
            customer_field="customer_id",
        )

    def perform_create(self, serializer):
        obj = serializer.save(recorded_by=self.request.user)
        record_audit_event(
            action="billing.payment_recorded",
            actor=self.request.user,
            resource_type="Payment",
            resource_id=str(obj.id),
            changes={"receipt": obj.receipt_number, "currency": obj.currency, "amount": str(obj.amount)},
        )

    @action(detail=True, methods=["post"], url_path="mark-paid")
    def mark_paid(self, request, pk=None):
        payment = self.get_object()
        ref = str(request.data.get("reference_number", ""))
        payment = services.mark_payment_paid(payment, actor=request.user, reference_number=ref)
        return Response(PaymentSerializer(payment).data)


class RenewalViewSet(viewsets.ModelViewSet):
    queryset = Renewal.objects.select_related("license__customer", "plan", "payment").all()
    serializer_class = RenewalSerializer
    filterset_fields = ["status", "license"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create"):
            return [IsResellerOrStaff(), RequiresAdminMFA()]
        return [IsAccountsTeam(), RequiresAdminMFA()]

    def get_queryset(self):
        return scope_queryset_for_user(
            super().get_queryset(),
            self.request.user,
            reseller_field="license__customer__reseller_id",
            customer_field="license__customer_id",
        )

    def perform_create(self, serializer):
        obj = serializer.save(requested_by=self.request.user)
        record_audit_event(
            action="billing.renewal_requested",
            actor=self.request.user,
            resource_type="Renewal",
            resource_id=str(obj.id),
            changes={"license_id": str(obj.license_id), "duration_days": obj.duration_days},
        )

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        renewal = self.get_object()
        renewal = services.complete_renewal(renewal, actor=request.user)
        return Response(RenewalSerializer(renewal).data)


class RevenueMetricsView(APIView):
    permission_classes = [IsAccountsTeam, RequiresAdminMFA]

    def get(self, request):
        return Response(services.compute_revenue_metrics())


class PendingRenewalsView(APIView):
    permission_classes = [IsResellerOrStaff, RequiresAdminMFA]

    def get(self, request):
        qs = scope_queryset_for_user(
            services.pending_renewals_queryset(),
            request.user,
            reseller_field="customer__reseller_id",
            customer_field="customer_id",
        )
        return Response(LicenseReadSerializer(qs, many=True).data)
