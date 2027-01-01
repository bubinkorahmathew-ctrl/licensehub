"""Device lifecycle services: release, deactivate, transfer, TradeFlow JSON import, recovery."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.accounts.services import record_audit_event
from apps.activations.models import Activation, ActivationStatus
from apps.core.scrubber import scrub_data
from apps.licensing.models import License

from .models import Device, DeviceStatus, DeviceTransfer, TransferStatus, TransferType


@transaction.atomic
def release_device(
    device: Device,
    *,
    actor=None,
    reason: str = "",
    mark_status: str = DeviceStatus.RELEASED,
) -> Device:
    """Atomically releases a device and its backing Activation, freeing the license seat."""
    locked = (
        # PostgreSQL cannot lock the nullable `activation` join.
        Device.objects.select_for_update(of=("self", "license"))
        .select_related("license", "activation")
        .get(pk=device.pk)
    )
    now = timezone.now()
    locked.status = mark_status
    locked.released_at = now
    locked.save(update_fields=["status", "released_at", "updated_at"])

    act_status = (
        ActivationStatus.DEACTIVATED
        if mark_status == DeviceStatus.DEACTIVATED
        else ActivationStatus.RELEASED
    )
    Activation.objects.filter(
        license=locked.license,
        device_fingerprint=locked.device_fingerprint,
        installation_id=locked.installation_id,
    ).update(status=act_status, released_at=now)

    record_audit_event(
        action=f"devices.{mark_status}",
        actor=actor,
        resource_type="Device",
        resource_id=str(locked.id),
        changes={"license_id": str(locked.license_id), "status": mark_status},
        metadata={"reason": reason[:200]} if reason else {},
    )
    return locked


def deactivate_device(device: Device, *, actor=None, reason: str = "") -> Device:
    return release_device(device, actor=actor, reason=reason, mark_status=DeviceStatus.DEACTIVATED)


@transaction.atomic
def create_transfer_request(
    *,
    lic: License,
    old_device: Device | None = None,
    old_fingerprint: str = "",
    old_installation_id: str = "",
    new_fingerprint: str = "",
    new_installation_id: str = "",
    transfer_type: str = TransferType.STANDARD,
    reason: str = "",
    raw_payload: dict | None = None,
    actor=None,
) -> DeviceTransfer:
    resolved_old_fp = old_fingerprint or (old_device.device_fingerprint if old_device else "")
    resolved_old_inst = old_installation_id or (old_device.installation_id if old_device else "")

    if not old_device and resolved_old_fp:
        old_device = Device.objects.filter(
            license=lic, device_fingerprint=resolved_old_fp, installation_id=resolved_old_inst
        ).first()

    transfer = DeviceTransfer.objects.create(
        license=lic,
        old_device=old_device,
        old_fingerprint=resolved_old_fp,
        old_installation_id=resolved_old_inst,
        new_fingerprint=new_fingerprint,
        new_installation_id=new_installation_id,
        transfer_type=transfer_type,
        status=TransferStatus.PENDING,
        reason=reason,
        raw_transfer_payload=scrub_data(raw_payload or {}),
        requested_by=actor if (actor and actor.is_authenticated) else None,
    )
    record_audit_event(
        action="devices.transfer_requested",
        actor=actor,
        resource_type="DeviceTransfer",
        resource_id=str(transfer.id),
        changes={"license_id": str(lic.id), "transfer_type": transfer_type},
    )
    return transfer


@transaction.atomic
def approve_transfer(transfer: DeviceTransfer, *, actor=None) -> DeviceTransfer:
    """Approves a pending transfer and releases the old device seat atomically."""
    locked = (
        # PostgreSQL cannot lock the nullable `old_device` join.
        DeviceTransfer.objects.select_for_update(of=("self", "license"))
        .select_related("license", "old_device")
        .get(pk=transfer.pk)
    )
    if locked.status != TransferStatus.PENDING:
        return locked

    old_dev = locked.old_device
    if not old_dev and locked.old_fingerprint:
        old_dev = Device.objects.filter(
            license=locked.license,
            device_fingerprint=locked.old_fingerprint,
            installation_id=locked.old_installation_id,
        ).first()

    if old_dev:
        release_device(
            old_dev,
            actor=actor,
            reason=f"Transfer {locked.id}: {locked.reason}".strip(),
            mark_status=DeviceStatus.TRANSFERRED,
        )
    elif locked.old_fingerprint:
        Activation.objects.filter(
            license=locked.license,
            device_fingerprint=locked.old_fingerprint,
        ).update(status=ActivationStatus.RELEASED, released_at=timezone.now())

    locked.status = TransferStatus.COMPLETED
    locked.approved_by = actor if (actor and actor.is_authenticated) else None
    locked.completed_at = timezone.now()
    locked.save(update_fields=["status", "approved_by", "completed_at", "updated_at"])

    record_audit_event(
        action="devices.transfer_approved",
        actor=actor,
        resource_type="DeviceTransfer",
        resource_id=str(locked.id),
        changes={"license_id": str(locked.license_id), "status": locked.status},
    )
    return locked


@transaction.atomic
def reject_transfer(transfer: DeviceTransfer, *, actor=None, reason: str = "") -> DeviceTransfer:
    locked = DeviceTransfer.objects.select_for_update().get(pk=transfer.pk)
    if locked.status != TransferStatus.PENDING:
        return locked
    locked.status = TransferStatus.REJECTED
    locked.approved_by = actor if (actor and actor.is_authenticated) else None
    locked.rejection_reason = reason[:255]
    locked.save(update_fields=["status", "approved_by", "rejection_reason", "updated_at"])
    record_audit_event(
        action="devices.transfer_rejected",
        actor=actor,
        resource_type="DeviceTransfer",
        resource_id=str(locked.id),
        metadata={"reason": reason[:200]},
    )
    return locked


def import_tradeflow_transfer_file(
    payload: dict,
    *,
    actor=None,
    auto_approve: bool = False,
) -> DeviceTransfer:
    """Imports TradeFlow `make_transfer_file()` JSON payload."""
    if not isinstance(payload, dict) or payload.get("request") != "device-transfer":
        raise ValueError("Invalid transfer file: expected 'request': 'device-transfer'.")
    license_id = str(payload.get("license", "")).strip()
    if not license_id:
        raise ValueError("Transfer file is missing 'license' UUID.")
    lic = License.objects.select_related("product").filter(pk=license_id, is_archived=False).first()
    if not lic:
        raise ValueError("Referenced license was not found.")

    transfer = create_transfer_request(
        lic=lic,
        old_fingerprint=str(payload.get("old_device", "")).strip(),
        new_fingerprint=str(payload.get("new_device", "")).strip(),
        transfer_type=TransferType.OFFLINE_REQUEST,
        reason="Imported from TradeFlow transfer file.",
        raw_payload=payload,
        actor=actor,
    )
    if auto_approve:
        transfer = approve_transfer(transfer, actor=actor)
    return transfer


def perform_reinstall_recovery(
    *,
    lic: License,
    old_device: Device | None = None,
    old_fingerprint: str = "",
    new_fingerprint: str = "",
    new_installation_id: str = "",
    reason: str = "",
    actor=None,
) -> DeviceTransfer:
    """Releases stale installation and records completed reinstallation recovery."""
    transfer = create_transfer_request(
        lic=lic,
        old_device=old_device,
        old_fingerprint=old_fingerprint,
        new_fingerprint=new_fingerprint,
        new_installation_id=new_installation_id,
        transfer_type=TransferType.REINSTALL_RECOVERY,
        reason=reason or "Reinstallation recovery",
        actor=actor,
    )
    return approve_transfer(transfer, actor=actor)
