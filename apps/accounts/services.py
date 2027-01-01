"""Account services: immutable audit recording, MFA lifecycle, and user archiving."""

from __future__ import annotations

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.core.middleware import get_client_ip, get_correlation_id, get_user_agent

from . import totp
from .models import AuditLog, MFADevice, User

MFA_MAX_FAILURES = 10
MFA_LOCKOUT_SECONDS = 15 * 60


def record_audit_event(
    *,
    action: str,
    actor: User | None = None,
    resource_type: str = "",
    resource_id: str = "",
    changes: dict | None = None,
    metadata: dict | None = None,
    ip_address: str = "",
    user_agent: str = "",
    correlation_id: str = "",
) -> AuditLog:
    """Appends an immutable, scrubbed, hash-chained entry to AuditLog."""
    with transaction.atomic():
        entry = AuditLog(
            correlation_id=correlation_id or get_correlation_id(),
            actor=actor if (actor and actor.pk) else None,
            actor_email=getattr(actor, "email", "") if actor else "",
            actor_role=getattr(actor, "role", "") if actor else "",
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id else "",
            ip_address=ip_address or get_client_ip(),
            user_agent=user_agent or get_user_agent(),
            changes=changes or {},
            metadata=metadata or {},
        )
        entry.save()
    return entry


def verify_audit_chain(limit: int | None = None) -> tuple[bool, str | None]:
    """Verifies SHA-256 hash chaining across persisted AuditLog rows."""
    qs = AuditLog.objects.order_by("created_at", "id")
    if limit is not None:
        qs = qs[:limit]
    expected_prev = "0" * 64
    for row in qs.iterator():
        if row.prev_hash != expected_prev:
            return False, str(row.id)
        if row.record_hash != row._compute_hash():
            return False, str(row.id)
        expected_prev = row.record_hash
    return True, None


@transaction.atomic
def initiate_mfa_setup(user: User, label: str = "Authenticator App") -> dict:
    """Creates or rotates an unconfirmed TOTP device; returns secret ONCE for enrollment."""
    secret = totp.generate_totp_secret()
    encrypted = totp.encrypt_secret(secret)
    device, _created = MFADevice.objects.update_or_create(
        user=user,
        defaults={
            "label": label[:64] or "Authenticator App",
            "secret_encrypted": encrypted,
            "is_confirmed": False,
            "confirmed_at": None,
            "last_verified_step": None,
            "recovery_code_hashes": [],
        },
    )
    user.mfa_enabled = False
    user.save(update_fields=["mfa_enabled", "updated_at"])
    uri = totp.provisioning_uri(secret, user.email)
    record_audit_event(
        action="accounts.mfa_setup_initiated",
        actor=user,
        resource_type="MFADevice",
        resource_id=str(device.id),
    )
    return {
        "device_id": str(device.id),
        "secret": secret,
        "provisioning_uri": uri,
        "qr_svg": totp.render_qr_svg(uri),
    }


@transaction.atomic
def pending_mfa_setup(user: User) -> dict:
    """Returns the unfinished enrollment, so reloading the page keeps a QR code already scanned."""
    device = MFADevice.objects.filter(user=user, is_confirmed=False).first()
    if not device:
        return initiate_mfa_setup(user)
    secret = totp.decrypt_secret(device.secret_encrypted)
    uri = totp.provisioning_uri(secret, user.email)
    return {
        "device_id": str(device.id),
        "secret": secret,
        "provisioning_uri": uri,
        "qr_svg": totp.render_qr_svg(uri),
    }


@transaction.atomic
def confirm_mfa_setup(user: User, code: str) -> list[str] | None:
    """Confirms enrollment using a valid TOTP code and returns single-use recovery codes ONCE."""
    device = MFADevice.objects.select_for_update().filter(user=user, is_confirmed=False).first()
    if not device:
        return None
    secret = totp.decrypt_secret(device.secret_encrypted)
    matched_step = totp.verify_totp_code(secret, code, last_verified_step=device.last_verified_step)
    if matched_step is None:
        return None

    recovery_codes = totp.generate_recovery_codes()
    device.is_confirmed = True
    device.confirmed_at = timezone.now()
    device.last_verified_step = matched_step
    device.recovery_code_hashes = [totp.hash_recovery_code(c) for c in recovery_codes]
    device.save(
        update_fields=[
            "is_confirmed",
            "confirmed_at",
            "last_verified_step",
            "recovery_code_hashes",
            "updated_at",
        ]
    )
    user.mfa_enabled = True
    user.save(update_fields=["mfa_enabled", "updated_at"])
    record_audit_event(
        action="accounts.mfa_enabled",
        actor=user,
        resource_type="MFADevice",
        resource_id=str(device.id),
    )
    return recovery_codes


@transaction.atomic
def verify_mfa_challenge(user: User, code: str) -> bool:
    """Verifies either a live TOTP code (replay-protected) or a single-use recovery code."""
    device = MFADevice.objects.select_for_update().filter(user=user, is_confirmed=True).first()
    if not device:
        return False
    failures_key = f"mfa-failures:{user.pk}"
    if cache.get(failures_key, 0) >= MFA_MAX_FAILURES:
        return False

    secret = totp.decrypt_secret(device.secret_encrypted)
    matched_step = totp.verify_totp_code(secret, code, last_verified_step=device.last_verified_step)
    if matched_step is not None:
        device.last_verified_step = matched_step
        device.save(update_fields=["last_verified_step", "updated_at"])
        record_audit_event(
            action="accounts.mfa_verified",
            actor=user,
            resource_type="MFADevice",
            resource_id=str(device.id),
            metadata={"method": "totp"},
        )
        return True

    # Fallback: single-use backup recovery code
    remaining = []
    matched = False
    for stored_hash in device.recovery_code_hashes:
        if not matched and totp.verify_recovery_code(code, stored_hash):
            matched = True
            continue
        remaining.append(stored_hash)

    if matched:
        device.recovery_code_hashes = remaining
        device.save(update_fields=["recovery_code_hashes", "updated_at"])
        record_audit_event(
            action="accounts.mfa_verified",
            actor=user,
            resource_type="MFADevice",
            resource_id=str(device.id),
            metadata={"method": "recovery_code", "remaining_codes": len(remaining)},
        )
        return True

    cache.add(failures_key, 0, MFA_LOCKOUT_SECONDS)
    cache.incr(failures_key)
    record_audit_event(
        action="accounts.mfa_failed",
        actor=user,
        resource_type="MFADevice",
        resource_id=str(device.id),
    )
    return False


@transaction.atomic
def disable_mfa(user: User, actor: User | None = None) -> None:
    device = MFADevice.objects.filter(user=user).first()
    if device:
        device_id = str(device.id)
        device.delete()
    else:
        device_id = ""
    user.mfa_enabled = False
    user.save(update_fields=["mfa_enabled", "updated_at"])
    record_audit_event(
        action="accounts.mfa_disabled",
        actor=actor or user,
        resource_type="MFADevice",
        resource_id=device_id,
    )
