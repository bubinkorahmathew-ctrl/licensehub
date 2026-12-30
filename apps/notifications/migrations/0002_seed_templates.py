"""Pre-seeds editable EN/AR expiry reminder templates for 30, 15, 7, 3, 1, 0 days."""

from django.db import migrations

THRESHOLDS = [30, 15, 7, 3, 1, 0]
CHANNELS = ["email", "in_app", "whatsapp"]


def _templates():
    rows = []
    for days in THRESHOLDS:
        code = f"expiry_{days}d"
        if days == 0:
            subj_en = "Your {product_name} license expires today"
            subj_ar = "ينتهي ترخيص {product_name_ar} اليوم"
            body_en = (
                "Hello {company_name}, your {product_name} license ({masked_key}) expires today "
                "({expires_date}). Your historical records, exports, backups, and ZATCA Phase 2 "
                "compliance remain accessible. Please renew to continue new transactions."
            )
            body_ar = (
                "مرحباً {company_name_ar}، ينتهي ترخيص {product_name_ar} ({masked_key}) اليوم "
                "({expires_date}). ستبقى السجلات والتصدير والنسخ الاحتياطي والزكاة متاحة. "
                "يرجى التجديد للاستمرار في العمليات الجديدة."
            )
        else:
            subj_en = "{product_name} license expires in {days_left} days"
            subj_ar = "ينتهي ترخيص {product_name_ar} خلال {days_left} يوماً"
            body_en = (
                "Hello {company_name}, your {product_name} license ({masked_key}) expires in "
                "{days_left} days on {expires_date}. Contact Sparkwings Innovations to renew smoothly."
            )
            body_ar = (
                "مرحباً {company_name_ar}، ينتهي ترخيص {product_name_ar} ({masked_key}) خلال "
                "{days_left} يوماً في تاريخ {expires_date}. تواصل مع سباركوينجز للتجديد."
            )
        for ch in CHANNELS:
            rows.append((code, ch, subj_en, subj_ar, body_en, body_ar))
    return rows


def seed_templates(apps, schema_editor):
    NotificationTemplate = apps.get_model("notifications", "NotificationTemplate")
    for code, ch, subj_en, subj_ar, body_en, body_ar in _templates():
        NotificationTemplate.objects.update_or_create(
            code=code,
            channel=ch,
            defaults={
                "subject_en": subj_en,
                "subject_ar": subj_ar,
                "body_en": body_en,
                "body_ar": body_ar,
                "is_active": True,
            },
        )


def unseed_templates(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_templates, unseed_templates),
    ]
