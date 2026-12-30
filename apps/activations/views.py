"""API views for TradeFlow V1, VanFlow adapter, V2 activations, and offline *.lic engine."""

from __future__ import annotations

import json

from django.http import JsonResponse
from rest_framework import generics
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import (
    IsResellerOrStaff,
    IsSupportTeam,
    RequiresAdminMFA,
    scope_queryset_for_user,
)
from apps.core.middleware import get_client_ip

from .models import Activation, OfflineActivationRequest
from .serializers import (
    ActivationSerializer,
    OfflineActivationInputSerializer,
    OfflineRequestLogSerializer,
)
from .services import (
    ActivationError,
    _extract_bearer_key,
    process_offline_request,
    process_online_v1_or_v2,
    process_vanflow_activate,
    process_vanflow_release,
    process_vanflow_validate,
)


class _PublicClientThrottle(AnonRateThrottle):
    rate = "120/minute"


# ---------------------------------------------------------------------------
# Backward-Compatible TradeFlow V1 Endpoints (NO redirects, NO 404 on bad key)
# ---------------------------------------------------------------------------
class V1ActivateView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PublicClientThrottle]

    def post(self, request):
        raw_key = _extract_bearer_key(request)
        http_status, payload = process_online_v1_or_v2(
            raw_key=raw_key,
            body=request.data,
            is_verify=False,
            is_v2=False,
            ip_address=get_client_ip(),
        )
        return Response(payload, status=http_status)


class V1VerifyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PublicClientThrottle]

    def post(self, request):
        raw_key = _extract_bearer_key(request)
        http_status, payload = process_online_v1_or_v2(
            raw_key=raw_key,
            body=request.data,
            is_verify=True,
            is_v2=False,
            ip_address=get_client_ip(),
        )
        return Response(payload, status=http_status)


# ---------------------------------------------------------------------------
# VanFlow ERP Adapter Endpoints (`vanflow-license/1`)
# ---------------------------------------------------------------------------
class VanFlowActivateView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PublicClientThrottle]

    def post(self, request):
        raw_key = str(request.data.get("license_key") or _extract_bearer_key(request)).strip()
        http_status, payload = process_vanflow_activate(
            raw_key=raw_key, body=request.data, ip_address=get_client_ip()
        )
        return Response(payload, status=http_status)


class VanFlowValidateView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PublicClientThrottle]

    def post(self, request):
        http_status, payload = process_vanflow_validate(body=request.data, ip_address=get_client_ip())
        return Response(payload, status=http_status)


class VanFlowReleaseView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PublicClientThrottle]

    def post(self, request):
        http_status, payload = process_vanflow_release(body=request.data)
        return Response(payload, status=http_status)


# ---------------------------------------------------------------------------
# V2 Endpoints & Offline Activation Engine
# ---------------------------------------------------------------------------
class V2ActivateView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PublicClientThrottle]

    def post(self, request):
        raw_key = _extract_bearer_key(request) or str(request.data.get("license_key", "")).strip()
        http_status, payload = process_online_v1_or_v2(
            raw_key=raw_key,
            body=request.data,
            is_verify=False,
            is_v2=True,
            ip_address=get_client_ip(),
        )
        return Response(payload, status=http_status)


class V2VerifyView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [_PublicClientThrottle]

    def post(self, request):
        raw_key = _extract_bearer_key(request) or str(request.data.get("license_key", "")).strip()
        http_status, payload = process_online_v1_or_v2(
            raw_key=raw_key,
            body=request.data,
            is_verify=True,
            is_v2=True,
            ip_address=get_client_ip(),
        )
        return Response(payload, status=http_status)


class OfflineActivationView(APIView):
    """Uploads V2, legacy V1, or VanFlow request JSON and downloads signed *.lic / *.vflic."""

    permission_classes = [IsSupportTeam, RequiresAdminMFA]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        serializer = OfflineActivationInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        req_data = serializer.validated_data.get("request_json")
        uploaded = request.FILES.get("file")
        if uploaded:
            if uploaded.size > 100_000:
                return Response({"detail": "Offline request file exceeds 100 KB limit."}, status=400)
            try:
                req_data = json.loads(uploaded.read().decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return Response({"detail": "Uploaded file is not valid UTF-8 JSON."}, status=400)
        if not req_data:
            return Response({"detail": "Provide either 'file' upload or 'request_json'."}, status=400)

        try:
            envelope, filename, _log = process_offline_request(
                lic=serializer.validated_data["license"],
                request_data=req_data,
                actor=request.user,
                lease_mode=serializer.validated_data["lease_mode"],
                custom_lease_days=serializer.validated_data.get("custom_lease_days"),
                max_age_hours=serializer.validated_data.get("max_age_hours"),
            )
        except ActivationError as exc:
            return Response(
                {"detail": exc.message, "status": exc.v1_status},
                status=exc.status_code,
            )

        response = JsonResponse(envelope, json_dumps_params={"indent": 2})
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "no-store, private"
        return response


class ActivationListView(generics.ListAPIView):
    serializer_class = ActivationSerializer
    permission_classes = [IsResellerOrStaff, RequiresAdminMFA]
    filterset_fields = ["status", "source", "product__slug", "license"]
    ordering_fields = ["activated_at", "last_verified_at"]

    def get_queryset(self):
        qs = Activation.objects.select_related("license__customer", "product").all()
        return scope_queryset_for_user(
            qs,
            self.request.user,
            reseller_field="license__customer__reseller_id",
            customer_field="license__customer_id",
        )


class OfflineRequestLogListView(generics.ListAPIView):
    serializer_class = OfflineRequestLogSerializer
    permission_classes = [IsSupportTeam, RequiresAdminMFA]
    queryset = OfflineActivationRequest.objects.select_related("license").all()
    filterset_fields = ["request_format", "status", "license"]
