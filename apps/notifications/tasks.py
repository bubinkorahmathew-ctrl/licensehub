"""Celery tasks for scheduled expiry reminders (30, 15, 7, 3, 1, 0 days)."""

from __future__ import annotations

import logging
import os

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.licensing.models import License, LicenseStatus

from .models import (
    EXPIRY_THRESHOLDS_DAYS,
    NotificationChannel,
    NotificationLog,
    NotificationStatus,
    NotificationTemplate,
)

logger = logging.getLogger(__name__)


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def render_template_text(template_text: str, context: dict) -> str:
    return template_text.format_map(_SafeDict(context))


def _send_email_notification(recipient: str, subject: str, body: str) -> tuple[str, str]:
    try:
        send_mail(
            subject=subject,
            message=body,
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@sparkwings.co.in"),
            recipient_list=[recipient],
            fail_silently=False,
        )
        return NotificationStatus.SENT, ""
    except Exception as exc:  # noqa: BLE001
        logger.warning("Email delivery failed: %s", type(exc).__name__)
        return NotificationStatus.FAILED, str(exc)[:250]


def _send_whatsapp_notification(phone: str, body: str) -> tuple[str, str]:
    api_url = os.environ.get("WHATSAPP_API_URL", "").strip()
    api_token = os.environ.get("WHATSAPP_API_TOKEN", "").strip()
    if not api_url or not api_token:
        return NotificationStatus.SKIPPED, "WhatsApp Business API credentials not configured."
    try:
        import json
        import urllib.request

        req = urllib.request.Request(  # noqa: S310
            api_url,
            data=json.dumps({"to": phone, "type": "text", "text": {"body": body}}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_token}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            if 200 <= resp.status < 300:
                return NotificationStatus.SENT, ""
            return NotificationStatus.FAILED, f"HTTP {resp.status}"
    except Exception as exc:  # noqa: BLE001
        logger.warning("WhatsApp delivery failed: %s", type(exc).__name__)
        return NotificationStatus.FAILED, str(exc)[:250]


@shared_task(name="apps.notifications.tasks.dispatch_expiry_reminders")
def dispatch_expiry_reminders() -> dict:
    """Scans active non-perpetual licenses and sends deduplicated 30/15/7/3/1/0 day reminders."""
    today = timezone.now().date()
    summary = {"checked": 0, "created": 0, "skipped_duplicate": 0}

    licenses = License.objects.select_related("customer", "product", "edition").filter(
        is_archived=False,
        status=LicenseStatus.ACTIVE,
        expires_at__isnull=False,
    )

    for lic in licenses.iterator():
        summary["checked"] += 1
        exp_date = lic.expires_at.date()
        days_left = (exp_date - today).days
        if days_left not in EXPIRY_THRESHOLDS_DAYS:
            continue

        code = f"expiry_{days_left}d"
        templates = NotificationTemplate.objects.filter(code=code, is_active=True)
        context = {
            "company_name": lic.customer.company_name_en,
            "company_name_ar": lic.customer.company_name_ar or lic.customer.company_name_en,
            "product_name": lic.product.name_en,
            "product_name_ar": lic.product.name_ar or lic.product.name_en,
            "expires_date": exp_date.isoformat(),
            "days_left": days_left,
            "masked_key": lic.masked_key,
        }

        for tmpl in templates:
            already = NotificationLog.objects.filter(
                license=lic,
                threshold_days=days_left,
                channel=tmpl.channel,
                cycle_expiry_date=exp_date,
            ).exists()
            if already:
                summary["skipped_duplicate"] += 1
                continue

            subject = render_template_text(tmpl.subject_en, context)
            body = render_template_text(tmpl.body_en, context)
            recipient = ""
            status_val = NotificationStatus.SENT
            error_msg = ""

            if tmpl.channel == NotificationChannel.EMAIL:
                recipient = lic.customer.email
                status_val, error_msg = _send_email_notification(recipient, subject, body)
            elif tmpl.channel == NotificationChannel.WHATSAPP:
                recipient = lic.customer.whatsapp or lic.customer.phone
                if not recipient:
                    status_val = NotificationStatus.SKIPPED
                    error_msg = "No WhatsApp/phone number on customer record."
                else:
                    status_val, error_msg = _send_whatsapp_notification(recipient, body)
            else:
                # In-App notification stays queued/unread for customer portal display
                recipient = lic.customer.customer_code
                status_val = NotificationStatus.SENT

            NotificationLog.objects.create(
                template=tmpl,
                customer=lic.customer,
                license=lic,
                channel=tmpl.channel,
                threshold_days=days_left,
                cycle_expiry_date=exp_date,
                recipient_address=recipient,
                subject=subject,
                body=body,
                status=status_val,
                sent_at=timezone.now() if status_val == NotificationStatus.SENT else None,
                error_message=error_msg,
            )
            summary["created"] += 1

    return summary
