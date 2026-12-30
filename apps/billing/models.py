"""Billing models: manual/bank/cash/online-ready payments and license renewals."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel
from apps.core.scrubber import scrub_data
from apps.customers.models import CodeSequence, Customer
from apps.licensing.models import Currency, License, Plan


class PaymentMethod(models.TextChoices):
    BANK_TRANSFER = "bank_transfer", _("Bank Transfer")
    CASH = "cash", _("Cash")
    MANUAL = "manual", _("Manual Entry")
    CARD_ONLINE = "card_online", _("Online Card")
    MADA = "mada", _("Mada")
    UPI = "upi", _("UPI")
    OTHER = "other", _("Other")


class PaymentStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    PAID = "paid", _("Paid")
    FAILED = "failed", _("Failed")
    REFUNDED = "refunded", _("Refunded")
    CANCELLED = "cancelled", _("Cancelled")


class Payment(TimeStampedModel):
    """Payment record supporting offline/manual flows and future online gateway callbacks."""

    receipt_number = models.CharField(max_length=24, unique=True, editable=False, db_index=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="payments")
    license = models.ForeignKey(
        License, null=True, blank=True, on_delete=models.PROTECT, related_name="payments"
    )
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT, related_name="payments")

    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.SAR)
    method = models.CharField(
        max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.BANK_TRANSFER
    )
    status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, db_index=True
    )

    reference_number = models.CharField(max_length=120, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True, db_index=True)
    gateway_name = models.CharField(max_length=60, blank=True)
    gateway_payload = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="recorded_payments",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["currency", "status"]),
            models.Index(fields=["customer", "status"]),
        ]
        verbose_name = _("payment")
        verbose_name_plural = _("payments")

    def __str__(self) -> str:
        return f"{self.receipt_number} | {self.currency} {self.amount} ({self.status})"

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            self.receipt_number = CodeSequence.next_code("payment", "SWP-", width=6)
        self.gateway_payload = scrub_data(self.gateway_payload or {})
        super().save(*args, **kwargs)


class RenewalStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    APPROVED = "approved", _("Approved")
    COMPLETED = "completed", _("Completed")
    CANCELLED = "cancelled", _("Cancelled")


class Renewal(TimeStampedModel):
    """License renewal workflow preserving existing activation keys and device bindings."""

    license = models.ForeignKey(License, on_delete=models.PROTECT, related_name="renewals")
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT, related_name="renewals")
    payment = models.ForeignKey(
        Payment, null=True, blank=True, on_delete=models.SET_NULL, related_name="renewals"
    )

    duration_days = models.PositiveIntegerField(default=365)
    previous_expires_at = models.DateTimeField(null=True, blank=True)
    new_expires_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=RenewalStatus.choices, default=RenewalStatus.PENDING, db_index=True
    )
    notes = models.TextField(blank=True)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="requested_renewals",
    )
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="completed_renewals",
    )
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("renewal")
        verbose_name_plural = _("renewals")

    def __str__(self) -> str:
        return f"Renewal({self.license.masked_key}, +{self.duration_days}d, {self.status})"
