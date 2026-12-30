"""Tests for expiry reminder templates (30/15/7/3/1/0 days) and Celery Beat deduplication."""

from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.customers.models import Customer
from apps.licensing.services import issue_license
from apps.notifications.models import (
    EXPIRY_THRESHOLDS_DAYS,
    NotificationChannel,
    NotificationLog,
    NotificationStatus,
    NotificationTemplate,
)
from apps.notifications.tasks import dispatch_expiry_reminders
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def test_pre_seeded_templates_and_deduplicated_reminders(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    # All 6 thresholds x 3 channels = 18 pre-seeded bilingual templates
    assert NotificationTemplate.objects.count() == len(EXPIRY_THRESHOLDS_DAYS) * 3

    customer = Customer.objects.create(
        company_name_en="Remind Co",
        company_name_ar="شركة تذكير",
        email="remind@test.local",
        whatsapp="+966500000001",
    )
    tf = Product.objects.get(slug="tradeflow")
    ed = Edition.objects.get(slug="professional")

    # License expiring in exactly 7 days
    now = timezone.now()
    lic7, _ = issue_license(customer=customer, product=tf, edition=ed, expires_at=now + timedelta(days=7))
    # License expiring in 20 days (not a threshold day)
    issue_license(customer=customer, product=tf, edition=ed, expires_at=now + timedelta(days=20))

    summary1 = dispatch_expiry_reminders()
    assert summary1["created"] == 3  # email, in_app, whatsapp
    assert summary1["skipped_duplicate"] == 0
    assert len(mail.outbox) == 1
    assert "7 days" in mail.outbox[0].subject

    email_log = NotificationLog.objects.get(license=lic7, channel=NotificationChannel.EMAIL)
    assert email_log.status == NotificationStatus.SENT
    wa_log = NotificationLog.objects.get(license=lic7, channel=NotificationChannel.WHATSAPP)
    assert wa_log.status == NotificationStatus.SKIPPED  # no API credentials set

    # Re-running same day deduplicates cleanly (zero duplicate sends!)
    summary2 = dispatch_expiry_reminders()
    assert summary2["created"] == 0
    assert summary2["skipped_duplicate"] == 3
    assert len(mail.outbox) == 1


def test_trigger_reminders_endpoint_and_mark_read(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    admin = User.objects.create_user(email="adm@test.local", full_name="Admin", role=Role.LICENSE_ADMIN)
    customer = Customer.objects.create(company_name_en="Today Co", email="today@test.local")
    issue_license(
        customer=customer,
        product=Product.objects.get(slug="vanflow"),
        edition=Edition.objects.get(slug="lite"),
        expires_at=timezone.now(),
    )

    client.force_login(admin)
    resp = client.post("/api/v2/notifications/trigger-reminders/")
    assert resp.status_code == 200
    assert resp.json()["created"] == 3

    in_app = NotificationLog.objects.get(channel=NotificationChannel.IN_APP)
    mr = client.post(f"/api/v2/notifications/logs/{in_app.id}/mark-read/")
    assert mr.status_code == 200
    assert mr.json()["status"] == NotificationStatus.READ
