"""Customer & Reseller API views with tenant isolation, soft-archive, and CSV I/O."""

from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.accounts.permissions import (
    IsInternalStaff,
    IsLicenseAdmin,
    IsResellerOrStaff,
    IsSalesTeam,
    RequiresAdminMFA,
    scope_queryset_for_user,
)
from apps.accounts.services import record_audit_event

from .models import Customer, Reseller
from .serializers import CustomerSerializer, ResellerSerializer
from .services import export_customers_csv, import_customers_csv

MAX_CSV_BYTES = 5 * 1024 * 1024  # 5 MiB


class ResellerViewSet(viewsets.ModelViewSet):
    queryset = Reseller.objects.all()
    serializer_class = ResellerSerializer
    filterset_fields = ["country", "is_archived"]
    search_fields = ["code", "company_name_en", "company_name_ar", "email"]
    ordering_fields = ["code", "company_name_en", "created_at"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsInternalStaff(), RequiresAdminMFA()]
        return [IsLicenseAdmin(), RequiresAdminMFA()]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("include_archived") != "true":
            qs = qs.filter(is_archived=False)
        return qs

    def perform_create(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="customers.reseller_created",
            actor=self.request.user,
            resource_type="Reseller",
            resource_id=str(obj.id),
            changes={"code": obj.code, "company_name_en": obj.company_name_en},
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="customers.reseller_updated",
            actor=self.request.user,
            resource_type="Reseller",
            resource_id=str(obj.id),
            changes={"code": obj.code},
        )

    def destroy(self, request, *args, **kwargs):
        return Response(
            {"detail": "Resellers cannot be hard-deleted. Use POST /archive/ instead."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        reseller = self.get_object()
        reseller.archive()
        record_audit_event(
            action="customers.reseller_archived",
            actor=request.user,
            resource_type="Reseller",
            resource_id=str(reseller.id),
            changes={"code": reseller.code, "is_archived": True},
        )
        return Response(ResellerSerializer(reseller).data)


class CustomerViewSet(viewsets.ModelViewSet):
    queryset = Customer.objects.select_related("reseller").all()
    serializer_class = CustomerSerializer
    filterset_fields = ["country", "is_archived", "reseller"]
    search_fields = [
        "customer_code",
        "company_name_en",
        "company_name_ar",
        "email",
        "vat_number",
        "cr_number",
    ]
    ordering_fields = ["customer_code", "company_name_en", "created_at"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "export_csv"):
            return [IsResellerOrStaff(), RequiresAdminMFA()]
        if self.action in ("create", "update", "partial_update", "import_csv"):
            return [IsSalesTeam(), RequiresAdminMFA()]
        return [IsLicenseAdmin(), RequiresAdminMFA()]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        qs = scope_queryset_for_user(qs, user, reseller_field="reseller_id", customer_field="id")
        if self.request.query_params.get("include_archived") != "true":
            qs = qs.filter(is_archived=False)
        return qs

    def perform_create(self, serializer):
        extra = {}
        if self.request.user.role == Role.RESELLER and self.request.user.reseller_scope_id:
            extra["reseller_id"] = self.request.user.reseller_scope_id
        obj = serializer.save(**extra)
        record_audit_event(
            action="customers.customer_created",
            actor=self.request.user,
            resource_type="Customer",
            resource_id=str(obj.id),
            changes={"customer_code": obj.customer_code, "company_name_en": obj.company_name_en},
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="customers.customer_updated",
            actor=self.request.user,
            resource_type="Customer",
            resource_id=str(obj.id),
            changes={"customer_code": obj.customer_code},
        )

    def destroy(self, request, *args, **kwargs):
        return Response(
            {"detail": "Customers cannot be hard-deleted. Use POST /archive/ instead."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        customer = self.get_object()
        customer.archive()
        record_audit_event(
            action="customers.customer_archived",
            actor=request.user,
            resource_type="Customer",
            resource_id=str(customer.id),
            changes={"customer_code": customer.customer_code, "is_archived": True},
        )
        return Response(CustomerSerializer(customer).data)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        customer = Customer.objects.get(pk=pk)
        customer.restore()
        record_audit_event(
            action="customers.customer_restored",
            actor=request.user,
            resource_type="Customer",
            resource_id=str(customer.id),
            changes={"customer_code": customer.customer_code, "is_archived": False},
        )
        return Response(CustomerSerializer(customer).data)

    @action(detail=False, methods=["get"], url_path="export-csv")
    def export_csv(self, request):
        qs = self.filter_queryset(self.get_queryset())
        csv_body = export_customers_csv(qs)
        record_audit_event(
            action="customers.csv_exported",
            actor=request.user,
            resource_type="Customer",
            metadata={"row_count": qs.count()},
        )
        response = HttpResponse(csv_body, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="sparkwings-customers.csv"'
        return response

    @action(
        detail=False,
        methods=["post"],
        url_path="import-csv",
        parser_classes=[MultiPartParser, FormParser],
    )
    def import_csv(self, request):
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "CSV file field 'file' is required."}, status=400)
        if uploaded.size > MAX_CSV_BYTES:
            return Response({"detail": "CSV file exceeds 5 MiB limit."}, status=400)
        try:
            text = uploaded.read().decode("utf-8")
        except UnicodeDecodeError:
            return Response({"detail": "CSV file must be UTF-8 encoded."}, status=400)

        dry_run = str(request.query_params.get("dry_run", "")).lower() in ("1", "true", "yes")
        on_duplicate = request.data.get("on_duplicate", "skip")
        try:
            summary = import_customers_csv(
                text,
                actor=request.user,
                dry_run=dry_run,
                on_duplicate=on_duplicate,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        return Response(summary, status=200 if not summary["errors"] else 207)
