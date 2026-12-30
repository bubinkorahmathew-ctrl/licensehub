from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel
from apps.core.scrubber import scrub_data, scrub_text
from apps.licensing.models import License

from .codes import LIC_CODE_CHOICES


class DiagnosticSeverity(models.TextChoices):
    INFO = "info", _("Info")
    WARNING = "warning", _("Warning")
    ERROR = "error", _("Error")
    CRITICAL = "critical", _("Critical")


class DiagnosticEvent(TimeStampedModel):
    """Redacted troubleshooting event indexed by correlation ID and LIC-001..LIC-016 code."""

    error_code = models.CharField(max_length=16, choices=LIC_CODE_CHOICES, db_index=True)
    severity = models.CharField(
        max_length=16, choices=DiagnosticSeverity.choices, default=DiagnosticSeverity.WARNING, db_index=True
    )
    correlation_id = models.CharField(max_length=64, db_index=True)

    license = models.ForeignKey(
        License, null=True, blank=True, on_delete=models.SET_NULL, related_name="diagnostic_events"
    )
    product_slug = models.CharField(max_length=40, blank=True, db_index=True)
    device_prefix = models.CharField(max_length=24, blank=True)
    endpoint = models.CharField(max_length=120, blank=True)
    http_status = models.PositiveSmallIntegerField(default=400)

    customer_message = models.CharField(max_length=255)
    internal_detail = models.TextField(blank=True)
    context = models.JSONField(default=dict, blank=True)

    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="resolved_diagnostics",
    )
    resolution_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["error_code", "created_at"]),
            models.Index(fields=["correlation_id", "error_code"]),
        ]
        verbose_name = _("diagnostic event")
        verbose_name_plural = _("diagnostic events")

    def __str__(self) -> str:
        return f"{self.error_code} [{self.correlation_id[:8]}] ({self.severity})"

    def save(self, *args, **kwargs):
        self.internal_detail = scrub_text(self.internal_detail)
        self.context = scrub_data(self.context or {})
        super().save(*args, **kwargs)
