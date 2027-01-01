"""Licensing services: issuance, show-once key generation, rotation, lookup, and signing keys."""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.services import record_audit_event
from apps.customers.models import Customer
from apps.products.models import Edition, Feature, Product

from . import crypto
from .models import DURATION_DEFAULT_DAYS, DURATION_TO_V1_TYPE, License, LicenseStatus, Plan, SigningKey


def build_entitlements_snapshot(
    *,
    product: Product,
    edition: Edition,
    plan: Plan | None = None,
    limits_override: dict | None = None,
    features_override: list[str] | None = None,
    duration_type: str = "",
    v1_type_alias: str | None = None,
    deployment_type: str = "",
) -> dict:
    """Builds the immutable entitlements snapshot captured on license issuance.

    Mandatory compliance features (e.g. ZATCA, accounting, printing, receipts) are ALWAYS
    merged into the snapshot so they cannot be stripped accidentally.
    """
    if features_override is not None:
        features = set(features_override)
    elif plan is not None and plan.default_features:
        features = set(plan.default_features)
    else:
        features = set(
            Feature.objects.filter(product=product, editions=edition, is_active=True).values_list(
                "code", flat=True
            )
        )

    mandatory_codes = set(
        Feature.objects.filter(
            product=product, is_mandatory_compliance=True, is_active=True
        ).values_list("code", flat=True)
    )
    features |= mandatory_codes

    limits = dict(plan.default_limits) if (plan and plan.default_limits) else {}
    if limits_override is not None:
        limits.update(limits_override)

    # Guarantee required TradeFlow V1 keys exist on TradeFlow snapshots
    if product.slug == "tradeflow":
        limits.setdefault("users", 5)
        limits.setdefault("pos", 2)
        limits.setdefault("branches", 1)
        limits.setdefault("warehouses", None)
        limits.setdefault("companies", 1)

    resolved_duration_type = duration_type or (plan.duration_type if plan else "annual")
    resolved_v1_type = (
        v1_type_alias
        if v1_type_alias is not None
        else (plan.v1_type_alias if plan else DURATION_TO_V1_TYPE.get(resolved_duration_type, ""))
    )

    return {
        "product_slug": product.slug,
        "v1_product_code": product.v1_product_code,
        "edition_slug": edition.slug,
        "v1_edition_alias": edition.v1_edition_alias,
        "duration_type": resolved_duration_type,
        "v1_type_alias": resolved_v1_type,
        "deployment_type": deployment_type or (plan.deployment_type if plan else "on_premise"),
        "features": sorted(features),
        "limits": limits,
        "mandatory_compliance_features": sorted(mandatory_codes),
        "data_protection_policy": {
            "preserve_read_export_on_expiry": True,
            "preserve_zatca_phase2_on_expiry": True,
        },
    }


@transaction.atomic
def issue_license(
    *,
    customer: Customer,
    product: Product,
    edition: Edition,
    actor=None,
    plan: Plan | None = None,
    deployment_type: str = "",
    duration_days: int | None = None,
    is_perpetual: bool | None = None,
    expires_at=None,
    max_installations: int | None = None,
    offline_lease_days: int | None = None,
    limits_override: dict | None = None,
    features_override: list[str] | None = None,
    notes: str = "",
    explicit_legacy_key: str | None = None,
    legacy_id: str | None = None,
) -> tuple[License, str]:
    """Issues a License with immutable snapshot and returns `(license, plaintext_key)` ONCE."""
    now = timezone.now()
    if explicit_legacy_key:
        plaintext_key = crypto.normalize_activation_key(explicit_legacy_key)
        prefix = "SW-"
        is_legacy = True
    else:
        plaintext_key = crypto.generate_activation_key(product.key_prefix)
        prefix = product.key_prefix
        is_legacy = False

    key_hint, lookup_hash, salt, salted_digest = crypto.generate_key_hashes(plaintext_key)

    perpetual = is_perpetual
    if perpetual is None:
        perpetual = bool(plan and plan.duration_type == "perpetual")

    resolved_expires = expires_at
    if perpetual:
        resolved_expires = None
    elif resolved_expires is None:
        days = duration_days
        if days is None and plan is not None:
            days = plan.duration_days
        if days is None:
            days = DURATION_DEFAULT_DAYS.get("annual", 365)
        resolved_expires = now + timedelta(days=days)

    resolved_max_inst = max_installations or (plan.max_installations if plan else 1)
    resolved_lease = offline_lease_days or (
        plan.default_offline_lease_days if plan else product.default_offline_lease_days
    )
    resolved_deployment = deployment_type or (plan.deployment_type if plan else "on_premise")

    snapshot = build_entitlements_snapshot(
        product=product,
        edition=edition,
        plan=plan,
        limits_override=limits_override,
        features_override=features_override,
        duration_type="perpetual" if perpetual else (plan.duration_type if plan else "custom"),
        v1_type_alias="perpetual" if perpetual else None,
        deployment_type=resolved_deployment,
    )

    lic = License.objects.create(
        customer=customer,
        product=product,
        edition=edition,
        plan=plan,
        deployment_type=resolved_deployment,
        key_prefix=prefix,
        key_hint=key_hint,
        key_lookup_hash=lookup_hash,
        key_salt=salt,
        key_digest=salted_digest,
        is_legacy_key=is_legacy,
        entitlements_snapshot=snapshot,
        status=LicenseStatus.ACTIVE,
        issued_at=now,
        valid_from=now,
        expires_at=resolved_expires,
        max_installations=resolved_max_inst,
        offline_lease_days=resolved_lease,
        legacy_id=legacy_id,
        notes=notes,
    )

    record_audit_event(
        action="licensing.license_issued",
        actor=actor,
        resource_type="License",
        resource_id=str(lic.id),
        changes={
            "customer_code": customer.customer_code,
            "product": product.slug,
            "edition": edition.slug,
            "key_hint": key_hint,
            "is_perpetual": perpetual,
            "max_installations": resolved_max_inst,
            "offline_lease_days": resolved_lease,
        },
    )
    return lic, plaintext_key


def _lookup_migrated_v1_license(raw_key: str) -> License | None:
    """Finds a license migrated from V1 by its original SHA-256 digest."""
    return (
        License.objects.select_related("customer", "product", "edition", "plan")
        .filter(
            key_lookup_hash=crypto.compute_legacy_v1_digest(raw_key),
            key_salt=crypto.LEGACY_SHA256_SALT,
            is_legacy_key=True,
            is_archived=False,
        )
        .first()
    )


def lookup_license_by_key(raw_key: str) -> License | None:
    """Indexed lookup + constant-time salted HMAC-SHA256 verification."""
    if not raw_key or len(raw_key.strip()) < 8 or len(raw_key.strip()) > 200:
        return None
    lookup_hash = crypto.compute_key_lookup_hash(raw_key)
    lic = (
        License.objects.select_related("customer", "product", "edition", "plan")
        .filter(key_lookup_hash=lookup_hash, is_archived=False)
        .first()
    )
    if not lic:
        return _lookup_migrated_v1_license(raw_key)
    if not crypto.verify_key_digest(raw_key, lic.key_salt, lic.key_digest):
        return None
    return lic


@transaction.atomic
def rotate_license_key(lic: License, *, actor=None) -> str:
    """Generates a new activation key, invalidating the old one; returns plaintext ONCE."""
    locked = License.objects.select_for_update().select_related("product").get(pk=lic.pk)
    new_key = crypto.generate_activation_key(locked.product.key_prefix)
    hint, lookup_hash, salt, salted_digest = crypto.generate_key_hashes(new_key)
    old_hint = locked.key_hint

    locked.key_prefix = locked.product.key_prefix
    locked.key_hint = hint
    locked.key_lookup_hash = lookup_hash
    locked.key_salt = salt
    locked.key_digest = salted_digest
    locked.is_legacy_key = False
    locked.save(
        update_fields=[
            "key_prefix",
            "key_hint",
            "key_lookup_hash",
            "key_salt",
            "key_digest",
            "is_legacy_key",
            "updated_at",
        ]
    )
    record_audit_event(
        action="licensing.key_rotated",
        actor=actor,
        resource_type="License",
        resource_id=str(locked.id),
        changes={"old_hint": old_hint, "new_hint": hint},
    )
    return new_key


@transaction.atomic
def set_license_status(lic: License, new_status: str, *, actor=None, reason: str = "") -> License:
    locked = License.objects.select_for_update().get(pk=lic.pk)
    old_status = locked.status
    locked.status = new_status
    locked.save(update_fields=["status", "updated_at"])
    record_audit_event(
        action=f"licensing.status_{new_status}",
        actor=actor,
        resource_type="License",
        resource_id=str(locked.id),
        changes={"old_status": old_status, "new_status": new_status},
        metadata={"reason": reason[:200]} if reason else {},
    )
    return locked


@transaction.atomic
def extend_license(lic: License, *, add_days: int, actor=None) -> License:
    if add_days < 1:
        raise ValueError("add_days must be >= 1.")
    locked = License.objects.select_for_update().get(pk=lic.pk)
    if locked.is_perpetual:
        return locked
    now = timezone.now()
    base = locked.expires_at if (locked.expires_at and locked.expires_at > now) else now
    old_expires = locked.expires_at.isoformat() if locked.expires_at else None
    locked.expires_at = base + timedelta(days=add_days)
    if locked.status == LicenseStatus.EXPIRED:
        locked.status = LicenseStatus.ACTIVE
    locked.save(update_fields=["expires_at", "status", "updated_at"])
    record_audit_event(
        action="licensing.license_extended",
        actor=actor,
        resource_type="License",
        resource_id=str(locked.id),
        changes={"old_expires": old_expires, "new_expires": locked.expires_at.isoformat()},
    )
    return locked


@transaction.atomic
def activate_signing_key(signing_key: SigningKey, *, actor=None) -> SigningKey:
    """Atomically sets `signing_key` as the single active Ed25519 signing key."""
    now = timezone.now()
    SigningKey.objects.filter(is_active=True).exclude(pk=signing_key.pk).update(
        is_active=False, retired_at=now
    )
    signing_key.is_active = True
    signing_key.retired_at = None
    signing_key.save(update_fields=["is_active", "retired_at", "updated_at"])
    record_audit_event(
        action="licensing.signing_key_activated",
        actor=actor,
        resource_type="SigningKey",
        resource_id=str(signing_key.id),
        changes={"kid": signing_key.kid},
    )
    return signing_key


def get_active_signing_key() -> SigningKey:
    sk = SigningKey.objects.filter(is_active=True).first()
    if not sk:
        raise ValueError("No active Ed25519 SigningKey is configured.")
    return sk


def export_trusted_public_keys() -> dict:
    """Exports public keys ONLY (safe for TradeFlow `trusted_keys.json` and VanFlow `keys.py`)."""
    keys = list(SigningKey.objects.order_by("-is_active", "-created_at"))
    return {
        "keys": [k.public_key_hex for k in keys],
        "vanflow_keys": {k.kid: crypto.public_key_base64_from_hex(k.public_key_hex) for k in keys},
        "active_kid": next((k.kid for k in keys if k.is_active), None),
    }
