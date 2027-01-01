"""DRF API views for accounts, RBAC roles, TOTP MFA lifecycle, and AuditLogs."""

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .models import AuditLog, Role
from .permissions import (
    IsAuditLogReader,
    RequiresAdminMFA,
    clear_mfa_session,
    has_verified_mfa_session,
    mark_mfa_session_verified,
)
from .serializers import (
    AuditLogSerializer,
    MFACodeSerializer,
    MFASetupRequestSerializer,
    RoleSerializer,
    UserProfileSerializer,
)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        data = UserProfileSerializer(request.user).data
        data["mfa_session_verified"] = has_verified_mfa_session(request)
        return Response(data)

    def patch(self, request):
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        services.record_audit_event(
            action="accounts.profile_updated",
            actor=request.user,
            resource_type="User",
            resource_id=str(request.user.id),
            changes=serializer.validated_data,
        )
        return Response(serializer.data)


class RoleListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        roles = [{"code": code, "label": str(label)} for code, label in Role.choices]
        return Response(RoleSerializer(roles, many=True).data)


class MFASetupView(APIView):
    """Initiates TOTP enrollment; returns secret + QR SVG once."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # Otherwise a stolen password would be enough to replace the authenticator.
        if request.user.mfa_enabled and not has_verified_mfa_session(request):
            return Response(
                {"code": "mfa_required", "detail": "Verify your current authenticator first."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = MFASetupRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        payload = services.initiate_mfa_setup(request.user, label=serializer.validated_data["label"])
        return Response(payload, status=status.HTTP_200_OK)


class MFAConfirmView(APIView):
    """Confirms TOTP enrollment and returns single-use recovery codes once."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "mfa_verify"

    def post(self, request):
        serializer = MFACodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recovery_codes = services.confirm_mfa_setup(request.user, serializer.validated_data["code"])
        if recovery_codes is None:
            return Response(
                {"detail": "Invalid or expired verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        mark_mfa_session_verified(request, request.user)
        return Response({"mfa_enabled": True, "recovery_codes": recovery_codes})


class MFAVerifyView(APIView):
    """Verifies TOTP or single-use recovery code for the current session."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "mfa_verify"

    def post(self, request):
        serializer = MFACodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ok = services.verify_mfa_challenge(request.user, serializer.validated_data["code"])
        if not ok:
            return Response(
                {"detail": "Invalid verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        mark_mfa_session_verified(request, request.user)
        return Response({"mfa_session_verified": True})


class MFADisableView(APIView):
    """Disables MFA after verifying a valid TOTP/recovery code."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "mfa_verify"

    def post(self, request):
        serializer = MFACodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not services.verify_mfa_challenge(request.user, serializer.validated_data["code"]):
            return Response(
                {"detail": "Invalid verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        services.disable_mfa(request.user, actor=request.user)
        clear_mfa_session(request)
        return Response({"mfa_enabled": False})


class AuditLogListView(generics.ListAPIView):
    """Read-only, immutable audit trail (Super Admin & License Admin + verified MFA)."""

    serializer_class = AuditLogSerializer
    permission_classes = [IsAuditLogReader, RequiresAdminMFA]
    queryset = AuditLog.objects.all()
    filterset_fields = ["action", "actor_role", "resource_type", "resource_id", "correlation_id"]
    ordering_fields = ["created_at", "action"]


class AuditLogVerifyChainView(APIView):
    """Verifies tamper-evident SHA-256 hash chain across AuditLog rows."""

    permission_classes = [IsAuditLogReader, RequiresAdminMFA]

    def get(self, request):
        valid, broken_id = services.verify_audit_chain()
        return Response({"valid": valid, "broken_record_id": broken_id})
