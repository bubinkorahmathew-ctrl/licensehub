"""Licensing DRF views: plans, signing keys, public trust export, show-once license issuance."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import (
    IsInternalStaff,
    IsLicenseAdmin,
    IsResellerOrStaff,
    IsSuperAdmin,
    RequiresAdminMFA,
    scope_queryset_for_user,
)
from apps.accounts.services import record_audit_event

from . import services
from .models import License, LicenseStatus, Plan, SigningKey
from .serializers import (
    LicenseExtendSerializer,
    LicenseIssueSerializer,
    LicenseReadSerializer,
    LicenseStatusActionSerializer,
    PlanSerializer,
    SigningKeySerializer,
)


def _no_store(response: Response) -> Response:
    response["Cache-Control"] = "no-store, private"
    response["Pragma"] = "no-cache"
    return response


class TrustedKeysPublicView(APIView):
    """Exports Ed25519 public keys ONLY for client verification config (no private keys)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(services.export_trusted_public_keys())


class SigningKeyViewSet(viewsets.ModelViewSet):
    queryset = SigningKey.objects.all()
    serializer_class = SigningKeySerializer
    permission_classes = [IsSuperAdmin, RequiresAdminMFA]

    def destroy(self, request, *args, **kwargs):
        return Response(
            {"detail": "Signing keys cannot be deleted to preserve verification history."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def perform_create(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="licensing.signing_key_registered",
            actor=self.request.user,
            resource_type="SigningKey",
            resource_id=str(obj.id),
            changes={"kid": obj.kid},
        )

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        sk = self.get_object()
        sk = services.activate_signing_key(sk, actor=request.user)
        return Response(SigningKeySerializer(sk).data)


class PlanViewSet(viewsets.ModelViewSet):
    queryset = Plan.objects.select_related("product", "edition").all()
    serializer_class = PlanSerializer
    filterset_fields = ["product__slug", "edition__slug", "currency", "duration_type", "is_active"]
    ordering_fields = ["price", "created_at"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsInternalStaff(), RequiresAdminMFA()]
        return [IsLicenseAdmin(), RequiresAdminMFA()]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("include_archived") != "true":
            qs = qs.filter(is_archived=False)
        return qs

    def destroy(self, request, *args, **kwargs):
        return Response(
            {"detail": "Plans cannot be hard-deleted. Archive instead."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        plan = self.get_object()
        plan.archive()
        record_audit_event(
            action="licensing.plan_archived",
            actor=request.user,
            resource_type="Plan",
            resource_id=str(plan.id),
            changes={"code": plan.code},
        )
        return Response(PlanSerializer(plan).data)


class LicenseViewSet(viewsets.ReadOnlyModelViewSet):
    """Tenant-scoped license listing & lifecycle actions. Plaintext keys appear ONCE on creation."""

    queryset = License.objects.select_related("customer", "product", "edition", "plan").all()
    serializer_class = LicenseReadSerializer
    filterset_fields = ["status", "product__slug", "edition__slug", "customer", "is_archived"]
    ordering_fields = ["expires_at", "issued_at", "created_at"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsResellerOrStaff(), RequiresAdminMFA()]
        return [IsLicenseAdmin(), RequiresAdminMFA()]

    def get_queryset(self):
        qs = super().get_queryset()
        qs = scope_queryset_for_user(
            qs, self.request.user, reseller_field="customer__reseller_id", customer_field="customer_id"
        )
        if self.request.query_params.get("include_archived") != "true":
            qs = qs.filter(is_archived=False)
        return qs

    def create(self, request):
        serializer = LicenseIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        lic, plaintext_key = services.issue_license(
            actor=request.user,
            **serializer.validated_data,
        )
        data = LicenseReadSerializer(lic).data
        # Shown EXACTLY ONCE on generation — never retrievable again
        data["activation_key"] = plaintext_key
        data["warning"] = "Copy this activation key now. It will not be displayed again."
        return _no_store(Response(data, status=status.HTTP_201_CREATED))

    @action(detail=True, methods=["post"], url_path="rotate-key")
    def rotate_key(self, request, pk=None):
        lic = self.get_object()
        new_key = services.rotate_license_key(lic, actor=request.user)
        lic.refresh_from_db()
        data = LicenseReadSerializer(lic).data
        data["activation_key"] = new_key
        data["warning"] = "Previous activation key is now invalid. Copy this new key now."
        return _no_store(Response(data))

    @action(detail=True, methods=["post"])
    def suspend(self, request, pk=None):
        lic = self.get_object()
        s = LicenseStatusActionSerializer(data=request.data or {})
        s.is_valid(raise_exception=True)
        lic = services.set_license_status(
            lic, LicenseStatus.SUSPENDED, actor=request.user, reason=s.validated_data["reason"]
        )
        return Response(LicenseReadSerializer(lic).data)

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        lic = self.get_object()
        s = LicenseStatusActionSerializer(data=request.data or {})
        s.is_valid(raise_exception=True)
        lic = services.set_license_status(
            lic, LicenseStatus.ACTIVE, actor=request.user, reason=s.validated_data["reason"]
        )
        return Response(LicenseReadSerializer(lic).data)

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        lic = self.get_object()
        s = LicenseStatusActionSerializer(data=request.data or {})
        s.is_valid(raise_exception=True)
        lic = services.set_license_status(
            lic, LicenseStatus.REVOKED, actor=request.user, reason=s.validated_data["reason"]
        )
        return Response(LicenseReadSerializer(lic).data)

    @action(detail=True, methods=["post"])
    def extend(self, request, pk=None):
        lic = self.get_object()
        s = LicenseExtendSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        lic = services.extend_license(lic, add_days=s.validated_data["add_days"], actor=request.user)
        return Response(LicenseReadSerializer(lic).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        lic = self.get_object()
        lic.archive()
        record_audit_event(
            action="licensing.license_archived",
            actor=request.user,
            resource_type="License",
            resource_id=str(lic.id),
        )
        return Response(LicenseReadSerializer(lic).data)
