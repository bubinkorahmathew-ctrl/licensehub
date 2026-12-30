"""Plans, Ed25519 SigningKey registry, and immutable-entitlement Licenses."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import SoftArchiveModel, SoftArchiveQuerySet, TimeStampedModel
from apps.customers.models import Customer
from apps.products.models import DeploymentType, Edition, Product


class Currency(models.TextChoices):
    SAR = "SAR", "SAR"
    INR = "INR", "INR"
    USD = "USD", "USD"
    AED = "AED", "AED"


class DurationType(models.TextChoices):
    TRIAL = "trial", _("Trial")
    MONTHLY = "monthly", _("Monthly")
    QUARTERLY = "quarterly", _("Quarterly")
    ANNUAL = "annual", _("Annual")
    MULTI_YEAR = "multi_year", _("Multi-Year")
    PERPETUAL = "perpetual", _("Perpetual")
    CUSTOM = "custom", _("Custom")


DURATION_DEFAULT_DAYS = {
    DurationType.TRIAL: 14,
    DurationType.MONTHLY: 30,
    DurationType.QUARTERLY: 90,
    DurationType.ANNUAL: 365,
    DurationType.MULTI_YEAR: 730,
    DurationType.PERPETUAL: None,
}

# TradeFlow V1 claims.py accepts ONLY "", "trial", "monthly", "annual", "perpetual"
DURATION_TO_V1_TYPE = {
    DurationType.TRIAL: "trial",
    DurationType.MONTHLY: "monthly",
    DurationType.QUARTERLY: "monthly",
    DurationType.ANNUAL: "annual",
    DurationType.MULTI_YEAR: "annual",
    DurationType.PERPETUAL: "perpetual",
    DurationType.CUSTOM: "",
}


class LicenseStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    EXPIRED = "expired", _("Expired")
    SUSPENDED = "suspended", _("Suspended")
    REVOKED = "revoked", _("Revoked")
    RELEASED = "released", _("Released")


class ImmutableSnapshotError(ValidationError):
    """Raised on any attempt to mutate a license's immutable entitlements snapshot."""


class LicenseHardDeleteError(PermissionDenied):
    """Raised on any attempt to hard-delete a License record."""


class _NoDeleteLicenseQuerySet(SoftArchiveQuerySet):
    def delete(self):
        raise LicenseHardDeleteError("Licenses cannot be hard-deleted. Use archive or revoke instead.")


class SigningKey(TimeStampedModel):
    """Ed25519 signing key metadata (private key lives ONLY outside DB/repo/image)."""

    kid = models.CharField(max_length=64, unique=True, db_index=True)
    algorithm = models.CharField(max_length=16, default="Ed25519", editable=False)
    public_key_hex = models.CharField(max_length=64, unique=True)
    private_key_ref = models.CharField(
        max_length=255,
        help_text=_("Filesystem path (e.g. /run/secrets/ed25519_private.pem) or env:VAR_NAME."),
    )
    is_active = models.BooleanField(default=False, db_index=True)
    retired_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-is_active", "-created_at"]
        verbose_name = _("signing key")
        verbose_name_plural = _("signing keys")

    def __str__(self) -> str:
        state = "ACTIVE" if self.is_active else "inactive"
        return f"{self.kid} ({state})"

    def clean(self):
        super().clean()
        if self.kid.lower().startswith("dev-mock-"):
            raise ValidationError({"kid": "Key ID prefix 'dev-mock-' is reserved and forbidden."})
        try:
            raw = bytes.fromhex(self.public_key_hex)
        except ValueError as exc:
            raise ValidationError({"public_key_hex": "Must be 64 lowercase hex characters."}) from exc
        if len(raw) != 32:
            raise ValidationError({"public_key_hex": "Ed25519 public key must be exactly 32 bytes."})
        self.public_key_hex = raw.hex()

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Plan(SoftArchiveModel):
    """Commercial licensing plan (changes never alter previously issued license snapshots)."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="plans")
    edition = models.ForeignKey(Edition, on_delete=models.PROTECT, related_name="plans")
    code = models.SlugField(max_length=60, unique=True)
    name_en = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120, blank=True)

    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.SAR)
    price = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    duration_type = models.CharField(
        max_length=20, choices=DurationType.choices, default=DurationType.ANNUAL
    )
    duration_days = models.PositiveIntegerField(
        null=True, blank=True, help_text=_("Null for perpetual plans.")
    )
    v1_type_alias = models.CharField(
        max_length=20,
        blank=True,
        choices=[
            ("", "(Omitted / Empty)"),
            ("trial", "trial"),
            ("monthly", "monthly"),
            ("annual", "annual"),
            ("perpetual", "perpetual"),
        ],
    )
    deployment_type = models.CharField(
        max_length=20, choices=DeploymentType.choices, default=DeploymentType.ON_PREMISE
    )

    max_installations = models.PositiveIntegerField(default=1)
    default_offline_lease_days = models.PositiveSmallIntegerField(default=7)
    default_limits = models.JSONField(
        default=dict,
        blank=True,
        help_text=_("Default limits dict, e.g. {'users': 5, 'pos': 2, 'branches': 1, 'warehouses': 2}."),
    )
    default_features = models.JSONField(
        default=list,
        blank=True,
        help_text=_("List of feature codes granted by this plan."),
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["product__slug", "edition__sort_order", "currency", "price"]
        verbose_name = _("plan")
        verbose_name_plural = _("plans")

    def __str__(self) -> str:
        return f"{self.name_en} ({self.currency} {self.price})"

    def clean(self):
        super().clean()
        if self.duration_type == DurationType.PERPETUAL:
            self.duration_days = None
            self.v1_type_alias = "perpetual"
        else:
            if self.duration_days is None:
                self.duration_days = DURATION_DEFAULT_DAYS.get(self.duration_type)
            if not self.v1_type_alias:
                self.v1_type_alias = DURATION_TO_V1_TYPE.get(self.duration_type, "")
            if self.duration_days is None or self.duration_days < 1:
                raise ValidationError({"duration_days": "Non-perpetual plans require duration_days >= 1."})
        if self.max_installations < 1:
            raise ValidationError({"max_installations": "Must be at least 1."})
        if self.default_offline_lease_days < 1 or self.default_offline_lease_days > 365:
            raise ValidationError({"default_offline_lease_days": "Must be between 1 and 365 days."})

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class License(SoftArchiveModel):
    """Issued software license with hashed key at rest and immutable entitlements snapshot."""

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="licenses")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="licenses")
    edition = models.ForeignKey(Edition, on_delete=models.PROTECT, related_name="licenses")
    plan = models.ForeignKey(
        Plan, on_delete=models.PROTECT, null=True, blank=True, related_name="licenses"
    )
    deployment_type = models.CharField(
        max_length=20, choices=DeploymentType.choices, default=DeploymentType.ON_PREMISE
    )

    # Activation key security (NEVER store plaintext activation keys!)
    key_prefix = models.CharField(max_length=12, db_index=True)
    key_hint = models.CharField(max_length=8)
    key_lookup_hash = models.CharField(max_length=64, unique=True, db_index=True)
    key_salt = models.CharField(max_length=32)
    key_digest = models.CharField(max_length=64)
    is_legacy_key = models.BooleanField(default=False)

    # Immutable snapshot captured at issuance — shielded against retroactive plan edits
    entitlements_snapshot = models.JSONField()

    status = models.CharField(
        max_length=20, choices=LicenseStatus.choices, default=LicenseStatus.ACTIVE, db_index=True
    )
    issued_at = models.DateTimeField(default=timezone.now)
    valid_from = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    max_installations = models.PositiveIntegerField(default=1)
    offline_lease_days = models.PositiveSmallIntegerField(default=7)

    legacy_id = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)
    notes = models.TextField(blank=True)

    objects = _NoDeleteLicenseQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("license")
        verbose_name_plural = _("licenses")
        indexes = [
            models.Index(fields=["customer", "status"]),
            models.Index(fields=["product", "status"]),
            models.Index(fields=["expires_at", "status"]),
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_snapshot = self.entitlements_snapshot

    def __str__(self) -> str:
        return f"{self.product.slug} | {self.key_prefix}***{self.key_hint} ({self.status})"

    @property
    def is_perpetual(self) -> bool:
        return self.expires_at is None

    @property
    def masked_key(self) -> str:
        return f"{self.key_prefix}••••-{self.key_hint}"

    def effective_status(self, now=None) -> str:
        current = now or timezone.now()
        if self.status != LicenseStatus.ACTIVE:
            return self.status
        if self.expires_at is not None and current >= self.expires_at:
            return LicenseStatus.EXPIRED
        return LicenseStatus.ACTIVE

    def v1_status(self, now=None) -> str:
        st = self.effective_status(now)
        if st == LicenseStatus.REVOKED:
            return "suspended"
        return st

    def save(self, *args, **kwargs):
        if not self._state.adding and self.entitlements_snapshot != self._original_snapshot:
            raise ImmutableSnapshotError("License entitlements_snapshot is immutable once issued.")
        super().save(*args, **kwargs)
        self._original_snapshot = self.entitlements_snapshot

    def delete(self, *args, **kwargs):
        raise LicenseHardDeleteError("Licenses cannot be hard-deleted. Use archive or revoke instead.")
