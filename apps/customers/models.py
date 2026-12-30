"""Customer & Reseller models — auto-generated IDs, EN/AR names, soft-archive only."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from apps.core.models import SoftArchiveModel, SoftArchiveQuerySet


class HardDeleteDisabledError(PermissionDenied):
    """Raised when attempting to hard-delete a Customer or Reseller record."""


class CodeSequence(models.Model):
    """Atomic sequence counter table for human-readable Customer and Reseller IDs."""

    name = models.CharField(max_length=32, primary_key=True)
    last_value = models.PositiveBigIntegerField(default=0)

    class Meta:
        verbose_name = _("code sequence")
        verbose_name_plural = _("code sequences")

    @classmethod
    def next_code(cls, name: str, prefix: str, width: int = 6) -> str:
        with transaction.atomic():
            seq, _created = cls.objects.select_for_update().get_or_create(
                name=name, defaults={"last_value": 0}
            )
            seq.last_value += 1
            seq.save(update_fields=["last_value"])
            return f"{prefix}{seq.last_value:0{width}d}"


class _NoDeleteQuerySet(SoftArchiveQuerySet):
    def delete(self):
        raise HardDeleteDisabledError(
            "Customers and resellers cannot be hard-deleted. Use soft-archive instead."
        )


class Reseller(SoftArchiveModel):
    """Authorized Sparkwings reseller / channel partner."""

    code = models.CharField(max_length=24, unique=True, editable=False, db_index=True)
    company_name_en = models.CharField(max_length=200)
    company_name_ar = models.CharField(max_length=200, blank=True)
    contact_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(unique=True, db_index=True)
    phone = models.CharField(max_length=32, blank=True)
    whatsapp = models.CharField(max_length=32, blank=True)
    country = models.CharField(max_length=2, default="SA", help_text=_("ISO 3166-1 alpha-2 code."))
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    legacy_id = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)

    objects = _NoDeleteQuerySet.as_manager()

    class Meta:
        ordering = ["company_name_en"]
        verbose_name = _("reseller")
        verbose_name_plural = _("resellers")

    def __str__(self) -> str:
        return f"{self.code} — {self.company_name_en}"

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        if not self.code:
            self.code = CodeSequence.next_code("reseller", "SWR-", width=5)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise HardDeleteDisabledError("Resellers cannot be hard-deleted. Use archive() instead.")


class Customer(SoftArchiveModel):
    """Sparkwings customer organization (soft-archive only, never hard-deleted)."""

    customer_code = models.CharField(max_length=24, unique=True, editable=False, db_index=True)
    company_name_en = models.CharField(max_length=200)
    company_name_ar = models.CharField(max_length=200, blank=True)
    contact_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(unique=True, db_index=True)
    phone = models.CharField(max_length=32, blank=True)
    whatsapp = models.CharField(max_length=32, blank=True)
    vat_number = models.CharField(max_length=40, blank=True, db_index=True)
    cr_number = models.CharField(max_length=40, blank=True, db_index=True)
    address_en = models.TextField(blank=True)
    address_ar = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=2, default="SA", help_text=_("ISO 3166-1 alpha-2 code."))
    reseller = models.ForeignKey(
        Reseller,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="customers",
    )
    notes = models.TextField(blank=True)
    legacy_id = models.CharField(max_length=64, unique=True, null=True, blank=True, db_index=True)

    objects = _NoDeleteQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("customer")
        verbose_name_plural = _("customers")
        indexes = [
            models.Index(fields=["is_archived", "country"]),
            models.Index(fields=["reseller", "is_archived"]),
        ]

    def __str__(self) -> str:
        return f"{self.customer_code} — {self.company_name_en}"

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        if not self.customer_code:
            self.customer_code = CodeSequence.next_code("customer", "SWC-", width=6)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise HardDeleteDisabledError("Customers cannot be hard-deleted. Use archive() instead.")
