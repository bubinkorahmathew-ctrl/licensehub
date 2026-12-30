"""Device registry and device transfer / reinstallation recovery models."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.activations.models import Activation
from apps.core.models import TimeStampedModel
from apps.customers.models import Customer
from apps.licensing.models import License
from apps.products.models import Product


class DeviceStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    RELEASED = "released", _("Released")
    TRANSFERRED = "transferred", _("Transferred")
    DEACTIVATED = "deactivated", _("Deactivated")
    REVOKED = "revoked", _("Revoked")


class Device(TimeStampedModel):
    """Registered client device/installation bound to a License."""

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="devices")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="devices")
    license = models.ForeignKey(License, on_delete=models.PROTECT, related_name="devices")
    activation = models.OneToOneField(
        Activation, null=True, blank=True, on_delete=models.SET_NULL, related_name="device_record"
    )

    device_fingerprint = models.CharField(max_length=128, db_index=True)
    installation_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    label = models.CharField(max_length=120, blank=True)
    os_info = models.CharField(max_length=160, blank=True)
    app_version = models.CharField(max_length=64, blank=True)
    last_ip = models.CharField(max_length=64, blank=True)

    status = models.CharField(
        max_length=20, choices=DeviceStatus.choices, default=DeviceStatus.ACTIVE, db_index=True
    )
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_seen_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["license", "device_fingerprint", "installation_id"],
                name="uniq_device_license_fp_inst",
            )
        ]
        indexes = [
            models.Index(fields=["customer", "status"]),
            models.Index(fields=["license", "status"]),
        ]
        verbose_name = _("device")
        verbose_name_plural = _("devices")

    def __str__(self) -> str:
        return f"{self.product.slug} | {self.device_fingerprint[:12]} ({self.status})"


class TransferType(models.TextChoices):
    STANDARD = "standard", _("Standard Transfer")
    REINSTALL_RECOVERY = "reinstall_recovery", _("Reinstallation Recovery")
    OFFLINE_REQUEST = "offline_request", _("Offline Transfer File")


class TransferStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    APPROVED = "approved", _("Approved")
    REJECTED = "rejected", _("Rejected")
    COMPLETED = "completed", _("Completed")


class DeviceTransfer(TimeStampedModel):
    """Tracks device releases, transfers (including TradeFlow JSON), and reinstall recoveries."""

    license = models.ForeignKey(License, on_delete=models.PROTECT, related_name="transfers")
    old_device = models.ForeignKey(
        Device, null=True, blank=True, on_delete=models.SET_NULL, related_name="transfers_out"
    )
    old_fingerprint = models.CharField(max_length=128, blank=True)
    old_installation_id = models.CharField(max_length=128, blank=True)
    new_fingerprint = models.CharField(max_length=128, blank=True)
    new_installation_id = models.CharField(max_length=128, blank=True)

    transfer_type = models.CharField(
        max_length=24, choices=TransferType.choices, default=TransferType.STANDARD
    )
    status = models.CharField(
        max_length=20, choices=TransferStatus.choices, default=TransferStatus.PENDING, db_index=True
    )
    reason = models.TextField(blank=True)
    rejection_reason = models.CharField(max_length=255, blank=True)
    raw_transfer_payload = models.JSONField(default=dict, blank=True)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="requested_transfers",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_transfers",
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("device transfer")
        verbose_name_plural = _("device transfers")

    def __str__(self) -> str:
        return f"Transfer({self.license.masked_key}, {self.transfer_type}, {self.status})"
