"""Data migration pre-seeding Sparkwings editions, 4 products, and core features."""

from django.db import migrations

EDITIONS = [
    ("trial", "Trial", "تجريبي", 10, ""),
    ("lite", "Lite", "لايت", 20, "lite"),
    ("basic", "Basic", "أساسي", 30, ""),
    ("standard", "Standard", "قياسي", 40, ""),
    ("professional", "Professional", "احترافي", 50, "pro"),
    ("enterprise", "Enterprise", "مؤسسي", 60, "pro"),
    ("custom", "Custom", "مخصص", 70, ""),
]

PRODUCTS = [
    {
        "slug": "tradeflow",
        "name_en": "TradeFlow ERP",
        "name_ar": "تريد فلو ERP",
        "description": "Retail, wholesale, inventory, POS, accounting, and ZATCA Phase 2 ERP.",
        "key_prefix": "SW-TF-",
        "v1_product_code": "tradeflow",
        "external_aliases": ["TRADEFLOW"],
        "supported_deployment_types": ["windows_exe", "standalone", "on_premise", "cloud", "saas"],
        "default_offline_lease_days": 7,
    },
    {
        "slug": "vanflow",
        "name_en": "VanFlow ERP",
        "name_ar": "فان فلو ERP",
        "description": "Van sales, route distribution, offline sync, and ZATCA-compliant invoicing.",
        "key_prefix": "SW-VF-",
        "v1_product_code": "vanflow",
        "external_aliases": ["VANFLOW"],
        "supported_deployment_types": ["on_premise", "cloud", "saas", "mobile_app"],
        "default_offline_lease_days": 7,
    },
    {
        "slug": "gymflow",
        "name_en": "GymFlow Pro",
        "name_ar": "جيم فلو برو",
        "description": "Gym memberships, attendance, gate control, subscriptions, and POS.",
        "key_prefix": "SW-GP-",
        "v1_product_code": "gymflow",
        "external_aliases": ["GYMFLOW"],
        "supported_deployment_types": ["windows_exe", "standalone", "on_premise", "cloud", "saas"],
        "default_offline_lease_days": 7,
    },
    {
        "slug": "knockout",
        "name_en": "Knockout OS",
        "name_ar": "نوك أوت OS",
        "description": "Martial arts and boxing academy OS for students, attendance, dues, and events.",
        "key_prefix": "SW-KO-",
        "v1_product_code": "knockout",
        "external_aliases": ["KNOCKOUT"],
        "supported_deployment_types": ["on_premise", "cloud", "saas", "mobile_app"],
        "default_offline_lease_days": 7,
    },
]

ALL_EDITIONS = [e[0] for e in EDITIONS]
PRO_EDITIONS = ["professional", "enterprise", "custom"]

# (product_slug, code, name_en, name_ar, is_mandatory_compliance, edition_slugs)
FEATURES = [
    # TradeFlow ERP
    ("tradeflow", "sales", "Sales", "المبيعات", False, ALL_EDITIONS),
    ("tradeflow", "purchase", "Purchase", "المشتريات", False, ALL_EDITIONS),
    ("tradeflow", "inventory", "Inventory", "المخزون", False, ALL_EDITIONS),
    ("tradeflow", "accounting", "Accounting", "المحاسبة", True, ALL_EDITIONS),
    ("tradeflow", "pos", "Point of Sale", "نقطة البيع", False, ALL_EDITIONS),
    ("tradeflow", "zatca", "ZATCA Phase 2 Compliance", "الزكاة والضريبة المرحلة الثانية", True, ALL_EDITIONS),
    ("tradeflow", "reports", "Reports", "التقارير", False, ALL_EDITIONS),
    ("tradeflow", "barcode", "Barcode", "الباركود", False, ALL_EDITIONS),
    ("tradeflow", "bill_reading", "AI Supplier Bill Reading", "قراءة فواتير الموردين", False, PRO_EDITIONS),
    # VanFlow ERP
    ("vanflow", "van_sales", "Van Sales", "مبيعات الفان", False, ALL_EDITIONS),
    ("vanflow", "invoicing", "Invoicing", "الفوترة", False, ALL_EDITIONS),
    ("vanflow", "printing", "Printing", "الطباعة", True, ALL_EDITIONS),
    ("vanflow", "payments", "Payments", "المدفوعات", False, ALL_EDITIONS),
    ("vanflow", "returns", "Returns", "المرتجعات", False, ALL_EDITIONS),
    ("vanflow", "day_closing", "Day Closing", "إقفال اليومية", False, ALL_EDITIONS),
    ("vanflow", "offline_sync", "Offline Sync", "المزامنة دون اتصال", False, ALL_EDITIONS),
    ("vanflow", "zatca_phase1", "ZATCA Phase 1", "الزكاة المرحلة الأولى", True, ALL_EDITIONS),
    ("vanflow", "zatca_phase2", "ZATCA Phase 2", "الزكاة المرحلة الثانية", True, ALL_EDITIONS),
    ("vanflow", "odoo_integration", "Odoo Integration", "تكامل أودو", False, PRO_EDITIONS),
    ("vanflow", "advanced_reports", "Advanced Reports", "تقارير متقدمة", False, PRO_EDITIONS),
    ("vanflow", "multi_warehouse", "Multi-Warehouse", "مستودعات متعددة", False, PRO_EDITIONS),
    ("vanflow", "api_access", "API Access", "واجهة برمجية API", False, PRO_EDITIONS),
    # GymFlow Pro
    ("gymflow", "members", "Memberships", "العضويات", False, ALL_EDITIONS),
    ("gymflow", "subscriptions", "Subscriptions", "الاشتراكات", False, ALL_EDITIONS),
    ("gymflow", "attendance", "Attendance", "الحضور", False, ALL_EDITIONS),
    ("gymflow", "pos", "POS", "نقطة البيع", False, ALL_EDITIONS),
    ("gymflow", "payments", "Payments", "المدفوعات", False, ALL_EDITIONS),
    ("gymflow", "reports", "Reports", "التقارير", False, ALL_EDITIONS),
    ("gymflow", "gate_control", "Gate Control", "التحكم بالبوابات", False, PRO_EDITIONS),
    ("gymflow", "multi_branch", "Multi-Branch", "فروع متعددة", False, PRO_EDITIONS),
    # Knockout OS
    ("knockout", "students", "Students", "الطلاب", False, ALL_EDITIONS),
    ("knockout", "attendance", "Attendance", "الحضور", False, ALL_EDITIONS),
    ("knockout", "dues", "Dues & Billing", "المستحقات", False, ALL_EDITIONS),
    ("knockout", "payments", "Payments", "المدفوعات", False, ALL_EDITIONS),
    ("knockout", "receipts", "Receipts", "الإيصالات", True, ALL_EDITIONS),
    ("knockout", "reports", "Reports", "التقارير", False, ALL_EDITIONS),
    ("knockout", "tournaments", "Tournaments", "البطولات", False, PRO_EDITIONS),
    ("knockout", "multi_branch", "Multi-Branch", "فروع متعددة", False, PRO_EDITIONS),
]


def seed_catalog(apps, schema_editor):
    Edition = apps.get_model("products", "Edition")
    Product = apps.get_model("products", "Product")
    Feature = apps.get_model("products", "Feature")

    edition_map = {}
    for slug, name_en, name_ar, sort_order, v1_alias in EDITIONS:
        obj, _ = Edition.objects.update_or_create(
            slug=slug,
            defaults={
                "name_en": name_en,
                "name_ar": name_ar,
                "sort_order": sort_order,
                "v1_edition_alias": v1_alias,
                "is_active": True,
            },
        )
        edition_map[slug] = obj

    product_map = {}
    for data in PRODUCTS:
        obj, _ = Product.objects.update_or_create(
            slug=data["slug"],
            defaults=data,
        )
        product_map[data["slug"]] = obj

    for prod_slug, code, name_en, name_ar, is_compliance, ed_slugs in FEATURES:
        feature, _ = Feature.objects.update_or_create(
            product=product_map[prod_slug],
            code=code,
            defaults={
                "name_en": name_en,
                "name_ar": name_ar,
                "is_mandatory_compliance": is_compliance,
                "is_active": True,
            },
        )
        feature.editions.set([edition_map[s] for s in ed_slugs])


def unseed_catalog(apps, schema_editor):
    # Safe no-op on reverse to avoid destroying custom catalog references.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("products", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_catalog, unseed_catalog),
    ]
