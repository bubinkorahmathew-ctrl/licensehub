"""Core activation, verification, concurrency locking, and offline signing engine."""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.services import record_audit_event
from apps.licensing import crypto
from apps.licensing.models import License, LicenseStatus
from apps.licensing.services import get_active_signing_key, lookup_license_by_key
from apps.products.models import Product

from .models import (
    Activation,
    ActivationSource,
    ActivationStatus,
    ConsumedNonce,
    OfflineActivationRequest,
    OfflineRequestFormat,
)

HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
DAY_SECONDS = 86_400

VANFLOW_EDITION_FEATURES = {
    "lite": [
        "van_sales",
        "invoicing",
        "printing",
        "payments",
        "returns",
        "day_closing",
        "offline_sync",
        "zatca_phase1",
        "zatca_phase2",
    ],
    "pro": [
        "van_sales",
        "invoicing",
        "printing",
        "payments",
        "returns",
        "day_closing",
        "offline_sync",
        "zatca_phase1",
        "zatca_phase2",
        "odoo_integration",
        "advanced_reports",
        "multi_warehouse",
        "api_access",
    ],
}


class ActivationError(Exception):
    """Structured error carrying HTTP status, V1 status, and VanFlow error code."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        v1_status: str = "unregistered",
        vf_code: str = "invalid_key",
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.v1_status = v1_status
        self.vf_code = vf_code


def _extract_bearer_key(request) -> str:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return ""
    return auth[7:].strip()


def _resolve_product_by_code(code: str) -> Product | None:
    if not code or not isinstance(code, str):
        return None
    normalized = code.strip()
    prod = Product.objects.filter(v1_product_code=normalized.lower(), is_archived=False).first()
    if prod:
        return prod
    for candidate in Product.objects.filter(is_archived=False):
        if normalized in (candidate.external_aliases or []) or normalized.lower() == candidate.slug:
            return candidate
    return None


def _compute_until_ts(issued_ts: int, expires_at, lease_days: int) -> int:
    lease_until = issued_ts + int(lease_days) * DAY_SECONDS
    if expires_at is not None:
        exp_ts = int(expires_at.timestamp())
        return min(lease_until, exp_ts)
    return lease_until


def _build_v1_payload(
    lic: License,
    *,
    device: str,
    nonce: str,
    status: str,
    issued_ts: int,
    lease_days: int | None = None,
) -> dict:
    snap = lic.entitlements_snapshot or {}
    product_code = snap.get("v1_product_code") or lic.product.v1_product_code
    base = {
        "license": str(lic.id),
        "product": product_code,
        "device": device,
        "nonce": nonce,
        "status": status,
        "issued": int(issued_ts),
    }
    if status != "active":
        return base

    effective_lease = lease_days if lease_days is not None else lic.offline_lease_days
    expires_ts = None if lic.expires_at is None else int(lic.expires_at.timestamp())
    until_ts = _compute_until_ts(int(issued_ts), lic.expires_at, effective_lease)

    limits = dict(snap.get("limits") or {})
    if product_code == "tradeflow":
        limits.setdefault("users", 5)
        limits.setdefault("pos", 2)
        limits.setdefault("branches", 1)
        limits.setdefault("warehouses", None)
        limits.setdefault("companies", 1)

    features = set(snap.get("features") or [])
    if product_code == "tradeflow" and "all" in features:
        # Some V1 licenses carry "all", which TradeFlow does not know: send the real names.
        features.remove("all")
        features.update(lic.product.features.filter(is_active=True).values_list("code", flat=True))

    # TradeFlow accepts a missing edition or type, but rejects an empty string.
    optional = {"edition": snap.get("v1_edition_alias"), "type": snap.get("v1_type_alias")}
    return {
        **base,
        **{name: value for name, value in optional.items() if value},
        "expires": expires_ts,  # MUST be present and literally null for perpetual
        "until": int(until_ts),
        "features": sorted(features),
        "limits": limits,
    }


def _sign_v1(payload: dict) -> dict:
    sk = get_active_signing_key()
    priv = crypto.load_ed25519_private_key(sk.private_key_ref)
    return crypto.sign_v1_envelope(payload, priv, kid=sk.kid)


def _sign_vanflow(payload: dict) -> tuple[dict, str]:
    sk = get_active_signing_key()
    priv = crypto.load_ed25519_private_key(sk.private_key_ref)
    return crypto.sign_vanflow_envelope(payload, priv, kid=sk.kid), sk.kid


def _consume_nonce(*, product_slug: str, nonce: str, source: str, lic: License | None = None) -> None:
    try:
        with transaction.atomic():
            ConsumedNonce.objects.create(
                product_slug=product_slug,
                nonce=nonce,
                source=source,
                license=lic,
            )
    except IntegrityError as exc:
        raise ActivationError(
            "Request nonce has already been consumed.",
            status_code=409,
            v1_status="unregistered",
            vf_code="replayed_nonce",
        ) from exc


def _resolve_offline_lease_days(lic: License, mode: str, custom_days: int | None = None) -> int:
    """Computes offline lease days (7/15/30/90/custom/contract, default 7, never past expiry)."""
    mode_norm = (mode or "7").strip().lower()
    if mode_norm == "contract":
        if lic.expires_at is None:
            return 365
        remaining = max(1, (lic.expires_at - timezone.now()).days)
        return remaining
    if mode_norm == "custom":
        if not custom_days or custom_days < 1 or custom_days > 3650:
            raise ActivationError("Custom lease days must be between 1 and 3650.", status_code=400)
        return int(custom_days)
    if mode_norm in {"7", "15", "30", "90"}:
        return int(mode_norm)
    return int(lic.offline_lease_days or getattr(settings, "DEFAULT_OFFLINE_LEASE_DAYS", 7))


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _build_vanflow_payload(
    lic: License,
    *,
    installation_id: str,
    deployment_kind: str = "installation",
    issued_at: datetime,
    lease_days: int | None = None,
) -> dict:
    snap = lic.entitlements_snapshot or {}
    raw_edition = (snap.get("v1_edition_alias") or snap.get("edition_slug") or "lite").lower()
    vf_edition = "pro" if raw_edition in ("pro", "professional", "enterprise") else "lite"
    raw_plan = (snap.get("v1_type_alias") or snap.get("duration_type") or "annual").lower()
    vf_plan = raw_plan if raw_plan in ("trial", "monthly", "annual", "perpetual") else "annual"
    raw_limits = snap.get("limits") or {}

    def _lim(key_max: str, key_short: str):
        if key_max in raw_limits:
            return raw_limits[key_max]
        return raw_limits.get(key_short)

    features = list(snap.get("features") or VANFLOW_EDITION_FEATURES[vf_edition])
    offline_days = int(lease_days if lease_days is not None else lic.offline_lease_days or 7)
    offline_days = max(0, min(30, offline_days))

    return {
        "product": "VANFLOW",
        "license_id": str(lic.id),
        "key_hint": lic.key_hint,
        "customer_name": lic.customer.company_name_en,
        "edition": vf_edition,
        "plan": vf_plan,
        "environment": "production",
        "installation_id": installation_id,
        "deployment_kind": (
            deployment_kind if deployment_kind in ("installation", "cloud") else "installation"
        ),
        "issued_at": _iso_utc(issued_at),
        "valid_from": _iso_utc(lic.valid_from),
        "expires_at": _iso_utc(lic.expires_at),
        "limits": {
            "max_vans": _lim("max_vans", "vans"),
            "max_salesmen": _lim("max_salesmen", "salesmen"),
            "max_users": _lim("max_users", "users"),
            "max_branches": _lim("max_branches", "branches"),
            "max_companies": _lim("max_companies", "companies"),
        },
        "features": features,
        "validation_interval_hours": 24,
        "offline_grace_days": offline_days,
        "online_validation": True,
    }


def _lock_and_activate_binding(
    *,
    lic: License,
    device: str,
    installation_id: str,
    source: str,
    is_verify: bool,
    ip_address: str = "",
    os_info: str = "",
    app_version: str = "",
) -> tuple[Activation | None, str]:
    """Row-locked activation / idempotent reactivation / capacity enforcement.

    Must be called inside `transaction.atomic()`.
    Returns `(activation_or_none, status_code)`.
    """
    locked_lic = (
        License.objects.select_for_update()
        .select_related("product", "customer", "edition")
        .get(pk=lic.pk)
    )
    now = timezone.now()
    eff_status = locked_lic.effective_status(now)
    if eff_status != LicenseStatus.ACTIVE:
        return None, ("suspended" if eff_status == LicenseStatus.REVOKED else eff_status)

    existing = Activation.objects.select_for_update().filter(
        license=locked_lic,
        device_fingerprint=device,
        installation_id=installation_id,
    ).first()

    if existing:
        if existing.status in (ActivationStatus.RELEASED, ActivationStatus.REVOKED):
            if is_verify:
                return existing, "released"
            # Reactivating a previously released device counts against max_installations
            active_count = Activation.objects.filter(
                license=locked_lic, status=ActivationStatus.ACTIVE
            ).count()
            if active_count >= locked_lic.max_installations:
                return existing, "capacity"
            existing.status = ActivationStatus.ACTIVE
            existing.released_at = None
            existing.source = source
        existing.last_verified_at = now
        if ip_address:
            existing.last_ip = ip_address[:64]
        if os_info:
            existing.os_info = os_info[:160]
        if app_version:
            existing.app_version = app_version[:64]
        existing.save()
        return existing, "active"

    # For verify() on an unregistered device, refuse instead of silently consuming a seat
    if is_verify:
        return None, "unregistered"

    active_count = Activation.objects.filter(
        license=locked_lic, status=ActivationStatus.ACTIVE
    ).count()
    if active_count >= locked_lic.max_installations:
        return None, "capacity"

    binding = Activation.objects.create(
        license=locked_lic,
        product=locked_lic.product,
        device_fingerprint=device,
        installation_id=installation_id,
        os_info=os_info[:160],
        app_version=app_version[:64],
        last_ip=ip_address[:64],
        status=ActivationStatus.ACTIVE,
        source=source,
        activated_at=now,
        last_verified_at=now,
    )
    return binding, "active"


def process_online_v1_or_v2(
    *,
    raw_key: str,
    body: dict,
    is_verify: bool,
    is_v2: bool = False,
    ip_address: str = "",
) -> tuple[int, dict]:
    """Handles TradeFlow V1 (`/v1/activate/`, `/v1/verify/`) and V2 online calls."""
    if not raw_key:
        return 401, {"status": "unregistered"}

    if not isinstance(body, dict):
        return 400, {"status": "unregistered"}

    product_code = body.get("product", "")
    device = str(body.get("device", "")).strip()
    nonce = str(body.get("nonce", "")).strip()
    ts = body.get("ts")
    installation_id = str(body.get("installation_id", "")).strip() if is_v2 else ""

    if not isinstance(product_code, str) or not product_code:
        return 400, {"status": "unregistered"}
    if not HEX64_RE.fullmatch(device):
        return 400, {"status": "unregistered"}
    if not HEX64_RE.fullmatch(nonce):
        return 400, {"status": "unregistered"}
    if type(ts) is not int or ts <= 0:
        return 400, {"status": "clock"}

    product = _resolve_product_by_code(product_code)
    if not product:
        return 403, {"status": "unregistered"}

    lic = lookup_license_by_key(raw_key)
    if not lic or lic.product_id != product.id:
        return 401, {"status": "unregistered"}

    now_ts = int(time.time())
    tolerance = int(getattr(settings, "ONLINE_CLOCK_TOLERANCE_SECONDS", 300))
    if abs(now_ts - ts) > tolerance:
        payload = _build_v1_payload(lic, device=device, nonce=nonce, status="clock", issued_ts=now_ts)
        return 403, _sign_v1(payload)

    # Consume nonce to prevent replay
    try:
        _consume_nonce(product_slug=product.slug, nonce=nonce, source="online", lic=lic)
    except ActivationError:
        return 409, {"status": "unregistered"}

    source = (
        ActivationSource.ONLINE_V2 if is_v2 else ActivationSource.ONLINE_V1
    )
    with transaction.atomic():
        _binding, result_status = _lock_and_activate_binding(
            lic=lic,
            device=device,
            installation_id=installation_id,
            source=source,
            is_verify=is_verify,
            ip_address=ip_address,
            os_info=str(body.get("os_info", "")),
            app_version=str(body.get("app_version", "")),
        )

    payload = _build_v1_payload(lic, device=device, nonce=nonce, status=result_status, issued_ts=now_ts)
    envelope = _sign_v1(payload)

    record_audit_event(
        action="activations.online_verify" if is_verify else "activations.online_activate",
        resource_type="License",
        resource_id=str(lic.id),
        metadata={
            "product": product.slug,
            "device_prefix": device[:12],
            "result_status": result_status,
            "source": source,
        },
        ip_address=ip_address,
    )
    http_status = 200 if result_status == "active" else 403
    return http_status, envelope


def process_offline_request(
    *,
    lic: License,
    request_data: dict,
    actor=None,
    lease_mode: str = "7",
    custom_lease_days: int | None = None,
    max_age_hours: int | None = None,
) -> tuple[dict, str, OfflineActivationRequest]:
    """Processes uploaded V2, legacy V1, or VanFlow offline JSON request files.

    Does NOT enforce the 5-minute online timestamp check; instead applies a
    configurable manual-transfer validity window (`OFFLINE_REQUEST_MAX_AGE_HOURS`).
    Returns `(signed_envelope_dict, suggested_filename, audit_record)`.
    """
    if not isinstance(request_data, dict):
        raise ActivationError("Offline request must be a JSON object.", status_code=400)

    is_vanflow = request_data.get("format") == "vanflow-license-request/1"
    is_v2 = request_data.get("version") == 2 or ("installation_id" in request_data and not is_vanflow)

    if is_vanflow:
        req_format = OfflineRequestFormat.VANFLOW_V1
        product_code = str(request_data.get("product", ""))
        device = str(request_data.get("installation_id", "")).strip()
        installation_id = device
        nonce = str(request_data.get("nonce", "")).strip()
        created_at_str = str(request_data.get("created_at", "")).strip()
        try:
            req_dt = datetime.fromisoformat(created_at_str.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ActivationError("Invalid created_at ISO timestamp.", status_code=400) from exc
        if not HEX32_RE.fullmatch(nonce) and not HEX64_RE.fullmatch(nonce):
            raise ActivationError("Invalid VanFlow request nonce.", status_code=400)
        source = ActivationSource.OFFLINE_VANFLOW
        filename = f"{lic.product.slug}-{str(lic.id)[:8]}.vflic"
    else:
        req_format = OfflineRequestFormat.V2 if is_v2 else OfflineRequestFormat.V1_LEGACY
        product_code = str(request_data.get("product", ""))
        device = str(request_data.get("device", "")).strip()
        installation_id = str(request_data.get("installation_id", "")).strip() if is_v2 else ""
        nonce = str(request_data.get("nonce", "")).strip()
        ts = request_data.get("ts")
        if not HEX64_RE.fullmatch(device):
            raise ActivationError("Offline request 'device' must be 64 lowercase hex chars.", status_code=400)
        if not HEX64_RE.fullmatch(nonce):
            raise ActivationError("Offline request 'nonce' must be 64 lowercase hex chars.", status_code=400)
        if type(ts) is not int or ts <= 0:
            raise ActivationError("Offline request 'ts' must be a positive integer.", status_code=400)
        req_dt = datetime.fromtimestamp(ts, tz=UTC)
        source = ActivationSource.OFFLINE_V2 if is_v2 else ActivationSource.OFFLINE_V1
        filename = f"{lic.product.slug}-{str(lic.id)[:8]}.lic"

    product = _resolve_product_by_code(product_code)
    if not product or product.id != lic.product_id:
        raise ActivationError("Offline request product does not match license.", status_code=400)

    # Apply configurable manual-transfer validity window (NOT the 5-min online window!)
    validity_hours = int(
        max_age_hours
        if max_age_hours is not None
        else getattr(settings, "OFFLINE_REQUEST_MAX_AGE_HOURS", 168)
    )
    now = timezone.now()
    if req_dt < now - timedelta(hours=validity_hours) or req_dt > now + timedelta(hours=24):
        raise ActivationError(
            f"Offline request timestamp is outside the {validity_hours}-hour transfer window.",
            status_code=400,
            v1_status="clock",
        )

    lease_days = _resolve_offline_lease_days(lic, lease_mode, custom_lease_days)
    # Cap offline lease so it NEVER exceeds contract expiry
    if lic.expires_at is not None:
        max_remaining = max(0, (lic.expires_at - now).days)
        if lic.expires_at <= now:
            raise ActivationError("License has expired.", status_code=403, v1_status="expired")
        if max_remaining > 0:
            lease_days = min(lease_days, max_remaining)

    _consume_nonce(product_slug=product.slug, nonce=nonce, source="offline", lic=lic)

    with transaction.atomic():
        binding, result_status = _lock_and_activate_binding(
            lic=lic,
            device=device,
            installation_id=installation_id,
            source=source,
            is_verify=False,
        )
        if result_status != "active":
            raise ActivationError(
                f"Cannot issue offline license: {result_status}.",
                status_code=403,
                v1_status=result_status,
            )

        if is_vanflow:
            payload = _build_vanflow_payload(
                lic,
                installation_id=installation_id,
                deployment_kind=str(request_data.get("deployment_kind", "installation")),
                issued_at=now,
                lease_days=lease_days,
            )
            envelope, kid = _sign_vanflow(payload)
        else:
            payload = _build_v1_payload(
                lic,
                device=device,
                nonce=nonce,
                status="active",
                issued_ts=int(now.timestamp()),
                lease_days=lease_days,
            )
            envelope = _sign_v1(payload)
            kid = envelope.get("kid", "")

        offline_log = OfflineActivationRequest.objects.create(
            license=lic,
            activation=binding,
            requested_by=actor if (actor and actor.is_authenticated) else None,
            request_format=req_format,
            device_fingerprint=device,
            installation_id=installation_id,
            nonce=nonce,
            request_ts=req_dt,
            lease_days=lease_days,
            signing_key_kid=kid,
            exported_filename=filename,
            status="issued",
        )

    record_audit_event(
        action="activations.offline_license_issued",
        actor=actor if (actor and actor.is_authenticated) else None,
        resource_type="License",
        resource_id=str(lic.id),
        metadata={
            "format": req_format,
            "lease_days": lease_days,
            "kid": kid,
            "device_prefix": device[:12],
        },
    )
    return envelope, filename, offline_log


def process_vanflow_activate(*, raw_key: str, body: dict, ip_address: str = "") -> tuple[int, dict]:
    if not raw_key:
        return 401, {"error": {"code": "invalid_key", "message": "License key is required."}}
    product = _resolve_product_by_code(str(body.get("product", "")))
    if not product or product.slug != "vanflow":
        return 400, {"error": {"code": "unknown_product", "message": "Expected product VANFLOW."}}
    req_obj = body.get("request") or {}
    installation_id = str(req_obj.get("installation_id", "")).strip()
    if not installation_id:
        return 400, {"error": {"code": "invalid_request", "message": "installation_id is required."}}
    nonce = str(req_obj.get("nonce", "")).strip()
    if nonce:
        lic = lookup_license_by_key(raw_key)
        if not lic or lic.product_id != product.id:
            return 401, {"error": {"code": "invalid_key", "message": "Invalid VanFlow license key."}}
        try:
            _consume_nonce(product_slug=product.slug, nonce=nonce, source="online", lic=lic)
        except ActivationError:
            return 409, {"error": {"code": "replayed_nonce", "message": "Nonce already consumed."}}
    else:
        lic = lookup_license_by_key(raw_key)
        if not lic or lic.product_id != product.id:
            return 401, {"error": {"code": "invalid_key", "message": "Invalid VanFlow license key."}}

    with transaction.atomic():
        _binding, result_status = _lock_and_activate_binding(
            lic=lic,
            device=installation_id,
            installation_id=installation_id,
            source=ActivationSource.ONLINE_VANFLOW,
            is_verify=False,
            ip_address=ip_address,
            app_version=str(req_obj.get("app_version", "")),
        )
    if result_status != "active":
        code_map = {
            "capacity": "activation_limit",
            "expired": "expired",
            "suspended": "revoked",
            "released": "released",
        }
        return 403, {
            "error": {
                "code": code_map.get(result_status, result_status),
                "message": f"Activation refused: {result_status}.",
            }
        }
    payload = _build_vanflow_payload(
        lic,
        installation_id=installation_id,
        deployment_kind=str(req_obj.get("deployment_kind", "installation")),
        issued_at=timezone.now(),
    )
    envelope, _kid = _sign_vanflow(payload)
    return 200, {"license": envelope}


def process_vanflow_validate(*, body: dict, ip_address: str = "") -> tuple[int, dict]:
    license_id = str(body.get("license_id", "")).strip()
    installation_id = str(body.get("installation_id", "")).strip()
    lic = License.objects.select_related("product", "customer", "edition").filter(
        pk=license_id, product__slug="vanflow", is_archived=False
    ).first()
    if not lic:
        return 404, {"error": {"code": "unknown_license", "message": "Unknown license ID."}}
    with transaction.atomic():
        _binding, result_status = _lock_and_activate_binding(
            lic=lic,
            device=installation_id,
            installation_id=installation_id,
            source=ActivationSource.ONLINE_VANFLOW,
            is_verify=True,
            ip_address=ip_address,
        )
    if result_status != "active":
        code_map = {
            "expired": "expired",
            "suspended": "revoked",
            "released": "released",
            "unregistered": "unknown_license",
        }
        return 403, {
            "error": {
                "code": code_map.get(result_status, result_status),
                "message": f"Validation refused: {result_status}.",
            }
        }
    payload = _build_vanflow_payload(lic, installation_id=installation_id, issued_at=timezone.now())
    envelope, _kid = _sign_vanflow(payload)
    return 200, {"license": envelope}


def process_vanflow_release(*, body: dict) -> tuple[int, dict]:
    license_id = str(body.get("license_id", "")).strip()
    installation_id = str(body.get("installation_id", "")).strip()
    with transaction.atomic():
        binding = Activation.objects.select_for_update().filter(
            license_id=license_id,
            product__slug="vanflow",
            installation_id=installation_id,
            status=ActivationStatus.ACTIVE,
        ).first()
        if not binding:
            return 404, {"error": {"code": "unknown_license", "message": "Active binding not found."}}
        binding.status = ActivationStatus.RELEASED
        binding.released_at = timezone.now()
        binding.save(update_fields=["status", "released_at", "updated_at"])
    record_audit_event(
        action="activations.vanflow_released",
        resource_type="License",
        resource_id=license_id,
        metadata={"installation_id": installation_id},
    )
    return 200, {"released": True, "license_id": license_id}
