"""Customer self-service support tickets."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel
from apps.core.scrubber import scrub_text
from apps.customers.models import CodeSequence, Customer
from apps.licensing.models import License


class TicketCategory(models.TextChoices):
    ACTIVATION = "activation", _("Activation")
    TRANSFER = "transfer", _("Device Transfer")
    RENEWAL = "renewal", _("Renewal")
    OFFLINE = "offline", _("Offline License")
    BILLING = "billing", _("Billing")
    TECHNICAL = "technical", _("Technical Support")


class TicketStatus(models.TextChoices):
    OPEN = "open", _("Open")
    IN_PROGRESS = "in_progress", _("In Progress")
    RESOLVED = "resolved", _("Resolved")
    CLOSED = "closed", _("Closed")


class SupportTicket(TimeStampedModel):
    ticket_number = models.CharField(max_length=24, unique=True, editable=False, db_index=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="support_tickets")
    license = models.ForeignKey(
        License, null=True, blank=True, on_delete=models.SET_NULL, related_name="support_tickets"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_tickets",
    )
    category = models.CharField(
        max_length=20, choices=TicketCategory.choices, default=TicketCategory.ACTIVATION
    )
    subject = models.CharField(max_length=160)
    message = models.TextField()
    status = models.CharField(
        max_length=20, choices=TicketStatus.choices, default=TicketStatus.OPEN, db_index=True
    )
    resolution_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("support ticket")
        verbose_name_plural = _("support tickets")

    def __str__(self) -> str:
        return f"{self.ticket_number} — {self.subject}"

    def save(self, *args, **kwargs):
        if not self.ticket_number:
            self.ticket_number = CodeSequence.next_code("ticket", "SWT-", width=6)
        self.subject = scrub_text(self.subject)[:160]
        self.message = scrub_text(self.message)
        super().save(*args, **kwargs)
