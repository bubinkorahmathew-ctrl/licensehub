"""Editable EN/AR notification templates and deduplicated delivery/in-app logs."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel
from apps.core.scrubber import scrub_text
from apps.customers.models import Customer
from apps.licensing.models import License

EXPIRY_THRESHOLDS_DAYS = (30, 15, 7, 3, 1, 0)


class NotificationChannel(models.TextChoices):
    EMAIL = "email", _("Email")
    IN_APP = "in_app", _("In-App")
    WHATSAPP = "whatsapp", _("WhatsApp Business API")


class NotificationStatus(models.TextChoices):
    QUEUED = "queued", _("Queued")
    SENT = "sent", _("Sent")
    FAILED = "failed", _("Failed")
    SKIPPED = "skipped", _("Skipped (Unconfigured)")
    READ = "read", _("Read")


class NotificationTemplate(TimeStampedModel):
    """Editable bilingual template for Email, In-App, and WhatsApp notifications."""

    code = models.CharField(max_length=60, db_index=True)
    channel = models.CharField(max_length=20, choices=NotificationChannel.choices)
    subject_en = models.CharField(max_length=200, blank=True)
    subject_ar = models.CharField(max_length=200, blank=True)
    body_en = models.TextField()
    body_ar = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code", "channel"]
        constraints = [
            models.UniqueConstraint(fields=["code", "channel"], name="uniq_template_code_channel")
        ]
        verbose_name = _("notification template")
        verbose_name_plural = _("notification templates")

    def __str__(self) -> str:
        return f"{self.code} ({self.channel})"


class NotificationLog(TimeStampedModel):
    """Tracks sent/queued/in-app notifications; deduplicates reminders per expiry cycle."""

    template = models.ForeignKey(
        NotificationTemplate, null=True, blank=True, on_delete=models.SET_NULL, related_name="logs"
    )
    customer = models.ForeignKey(
        Customer, null=True, blank=True, on_delete=models.SET_NULL, related_name="notifications"
    )
    recipient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="notifications",
    )
    license = models.ForeignKey(
        License, null=True, blank=True, on_delete=models.SET_NULL, related_name="notifications"
    )

    channel = models.CharField(max_length=20, choices=NotificationChannel.choices)
    threshold_days = models.SmallIntegerField(null=True, blank=True, db_index=True)
    cycle_expiry_date = models.DateField(null=True, blank=True, db_index=True)

    recipient_address = models.CharField(max_length=200, blank=True)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()

    status = models.CharField(
        max_length=20, choices=NotificationStatus.choices, default=NotificationStatus.QUEUED, db_index=True
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    error_message = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["license", "threshold_days", "channel", "cycle_expiry_date"]),
        ]
        verbose_name = _("notification log")
        verbose_name_plural = _("notification logs")

    def __str__(self) -> str:
        return f"{self.channel} -> {self.recipient_address or self.recipient_user_id} ({self.status})"

    def save(self, *args, **kwargs):
        self.subject = scrub_text(self.subject)[:200]
        self.body = scrub_text(self.body)
        super().save(*args, **kwargs)
