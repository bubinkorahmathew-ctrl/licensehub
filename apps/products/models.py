"""Dynamic product catalog, editions with V1 aliases, deployment types, and features."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import SoftArchiveModel, TimeStampedModel


class DeploymentType(models.TextChoices):
    WINDOWS_EXE = "windows_exe", _("Windows EXE")
    STANDALONE = "standalone", _("Standalone")
    ON_PREMISE = "on_premise", _("On-premise server")
    CLOUD = "cloud", _("Cloud")
    SAAS = "saas", _("SaaS")
    MOBILE_APP = "mobile_app", _("Mobile application")


ALL_DEPLOYMENT_TYPES = tuple(choice[0] for choice in DeploymentType.choices)


class Edition(TimeStampedModel):
    """Software edition tier with safe V1 compatibility alias mapping."""

    slug = models.SlugField(max_length=40, unique=True)
    name_en = models.CharField(max_length=80)
    name_ar = models.CharField(max_length=80, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    # TradeFlow V1 claims.py accepts ONLY "", "lite", or "pro".
    v1_edition_alias = models.CharField(
        max_length=20,
        blank=True,
        choices=[("", "(Omitted / Empty)"), ("lite", "lite"), ("pro", "pro")],
        help_text=_("Value emitted to legacy V1 clients (must be empty, 'lite', or 'pro')."),
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "slug"]
        verbose_name = _("edition")
        verbose_name_plural = _("editions")

    def __str__(self) -> str:
        return self.name_en


class Product(SoftArchiveModel):
    """Licensed Sparkwings software product."""

    slug = models.SlugField(max_length=40, unique=True, db_index=True)
    name_en = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)

    key_prefix = models.CharField(
        max_length=12,
        unique=True,
        help_text=_("Activation key prefix, e.g. SW-TF-, SW-VF-, SW-GP-, SW-KO-."),
    )
    v1_product_code = models.CharField(max_length=40, unique=True, db_index=True)
    external_aliases = models.JSONField(
        default=list,
        blank=True,
        help_text=_("Alternate product codes accepted from clients (e.g. ['VANFLOW'])."),
    )
    supported_deployment_types = models.JSONField(
        default=list,
        blank=True,
        help_text=_("List of DeploymentType values supported by this product."),
    )
    default_offline_lease_days = models.PositiveSmallIntegerField(default=7)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name_en"]
        verbose_name = _("product")
        verbose_name_plural = _("products")

    def __str__(self) -> str:
        return f"{self.name_en} ({self.slug})"

    def clean(self):
        super().clean()
        if self.key_prefix and not self.key_prefix.endswith("-"):
            raise ValidationError({"key_prefix": "Key prefix must end with a hyphen (e.g. SW-TF-)."})
        if self.default_offline_lease_days < 1 or self.default_offline_lease_days > 365:
            raise ValidationError(
                {"default_offline_lease_days": "Default offline lease must be between 1 and 365 days."}
            )
        invalid_deployments = [
            dt for dt in (self.supported_deployment_types or []) if dt not in ALL_DEPLOYMENT_TYPES
        ]
        if invalid_deployments:
            raise ValidationError(
                {"supported_deployment_types": f"Unsupported deployment types: {invalid_deployments}"}
            )


class Feature(TimeStampedModel):
    """Granular entitlement flag belonging to a Product."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="features")
    code = models.SlugField(max_length=60)
    name_en = models.CharField(max_length=120)
    name_ar = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)
    is_mandatory_compliance = models.BooleanField(
        default=False,
        help_text=_("If true, client apps must preserve this access even after expiry (e.g. ZATCA)."),
    )
    editions = models.ManyToManyField(Edition, blank=True, related_name="features")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["product__slug", "code"]
        constraints = [
            models.UniqueConstraint(fields=["product", "code"], name="uniq_product_feature_code")
        ]
        verbose_name = _("feature")
        verbose_name_plural = _("features")

    def __str__(self) -> str:
        return f"{self.product.slug}:{self.code}"
