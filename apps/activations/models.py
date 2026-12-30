"""Activation bindings, consumed nonces (replay protection), and offline request logs."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel
from apps.licensing.models import License
from apps.products.models import Product


class ActivationStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    RELEASED = "released", _("Released")
    DEACTIVATED = "deactivated", _("Deactivated")
    REVOKED = "revoked", _("Revoked")


class ActivationSource(models.TextChoices):
    ONLINE_V1 = "online_v1", _("Online (V1)")
    ONLINE_V2 = "online_v2", _("Online (V2)")
    ONLINE_VANFLOW = "online_vanflow", _("Online (VanFlow)")
    OFFLINE_V1 = "offline_v1", _("Offline (V1 Legacy)")
    OFFLINE_V2 = "offline_v2", _("Offline (V2)")
    OFFLINE_VANFLOW = "offline_vanflow", _("Offline (VanFlow)")


class Activation(TimeStampedModel):
    """Active or historical binding between a License and a client installation/device."""

    license = models.ForeignKey(License, on_delete=models.PROTECT, related_name="activations")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="activations")

    device_fingerprint = models.CharField(max_length=128, db_index=True)
    installation_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    os_info = models.CharField(max_length=160, blank=True)
    app_version = models.CharField(max_length=64, blank=True)
    last_ip = models.CharField(max_length=64, blank=True)

    status = models.CharField(
        max_length=20, choices=ActivationStatus.choices, default=ActivationStatus.ACTIVE, db_index=True
    )
    source = models.CharField(
        max_length=24, choices=ActivationSource.choices, default=ActivationSource.ONLINE_V1
    )

    activated_at = models.DateTimeField(default=timezone.now)
    last_verified_at = models.DateTimeField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_verified_at", "-activated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["license", "device_fingerprint", "installation_id"],
                name="uniq_license_device_installation",
            )
        ]
        indexes = [
            models.Index(fields=["license", "status"]),
            models.Index(fields=["device_fingerprint", "status"]),
        ]
        verbose_name = _("activation")
        verbose_name_plural = _("activations")

    def __str__(self) -> str:
        return f"{self.license.masked_key} -> {self.device_fingerprint[:12]} ({self.status})"


class ConsumedNonce(models.Model):
    """Recorded nonces preventing replay of online and offline activation requests."""

    product_slug = models.CharField(max_length=40, db_index=True)
    nonce = models.CharField(max_length=128)
    source = models.CharField(max_length=16, choices=[("online", "Online"), ("offline", "Offline")])
    license = models.ForeignKey(
        License, null=True, blank=True, on_delete=models.SET_NULL, related_name="consumed_nonces"
    )
    consumed_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product_slug", "nonce"], name="uniq_product_nonce")
        ]
        verbose_name = _("consumed nonce")
        verbose_name_plural = _("consumed nonces")

    def __str__(self) -> str:
        return f"{self.product_slug}:{self.nonce[:12]}"


class OfflineRequestFormat(models.TextChoices):
    V2 = "v2", "V2 JSON"
    V1_LEGACY = "v1_legacy", "V1 Legacy JSON"
    VANFLOW_V1 = "vanflow_v1", "VanFlow v1 JSON"


class OfflineActivationRequest(TimeStampedModel):
    """Audit log of offline activation request uploads (never stores plaintext keys)."""

    license = models.ForeignKey(License, on_delete=models.PROTECT, related_name="offline_requests")
    activation = models.ForeignKey(
        Activation, null=True, blank=True, on_delete=models.SET_NULL, related_name="offline_requests"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="offline_activation_requests",
    )
    request_format = models.CharField(max_length=20, choices=OfflineRequestFormat.choices)
    device_fingerprint = models.CharField(max_length=128)
    installation_id = models.CharField(max_length=128, blank=True, default="")
    nonce = models.CharField(max_length=128)
    request_ts = models.DateTimeField()
    lease_days = models.PositiveIntegerField(default=7)
    signing_key_kid = models.CharField(max_length=64, blank=True)
    exported_filename = models.CharField(max_length=120, blank=True)
    status = models.CharField(
        max_length=16, choices=[("issued", "Issued"), ("rejected", "Rejected")], default="issued"
    )
    rejection_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("offline activation request")
        verbose_name_plural = _("offline activation requests")

    def __str__(self) -> str:
        return f"{self.request_format} | {self.license.masked_key} ({self.status})"
